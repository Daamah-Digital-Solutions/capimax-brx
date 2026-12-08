"""
M09-S6 — bank reconciliation.

Staff import a platform bank account's statement (CSV exported from the bank). Each line is
matched to the platform record it settles:

* money IN  → a bank-transfer top-up (Deposit) with the same reference, or the same amount
              within a few days when the reference appears in the line's description;
* money OUT → an executed bank withdrawal with the same transfer reference, or the same amount
              (gross or net of the fee) within a few days.

The bank check of the reconciliation run then lists every line still unmatched, and every
executed bank transfer / credited bank top-up inside the dates a statement covers that is not on
it — each in the exceptions list with an owner (DF-17).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import uuid
from decimal import Decimal, InvalidOperation

from django.apps import apps
from django.db import transaction
from django.db.models import Q

from .models import BankStatementLine, PlatformBankAccount

WINDOW = dt.timedelta(days=5)
TOLERANCE = Decimal("0.01")
MAX_LINES = 20000

HEADERS = {
    "date": ("date", "booked_on", "booking date", "value date", "transaction date", "posting date", "التاريخ"),
    "amount": ("amount", "value", "المبلغ"),
    "credit": ("credit", "deposit", "in", "دائن"),
    "debit": ("debit", "withdrawal", "out", "مدين"),
    "currency": ("currency", "ccy", "العملة"),
    "reference": ("reference", "ref", "transaction reference", "bank reference", "المرجع"),
    "counterparty": ("counterparty", "name", "beneficiary", "payer", "الطرف"),
    "description": ("description", "details", "narrative", "memo", "remarks", "الوصف", "البيان"),
}


class StatementError(Exception):
    pass


def _norm(h: str) -> str:
    return re.sub(r"\s+", " ", (h or "").strip().lower().lstrip("﻿"))


def _col_map(header):
    found = {}
    for i, h in enumerate(header):
        n = _norm(h)
        for key, names in HEADERS.items():
            if key not in found and n in names:
                found[key] = i
    if "date" not in found or not ("amount" in found or "credit" in found or "debit" in found):
        raise StatementError("The file needs a date column and an amount column (or credit / debit columns).")
    return found


def _money(v) -> Decimal | None:
    s = str(v or "").strip().replace(",", "").replace(" ", "")
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise StatementError(f"Not an amount: {v}")
    return -d if neg else d


def _date(v) -> dt.date:
    s = str(v or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return dt.datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    raise StatementError(f"Not a date: {v}")


def parse(data: bytes) -> tuple[list[dict], list[str]]:
    """Rows of a bank CSV → [{booked_on, amount (+in / −out), currency, reference, counterparty, description}]."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1256", errors="replace")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise StatementError("The file has no statement lines.")
    if len(rows) > MAX_LINES + 1:
        raise StatementError(f"At most {MAX_LINES} lines per file.")
    m = _col_map(rows[0])
    out, errors = [], []
    for n, r in enumerate(rows[1:], start=2):
        def cell(k):
            i = m.get(k)
            return r[i] if i is not None and i < len(r) else ""
        try:
            if "amount" in m:
                amount = _money(cell("amount"))
            else:
                amount = (_money(cell("credit")) or Decimal("0")) - (_money(cell("debit")) or Decimal("0"))
            if amount is None or amount == 0:
                continue
            out.append({"booked_on": _date(cell("date")), "amount": amount.quantize(Decimal("0.01")),
                        "currency": (cell("currency") or "").strip().upper()[:3],
                        "reference": cell("reference").strip()[:140], "counterparty": cell("counterparty").strip()[:160],
                        "description": cell("description").strip()[:255]})
        except StatementError as e:
            errors.append(f"Line {n}: {e}")
    if errors and not out:
        raise StatementError("; ".join(errors[:5]))
    return out, errors


def import_lines(account: PlatformBankAccount, rows: list[dict], errors: list[str] | None = None) -> dict:
    """Store the lines (a line already imported for this account is skipped) and match them."""
    batch = uuid.uuid4().hex[:12]
    imported = duplicates = 0
    seen: dict[tuple, int] = {}
    with transaction.atomic():
        for row in rows:
            # A line counts as already imported only against EARLIER imports, and only as many times as it
            # appeared there: two genuine identical lines in one statement (e.g. two equal fees on the same
            # day) are both kept, and re-importing the same file adds nothing.
            key = (row["booked_on"], row["amount"], row["reference"], row["description"])
            seen[key] = seen.get(key, 0) + 1
            before = BankStatementLine.objects.filter(
                account=account, booked_on=row["booked_on"], amount=row["amount"], reference=row["reference"],
                description=row["description"]).exclude(import_batch=batch).count()
            if seen[key] <= before:
                duplicates += 1
                continue
            BankStatementLine.objects.create(account=account, currency=row["currency"] or account.currency,
                                             import_batch=batch, **{k: v for k, v in row.items() if k != "currency"})
            imported += 1
    matched = match(account)
    return {"batch": batch, "imported": imported, "duplicates": duplicates, "matched": matched,
            "errors": list(errors or [])[:50]}


def _ref_in(ref: str, line: BankStatementLine) -> bool:
    ref = (ref or "").strip().lower()
    if len(ref) < 4:
        return False
    return ref == line.reference.strip().lower() or ref in line.description.lower() or ref in line.reference.lower()


GATEWAY_PAYOUT = "gateway_payout"  # matched_id = the gateway's own payout reference


def _taken(label):
    return set(BankStatementLine.objects.filter(matched_type=label).values_list("matched_id", flat=True))


def match(account: PlatformBankAccount | None = None) -> int:
    """Match every unmatched line (of one account, or all). Returns how many were matched."""
    Deposit = apps.get_model("wallets", "Deposit")
    Withdrawal = apps.get_model("wallets", "Withdrawal")
    lines = BankStatementLine.objects.filter(matched_type="")
    if account is not None:
        lines = lines.filter(account=account)
    LPTransaction = apps.get_model("lp", "LPTransaction")
    used_dep, used_wd = _taken("wallets.deposit"), _taken("wallets.withdrawal")
    used_lp = _taken("lp.lptransaction")
    n = 0
    for line in lines.order_by("booked_on"):
        lo = dt.datetime.combine(line.booked_on - WINDOW, dt.time.min)
        hi = dt.datetime.combine(line.booked_on + WINDOW, dt.time.max)
        hit = None
        same_account = Q(platform_account__isnull=True) | Q(platform_account=line.account_id)
        if line.amount > 0:
            # Only money that was actually credited to the client can reconcile a bank receipt; a pending or
            # failed deposit stays unmatched so the line surfaces as "received, not credited". Deposits are USD.
            if (line.currency or "USD") != "USD":
                continue
            cands = Deposit.objects.filter(same_account, payment_method="bank", status="completed", credited=True,
                                           created_at__date__gte=lo.date(),
                                           created_at__date__lte=hi.date()).exclude(pk__in=used_dep)
            by_ref = [d for d in cands if _ref_in(d.reference, line) and abs(d.amount - line.amount) <= TOLERANCE]
            by_amount = [d for d in cands if abs(d.amount - line.amount) <= TOLERANCE]
            hit = by_ref[0] if by_ref else (by_amount[0] if len(by_amount) == 1 else None)
            label, used = "wallets.deposit", used_dep
        else:
            out = -line.amount
            cands = Withdrawal.objects.filter(same_account, method="bank", status="completed",
                                              currency=line.currency or "USD").exclude(pk__in=used_wd)
            cands = [w for w in cands if w.processed_at and lo.date() <= w.processed_at.date() <= hi.date()]

            def same(w):
                net = w.amount - (w.fee_amount or 0)
                return abs(w.amount - out) <= TOLERANCE or abs(net - out) <= TOLERANCE

            by_ref = [w for w in cands if _ref_in(w.payout_reference, line) and same(w)]
            by_amount = [w for w in cands if same(w)]
            hit = by_ref[0] if by_ref else (by_amount[0] if len(by_amount) == 1 else None)
            label, used = "wallets.withdrawal", used_wd
            if hit is None and not by_amount:
                # D12: a liquidity provider's bank withdrawal (USD).
                lps = LPTransaction.objects.filter(same_account, tx_type="withdrawal", withdrawal_method="bank",
                                                   status="completed",
                                                   currency=line.currency or "USD").exclude(pk__in=used_lp)
                lps = [t for t in lps if t.processed_at and lo.date() <= t.processed_at.date() <= hi.date()
                       and abs(t.amount - out) <= TOLERANCE]
                by_ref = [t for t in lps if _ref_in(t.bank_reference, line)]
                hit = by_ref[0] if by_ref else (lps[0] if len(lps) == 1 else None)
                label, used = "lp.lptransaction", used_lp
        if hit is not None:
            line.matched_type, line.matched_id = label, str(hit.pk)
            line.save(update_fields=["matched_type", "matched_id"])
            used.add(str(hit.pk))
            n += 1
    return n


def set_match(line: BankStatementLine, kind: str | None, pk: str | None):
    """Manual match / unmatch by staff (the reconciliation run picks it up)."""
    if not kind:
        line.matched_type, line.matched_id = "", ""
    elif kind == "gateway_payout":
        # D12: money the card / crypto gateway paid out to the platform's account in one transfer
        # (many payments together) — there is no single platform record, so staff name the payout.
        payout = str(pk or "").strip()
        if len(payout) < 4:
            raise StatementError("Enter the gateway's payout reference (e.g. Stripe po_…).")
        if line.amount <= 0:
            raise StatementError("A gateway payout is money coming in.")
        line.matched_type, line.matched_id = GATEWAY_PAYOUT, payout[:64]
    else:
        label = {"deposit": "wallets.deposit", "withdrawal": "wallets.withdrawal",
                 "lp_withdrawal": "lp.lptransaction"}.get(kind)
        if label is None:
            raise StatementError("Match a line to a deposit, a withdrawal, a liquidity provider's withdrawal "
                                 "or a gateway payout.")
        model = apps.get_model(label)
        obj = model.objects.filter(pk=pk).first()
        if obj is None:
            raise StatementError("That record does not exist.")
        if BankStatementLine.objects.filter(matched_type=label, matched_id=str(obj.pk)).exclude(pk=line.pk).exists():
            raise StatementError("That record is already matched to another bank line.")
        if (label == "wallets.deposit") != (line.amount > 0):
            raise StatementError("Incoming lines match deposits; outgoing lines match withdrawals.")
        if label == "lp.lptransaction" and not (obj.tx_type == "withdrawal" and obj.status == "completed"):
            raise StatementError("Only a completed withdrawal can be matched.")
        if label == "wallets.deposit" and not (obj.status == "completed" and obj.credited):
            raise StatementError("Only a completed deposit credited to the client can be matched.")
        if label == "wallets.withdrawal" and obj.status != "completed":
            raise StatementError("Only a completed withdrawal can be matched.")
        if obj.platform_account_id and obj.platform_account_id != line.account_id:
            raise StatementError("That record belongs to another platform bank account.")
        line.matched_type, line.matched_id = label, str(obj.pk)
    line.save(update_fields=["matched_type", "matched_id"])
    return line


def coverage():
    """Per account: the dates its imported statements cover (first and last line)."""
    from django.db.models import Max, Min

    return {r["account_id"]: (r["lo"], r["hi"]) for r in
            BankStatementLine.objects.values("account_id").annotate(lo=Min("booked_on"), hi=Max("booked_on"))}
