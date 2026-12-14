"""Banks, payments & reconciliation (M09): reconciliation status and on-demand runs, platform bank
accounts, bank statement import & matching, exchange rates."""
from __future__ import annotations

import datetime as dt
import re
import uuid
from decimal import Decimal, InvalidOperation

from django.db.models import Count, Sum
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from .. import audit, bank, jobs
from ..funding import RECON_AR
from ..models import (Access, AuditLog, BankStatementLine, ControlJob, FxRate, PlatformBankAccount,
                      ReconciliationRun, ReconException)
from .common import ControlView, bad, body
from .core import job_json

MAX_UPLOAD = 5 * 1024 * 1024


def _uuid(pk):
    try:
        return uuid.UUID(str(pk))
    except ValueError:
        raise NotFound()


class _Finance(ControlView):
    required = ("numbers", Access.MASKED)

    def need_finance_edit(self):
        """Changing financial set-up: edit rights and the figures in full."""
        self.need("edit", Access.FULL)
        self.need("numbers", Access.FULL)


# --------------------------------------------------------------------------- #
# Reconciliation
# --------------------------------------------------------------------------- #
class ReconStatusView(_Finance):
    def get(self, request):
        runs = []
        open_qs = ReconException.objects.filter(status__in=("open", "in_progress"))
        if request.query_params.get("include_test") not in ("1", "true"):
            open_qs = open_qs.filter(is_test=False)
        for kind, label in ReconciliationRun.Kind.choices:
            r = ReconciliationRun.objects.filter(kind=kind).order_by("-started_at").first()
            runs.append({"kind": kind, "en": str(label), "ar": RECON_AR.get(kind, str(label)),
                         "last": {"id": str(r.pk), "started_at": r.started_at, "finished_at": r.finished_at,
                                  "checked": r.checked, "matched": r.matched, "exceptions": r.exceptions_found,
                                  "summary": r.summary} if r else None})
        # D19: an open exception the last check no longer finds is not a live problem (as K-29 counts)
        from ..kpis import FINANCIAL_EXCEPTIONS

        by_kind = list(open_qs.filter(still_present=True).values("kind").annotate(
            n=Count("pk"), amount=Sum("amount_usd")).order_by("-n"))
        running = ControlJob.objects.filter(kind="reconciliation", status__in=("queued", "running")).first()
        return Response({"runs": runs, "open_by_kind": [
            {"kind": r["kind"], "label": str(dict(ReconException.Kind.choices).get(r["kind"], r["kind"])),
             "open": r["n"], "amount": str(r["amount"]) if r["amount"] is not None else None,
             "financial": r["kind"] in FINANCIAL_EXCEPTIONS,
             "drill": {"dataset": "exceptions", "params": {"filters": {"kind": [r["kind"]], "open_only": True,
                                                                       "still_present": True}}}}
            for r in by_kind], "running": job_json(running) if running else None})


class ReconRunView(_Finance):
    def post(self, request):
        if not self.grant.at_least("edit", Access.FULL):   # §08: acting is an edit; approve-only roles check
            raise PermissionDenied("Your role cannot start a reconciliation.")
        self.need("numbers", Access.FULL)
        kinds = body(request).get("kinds") or [k for k, _l in ReconciliationRun.Kind.choices]
        bad_kinds = [k for k in kinds if k not in ReconciliationRun.Kind.values]
        if bad_kinds:
            bad(f"Unknown check: {', '.join(map(str, bad_kinds))}", "kinds")
        if ControlJob.objects.filter(kind="reconciliation", status__in=("queued", "running")).exists():
            bad("A reconciliation is already running — its results will appear shortly.", "kinds")
        job = jobs.enqueue("reconciliation", user=request.user, title="Reconciliation (on demand)",
                           params={"kinds": kinds, "heal": True})
        return Response(job_json(job), status=201)


# --------------------------------------------------------------------------- #
# Platform bank accounts (DF-05)
# --------------------------------------------------------------------------- #
def account_json(a: PlatformBankAccount, grant):
    show = grant.column_mode("bank")
    hide = (lambda v: v) if show == "raw" else (lambda v: "••••" if v else "") if show == "masked" else (lambda v: None)
    from django.apps import apps

    stats = {
        "deposits": apps.get_model("wallets", "Deposit").objects.filter(platform_account=a).count(),
        "withdrawals": apps.get_model("wallets", "Withdrawal").objects.filter(platform_account=a).count(),
        "statement_lines": a.statement_lines.count(),
        "unmatched_lines": a.statement_lines.filter(matched_type="").count(),
    }
    span = bank.coverage().get(a.pk)
    return {"id": str(a.pk), "code": a.code, "label": a.label, "legal_entity": a.legal_entity, "bank_name": a.bank_name,
            "account_holder": hide(a.account_holder), "account_number": hide(a.account_number_masked),
            "iban": hide(a.iban_masked), "swift": hide(a.swift), "country": a.country, "currency": a.currency,
            "purpose": a.purpose, "purpose_label": a.get_purpose_display(), "is_active": a.is_active,
            "is_default_deposit": a.is_default_deposit, "is_default_payout": a.is_default_payout,
            "statement_from": span[0] if span else None, "statement_to": span[1] if span else None, "stats": stats}


def _mask(value: str) -> str:
    v = (value or "").replace(" ", "")
    return ("•••• " + v[-4:]) if len(v) > 4 else ("••••" if v else "")


class AccountListView(_Finance):
    def get(self, request):
        return Response([account_json(a, self.grant) for a in PlatformBankAccount.objects.all()])

    def post(self, request):
        self.need_finance_edit()
        self.need("bank", Access.FULL, "Registering a bank account needs full access to bank data.")
        a = PlatformBankAccount()
        _apply_account(a, body(request), creating=True)
        return Response(account_json(a, self.grant), status=201)


class AccountDetailView(_Finance):
    def get(self, request, pk):
        a = PlatformBankAccount.objects.filter(pk=_uuid(pk)).first()
        if a is None:
            raise NotFound()
        return Response(account_json(a, self.grant))

    def patch(self, request, pk):
        self.need_finance_edit()
        self.need("bank", Access.FULL, "Changing a bank account needs full access to bank data.")
        a = PlatformBankAccount.objects.filter(pk=_uuid(pk)).first()
        if a is None:
            raise NotFound()
        _apply_account(a, body(request), creating=False)
        return Response(account_json(a, self.grant))


def _apply_account(a, p, creating):
    from apps.wallets.keys import get_key_manager

    if creating or "label" in p:
        label = str(p.get("label") or "").strip()
        if not label:
            bad("Name the account (e.g. Client money — Emirates NBD USD).", "label")
        a.label = label[:120]
    if creating:
        code = re.sub(r"[^a-z0-9-]+", "-", str(p.get("code") or a.label).lower()).strip("-")[:40] or uuid.uuid4().hex[:8]
        if PlatformBankAccount.objects.filter(code=code).exists():
            code = f"{code[:31]}-{uuid.uuid4().hex[:8]}"
        a.code = code
    for f, n in (("legal_entity", 160), ("bank_name", 120), ("account_holder", 160), ("swift", 20), ("country", 80)):
        if f in p:
            setattr(a, f, str(p[f] or "").strip()[:n])
    if "currency" in p:
        cur = str(p["currency"] or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", cur):
            bad("Currency is a 3-letter code (USD, AED, EGP…).", "currency")
        a.currency = cur
    if "purpose" in p:
        if p["purpose"] not in PlatformBankAccount.Purpose.values:
            bad("Unknown purpose.", "purpose")
        a.purpose = p["purpose"]
    for f in ("is_active", "is_default_deposit", "is_default_payout"):
        if f in p:
            setattr(a, f, bool(p[f]))
    km = None
    for raw_f, masked_f, enc_f in (("account_number", "account_number_masked", "account_number_encrypted"),
                                   ("iban", "iban_masked", "iban_encrypted")):
        if raw_f in p:
            v = re.sub(r"\s+", "", str(p[raw_f] or ""))
            km = km or get_key_manager()
            setattr(a, masked_f, _mask(v))
            setattr(a, enc_f, km.encrypt(v) if v else "")
    a.save()
    # One default for deposits and one for payouts.
    if a.is_default_deposit:
        PlatformBankAccount.objects.exclude(pk=a.pk).filter(is_default_deposit=True).update(is_default_deposit=False)
    if a.is_default_payout:
        PlatformBankAccount.objects.exclude(pk=a.pk).filter(is_default_payout=True).update(is_default_payout=False)
    return a


# --------------------------------------------------------------------------- #
# Bank statements (M09-S6)
# --------------------------------------------------------------------------- #
class StatementImportView(_Finance):
    def post(self, request):
        self.need_finance_edit()
        self.need("bank", Access.VIEW, "Importing statements needs access to bank data.")
        a = PlatformBankAccount.objects.filter(pk=_uuid(request.data.get("account"))).first()
        if a is None:
            bad("Choose the platform bank account this statement belongs to.", "account")
        f = request.FILES.get("file")
        if f is None:
            bad("Attach the statement file (CSV).", "file")
        if f.size > MAX_UPLOAD:
            bad("The file is larger than 5 MB.", "file")
        if not (f.name or "").lower().endswith((".csv", ".txt")):
            bad("Upload the statement as CSV (export it from the bank's online banking).", "file")
        try:
            rows, errors = bank.parse(f.read())
            result = bank.import_lines(a, rows, errors)
        except bank.StatementError as e:
            bad(str(e), "file")
        audit.log_event(AuditLog.Action.CREATE, target=a, actor=request.user,
                        meta={"statement_import": result["batch"], "imported": result["imported"],
                              "duplicates": result["duplicates"], "matched": result["matched"], "file": f.name})
        return Response(dict(result, account=account_json(a, self.grant)), status=201)


class StatementLineMatchView(_Finance):
    def post(self, request, pk):
        self.need_finance_edit()
        line = BankStatementLine.objects.filter(pk=_uuid(pk)).first()
        if line is None:
            raise NotFound()
        p = body(request)
        before = (line.matched_type, line.matched_id)
        try:
            bank.set_match(line, p.get("kind"), p.get("id"))
        except bank.StatementError as e:
            bad(str(e), "id")
        audit.log_event(AuditLog.Action.UPDATE, target=line, actor=request.user,
                        changes={"matched": {"before": ":".join(before), "after": f"{line.matched_type}:{line.matched_id}"}})
        return Response({"id": str(line.pk), "matched_type": line.matched_type, "matched_id": line.matched_id})


class StatementRematchView(_Finance):
    def post(self, request):
        self.need_finance_edit()
        return Response({"matched": bank.match()})


# --------------------------------------------------------------------------- #
# Exchange rates (DF-07)
# --------------------------------------------------------------------------- #
class FxRateView(_Finance):
    def post(self, request):
        self.need_finance_edit()
        p = body(request)
        cur = str(p.get("currency") or "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{3,12}", cur) or cur == "USD":
            bad("Enter the currency code (not USD — the reporting currency).", "currency")
        try:
            day = dt.date.fromisoformat(str(p.get("rate_date") or ""))
        except ValueError:
            bad("Choose the rate date (YYYY-MM-DD).", "rate_date")
        try:
            rate = Decimal(str(p.get("rate_to_usd")))
        except (InvalidOperation, TypeError):
            bad("Enter the USD value of one unit.", "rate_to_usd")
        if rate <= 0:
            bad("The rate must be above zero.", "rate_to_usd")
        obj, created = FxRate.objects.update_or_create(
            currency=cur, rate_date=day,
            defaults={"rate_to_usd": rate, "source": str(p.get("source") or "Entered by staff")[:60]})
        audit.log_event(AuditLog.Action.CREATE if created else AuditLog.Action.UPDATE, target=obj, actor=request.user,
                        meta={"currency": cur, "rate_date": day.isoformat(), "rate_to_usd": str(rate)})
        # Re-stamp payments in that currency that were waiting for a rate.
        from .. import fx

        restamped = fx.backfill()
        return Response({"id": obj.pk, "currency": cur, "rate_date": day, "rate_to_usd": str(rate),
                         "created": created, "payments_restamped": restamped}, status=201 if created else 200)


# --------------------------------------------------------------------------- #
# B7 — full bank details, on request, for roles with full access to bank data (§08: finance)
# --------------------------------------------------------------------------- #
class BankRevealView(ControlView):
    """The full account number / IBAN of a platform or client bank account. Only a role with FULL
    bank access gets it (others keep the masked form everywhere), one account at a time, never
    cached, and every reveal is in the audit trail."""

    KINDS = {"platform_account": ("control", "PlatformBankAccount"),
             "investor_bank_account": ("wallets", "InvestorBankAccount"),
             # A liquidity provider keeps its payout account on its own record (D16).
             "lp": ("lp", "LiquidityProvider")}
    PLAIN = {"lp": {"account_number": "bank_account_number", "iban": "bank_iban"}}

    def post(self, request):
        from django.apps import apps

        from apps.wallets.keys import get_key_manager

        self.need("bank", Access.FULL, "Your role sees bank details masked.")
        p = body(request)
        spec = self.KINDS.get(str(p.get("kind") or ""))
        if spec is None:
            bad("Unknown kind of bank account.", "kind")
        model = apps.get_model(*spec)
        try:
            acc = model.objects.filter(pk=p.get("id")).first()
        except (ValueError, TypeError, Exception):  # noqa: BLE001 — a malformed id is simply not found
            acc = None
        if acc is None:
            raise NotFound()
        out = {}
        plain = self.PLAIN.get(str(p.get("kind")))
        if plain:
            out = {k: (getattr(acc, f) or None) for k, f in plain.items()}
        else:
            km = get_key_manager()
            for f in ("account_number", "iban"):
                enc = getattr(acc, f"{f}_encrypted", "") or ""
                out[f] = km.decrypt(enc) if enc else None   # None: only the masked form was ever kept
        audit.log_event(AuditLog.Action.VIEW_SENSITIVE, target=acc, actor=request.user,
                        meta={"what": "full bank details", "fields": [k for k, v in out.items() if v]})
        resp = Response(out)
        resp["Cache-Control"] = "no-store"
        return resp
