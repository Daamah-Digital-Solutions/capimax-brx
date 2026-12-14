"""
DF-17 — reconciliation results & exceptions.

Each run checks one area and writes its findings to the exceptions list (`ReconException`),
one row per finding with a stable key: a later run updates the same row (still present or
not) instead of duplicating it, so an exception keeps its owner, status and actions taken
until it is resolved. Runs: gateways, bank, wallet ledger, operations, certificates, on-chain.
"""
from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal

from django.apps import apps
from django.db.models import Count, Q, Sum
from django.utils import timezone

from . import audit
from .models import ReconciliationRun, ReconException
from .refs import ref

ZERO = Decimal("0")

# --------------------------------------------------------------------------- #
# Expected / actual texts in Arabic. They are stored once, in English, with the figures inside;
# the reader's language is applied when they are shown or written to a file.
# --------------------------------------------------------------------------- #
_STATUS_AR = {"pending": "معلّق", "processing": "قيد التنفيذ", "approved": "معتمد", "failed": "فاشل",
              "completed": "مكتمل", "cancelled": "ملغى", "rejected": "مرفوض", "scheduled": "مجدول",
              "waiting": "بانتظار قبول المستلم"}
_FIXED_AR = {
    "purchase/top-up settled": "تسوية الشراء أو الشحن",
    "payment confirmed, not settled": "الدفع مؤكد ولم تتم التسوية",
    "single settlement": "تسوية واحدة فقط",
    "paid within 3 days": "الصرف خلال 3 أيام",
    "settled": "تمت التسوية",
    "certificate issued": "إصدار شهادة الملكية",
    "its record": "السجل المرتبط بالقيد",
    "record deleted": "السجل محذوف",
    "processed": "تمت المعالجة",
    "no certificate": "لا توجد شهادة",
    "a platform deposit / withdrawal": "إيداع أو سحب مسجل على المنصة",
    "credit on the bank statement": "قيد دائن في كشف البنك",
    "debit on the bank statement": "قيد مدين في كشف البنك",
    "not found on the statement": "غير موجود في الكشف",
    "the platform bank account that received it": "حساب المنصة البنكي الذي استلمه",
    "the platform bank account that paid it": "حساب المنصة البنكي الذي صرفه",
    "no account recorded": "لم يُسجل حساب",
    "one payment for the purchase": "دفعة واحدة لعملية الشراء",
    "one payment for the top-up": "دفعة واحدة لعملية الشحن",
    "one payment for the installment": "دفعة واحدة للقسط",
}
_PATTERNS_AR = [
    (re.compile(r"^entries (?P<a>\S+)$"), lambda m: f"مجموع القيود {m['a']}"),
    (re.compile(r"^balance (?P<a>\S+)$"), lambda m: f"الرصيد {m['a']}"),
    (re.compile(r"^paid by (?P<d>\S+)$"), lambda m: f"السداد بحلول {m['d']}"),
    (re.compile(r"^(?P<n>\d+) days overdue$"), lambda m: f"متأخر {m['n']} يوم"),
    (re.compile(r"^(?P<s>[a-z_]+) since (?P<d>.+)$"),
     lambda m: f"{_STATUS_AR.get(m['s'], m['s'].replace('_', ' '))} منذ {m['d']}"),
    (re.compile(r"^(?P<u>\S+) units \(free (?P<f>\S+)\)$"), lambda m: f"{m['u']} وحدة (منها {m['f']} حرة)"),
    (re.compile(r"^(?P<u>\S+) on-chain$"), lambda m: f"{m['u']} على البلوكشين"),
    (re.compile(r"^(?P<n>\d+) payments confirmed$"), lambda m: f"{m['n']} دفعات مؤكدة"),
    (re.compile(r"^delivered on (?P<d>\S+)$"), lambda m: f"التسليم في {m['d']}"),
    (re.compile(r"^failed: (?P<r>.*)$", re.S), lambda m: f"فشل: {m['r']}" if m["r"] else "فشل"),
]


def exception_text(text: str, lang: str = "en") -> str:
    """An exception's expected / actual text in the reader's language (unknown text unchanged)."""
    if lang != "ar" or not text:
        return text
    t = text.strip()
    if t in _FIXED_AR:
        return _FIXED_AR[t]
    for rx, fn in _PATTERNS_AR:
        m = rx.match(t)
        if m:
            return fn(m)
    return text
K = ReconException.Kind
WITHDRAWAL_SLA = timedelta(days=3)
STUCK_DEAL = timedelta(hours=2)


class _Collector:
    def __init__(self, run):
        self.run = run
        self.keys = set()
        self.checked = 0
        # C1: findings that could NOT be checked this time (e.g. the chain RPC failed): an open
        # exception with one of these keys stays open, and the record is not counted as matched.
        self.unchecked = set()

    def add(self, kind, key, *, subject=None, party=None, prop=None, amount=None, expected="", actual="",
            details=None, reopen=True, test=False):
        key = f"{kind}:{key}"[:160]
        self.keys.add(key)
        is_test = bool(test or getattr(party, "is_test", False) or getattr(prop, "is_test", False))
        defaults = dict(
            last_run=self.run, still_present=True,
            subject_type=subject._meta.label_lower if subject is not None else "",
            subject_id=str(subject.pk) if subject is not None else "",
            subject_ref=ref(subject)[:40] if subject is not None else "",
            party=party, property=prop, amount_usd=amount, expected=str(expected)[:120],
            actual=str(actual)[:120], details=details or {}, is_test=is_test,
        )
        obj, created = ReconException.objects.get_or_create(key=key, defaults={**defaults, "kind": kind,
                                                                               "first_run": self.run})
        if not created:
            for k, v in defaults.items():
                setattr(obj, k, v)
            if reopen and obj.status == ReconException.Status.RESOLVED:  # it came back
                obj.status = ReconException.Status.OPEN
                obj.resolved_at = None
                obj.resolved_by = None        # who resolved it before stays in the audit trail
            obj.save()


def _prop(slug):
    Property = apps.get_model("properties", "Property")
    return Property.objects.filter(slug=slug).first() if slug else None


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #
def _gateway(c: _Collector):
    Payment = apps.get_model("payments", "Payment")
    PaymentEvent = apps.get_model("control", "PaymentEvent")
    for p in Payment.objects.filter(status="succeeded").select_related(
            "investment__user", "investment__property", "deposit__user", "installment_payment__plan__investor",
            "installment_payment__plan__property"):
        c.checked += 1
        inv, dep, ip = p.investment, p.deposit, p.installment_payment
        settled = True
        if dep is not None:
            settled = bool(dep.credited)
        elif ip is not None:
            settled = ip.status == "paid"
        elif inv is not None:
            settled = inv.payment_status == "completed" or bool(inv.refunded_at)
        else:
            settled = False
        party, prop = _payer_of(p)   # M12-T: whoever paid — the top-up's owner, the plan's holder, the buyer
        if not settled:
            c.add(K.UNLINKED_PAYMENT, p.pk, subject=p, party=party, prop=prop, amount=p.amount,
                  expected="purchase/top-up settled", actual="payment confirmed, not settled")
        if (p.received_amount is not None and dep is None
                and p.received_amount < p.amount - _crypto_tolerance(p.amount)):
            # a top-up is credited exactly what arrived, and a shortfall within the accepted tolerance
            # completes the purchase by design — only a settled payment short beyond it is a difference
            c.add(K.AMOUNT_MISMATCH, p.pk, subject=p, party=party, amount=p.amount - p.received_amount,
                  expected=str(p.amount), actual=str(p.received_amount))
    # Reversals always need a look. Duplicates only when Stripe re-delivered the SAME event id
    # (NOW re-sending a status is its normal retry; processing is idempotent either way).
    for e in PaymentEvent.objects.filter(
            Q(is_reversal=True) | Q(is_duplicate=True, provider="stripe")).select_related("payment"):
        c.checked += 1
        kind = K.REVERSED_PAYMENT if e.is_reversal else K.DUPLICATE_EVENT
        payer, prop = _payer_of(e.payment)
        c.add(kind, e.pk, subject=e, party=payer, prop=prop, amount=_event_usd(e), expected="single settlement",
              actual=f"{e.provider} {e.event_type}", details={"payment": str(e.payment_id or ""),
                                                              "external_ref": e.external_ref})
    # D12: a genuine (signed) notification the platform could not process. Forged / unsigned ones
    # are only counted — anyone can post to a webhook URL.
    for e in (PaymentEvent.objects.filter(handled=False, signature_valid=True, is_reversal=False, is_duplicate=False)
              .select_related("payment")):
        c.checked += 1
        payer, prop = _payer_of(e.payment)
        c.add(K.UNHANDLED_EVENT, e.pk, subject=e, party=payer, prop=prop, amount=_event_usd(e), expected="processed",
              actual=f"{e.provider} {e.event_type}: {e.handling_error or 'not processed'}",
              details={"payment": str(e.payment_id or ""), "external_ref": e.external_ref, "error": e.handling_error})
    c.run.summary["unsigned_events"] = PaymentEvent.objects.filter(signature_valid=False).count()
    # D12: more than one confirmed payment for the same purchase, top-up or installment.
    for field, label in (("investment", "purchase"), ("deposit", "top-up"), ("installment_payment", "installment")):
        # an installment (or payoff) charge also names the plan's purchase: it is not a second charge for it
        only = {"installment_payment__isnull": True} if field == "investment" else {}
        groups = (Payment.objects.filter(status="succeeded", **{f"{field}__isnull": False}, **only)
                  .values(f"{field}_id").annotate(n=Count("pk"), total=Sum("amount")).filter(n__gt=1))
        for g in groups:
            pays = list(Payment.objects.filter(status="succeeded", **{f"{field}_id": g[f"{field}_id"]}, **only)
                        .order_by("created_at"))
            c.checked += 1
            first, extra = pays[0], pays[1:]
            party, prop = _payer_of(first)
            for x in extra:   # each charge beyond the first is a difference of its own (its own refund)
                c.add(K.DOUBLE_CHARGE, f"{field}:{g[field + '_id']}:{x.pk}", subject=x, party=party, prop=prop,
                      amount=x.amount_usd or x.received_amount or x.amount, expected=f"one payment for the {label}",
                      actual=f"{len(pays)} payments confirmed",
                      details={"payment": str(x.pk), "payments": [str(p.pk) for p in pays],
                               "first": str(first.pk), "record": str(g[field + "_id"])})


def _crypto_tolerance(due):
    from apps.payments.crypto_amounts import tolerance

    return tolerance(due or ZERO)


def _payer_of(pay):
    """(payer, property) of a payment — None, None when it is not known."""
    if pay is None:
        return None, None
    ip = pay.installment_payment if pay.installment_payment_id else None
    if ip is not None:
        return ip.plan.investor, ip.plan.property
    if pay.deposit_id:
        return pay.deposit.user, None
    inv = pay.investment if pay.investment_id else None
    return (inv.user, inv.property) if inv is not None else (None, None)


def _event_usd(e):
    """A notification's amount in USD: Stripe reports dollars (already divided by 100); NOWPayments reports
    the coin — valued at its payment's rate when known, else the payment's USD amount."""
    if e.provider == "stripe" or e.amount is None:
        return e.amount
    pay = e.payment
    if pay is not None and pay.fx_rate:
        return (e.amount * pay.fx_rate).quantize(Decimal("0.01"))
    return pay.amount if pay is not None else None


def _ledger(c: _Collector):
    UserBalance = apps.get_model("wallets", "UserBalance")
    BalanceTransaction = apps.get_model("wallets", "BalanceTransaction")
    sums = dict(
        (row["balance_id"], (row["cr"] or ZERO) - (row["dr"] or ZERO))
        # posted entries, as the wallet statement adds them up (a reversed entry never moved the balance)
        for row in BalanceTransaction.objects.filter(status="posted").values("balance_id").annotate(
            cr=Sum("amount", filter=Q(entry_type="credit")), dr=Sum("amount", filter=Q(entry_type="debit")))
    )
    for b in UserBalance.objects.select_related("user"):
        c.checked += 1
        net = sums.get(b.pk, ZERO)
        if (b.current_balance or ZERO) != net:
            c.add(K.LEDGER_DIFF, b.pk, subject=b, party=b.user, amount=(b.current_balance or ZERO) - net,
                  expected=f"entries {net}", actual=f"balance {b.current_balance}")
    unlinked = BalanceTransaction.objects.filter(source_type="").exclude(source__in=("test", "dev_fund"))
    c.run.summary["unlinked_entries"] = unlinked.count()  # shown on the data-quality screen
    _orphans(c, BalanceTransaction)
    _lp_ledger(c)


# LP money in / out of `current_balance` by ledger type (apps/lp: payments.services deposit,
# accounting fee_share/sale/earning, market_services purchase, payouts withdrawal).
LP_IN = ("deposit", "fee_share", "sale", "earning", "earnings")
LP_OUT = ("purchase",)


def lp_ledger_balance():
    """{lp id: balance the LP ledger explains}. A withdrawal counts while it holds the money
    (taken at request — `balance_debited`) unless it failed and was given back."""
    LPTransaction = apps.get_model("lp", "LPTransaction")
    done = Q(status="completed")
    rows = LPTransaction.objects.values("lp_id").annotate(
        i=Sum("amount", filter=done & Q(tx_type__in=LP_IN)),
        o=Sum("amount", filter=done & Q(tx_type__in=LP_OUT)),
        w=Sum("amount", filter=Q(tx_type="withdrawal", balance_debited=True) & ~Q(status="failed")))
    return {r["lp_id"]: (r["i"] or ZERO) - (r["o"] or ZERO) - (r["w"] or ZERO) for r in rows}


def _lp_ledger(c: _Collector):
    """D8: an LP's available balance must be explained by its own ledger."""
    LiquidityProvider = apps.get_model("lp", "LiquidityProvider")
    sums = lp_ledger_balance()
    for lp in LiquidityProvider.objects.select_related("user"):
        c.checked += 1
        net = sums.get(lp.pk, ZERO)
        if (lp.current_balance or ZERO) != net:
            c.add(K.LEDGER_DIFF, f"lp:{lp.pk}", subject=lp, party=lp.user,
                  amount=(lp.current_balance or ZERO) - net,
                  expected=f"entries {net}", actual=f"balance {lp.current_balance}")


def _orphans(c: _Collector, BalanceTransaction):
    """D21: a wallet entry whose record (withdrawal, purchase…) no longer exists."""
    by_type = {}
    for st, sid in BalanceTransaction.objects.exclude(source_type="").exclude(source_id="").values_list(
            "source_type", "source_id"):
        by_type.setdefault(st, set()).add(sid)
    for st, ids in by_type.items():
        try:
            M = apps.get_model(st)
        except (LookupError, ValueError):
            continue
        found = set()
        for chunk in _chunks(sorted(ids), 500):
            try:
                found |= {str(x) for x in M.objects.filter(pk__in=chunk).values_list("pk", flat=True)}
            except (ValueError, TypeError, Exception):  # noqa: BLE001 — malformed ids: checked one by one
                for one in chunk:
                    try:
                        if M.objects.filter(pk=one).exists():
                            found.add(one)
                    except (ValueError, TypeError, Exception):  # noqa: BLE001
                        pass
        missing = ids - found
        if not missing:
            continue
        for e in BalanceTransaction.objects.filter(source_type=st, source_id__in=missing).select_related("balance__user"):
            c.checked += 1
            c.add(K.LEDGER_DIFF, f"orphan:{e.pk}", subject=e, party=e.balance.user, amount=e.amount,
                  expected="its record", actual="record deleted",
                  details={"source_type": st, "source_id": e.source_id, "entry_type": e.entry_type})


def _chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _operations(c: _Collector):
    now = timezone.now()
    today = now.date()
    InstallmentPayment = apps.get_model("installments", "InstallmentPayment")
    for ip in InstallmentPayment.objects.filter(status__in=("pending", "missed"), plan__status="active",
                                                due_date__lt=today).select_related("plan__investor", "plan__property"):
        c.checked += 1
        c.add(K.OVERDUE_INSTALLMENT, ip.pk, subject=ip, party=ip.plan.investor, prop=ip.plan.property,
              amount=(ip.amount or ZERO) + (ip.fee_amount or ZERO), expected=f"paid by {ip.due_date}",
              actual=f"{(today - ip.due_date).days} days overdue",
              details={"sequence": ip.sequence, "plan": str(ip.plan_id), "status": ip.status})
    Withdrawal = apps.get_model("wallets", "Withdrawal")
    for wd in Withdrawal.objects.filter(status__in=("pending", "processing"), created_at__lt=now - WITHDRAWAL_SLA).select_related("user"):
        c.checked += 1
        c.add(K.UNMATCHED_WITHDRAWAL, wd.pk, subject=wd, party=wd.user, amount=wd.amount,
              expected="paid within 3 days", actual=f"{wd.status} since {wd.created_at:%Y-%m-%d}")
    # M12-C4: a gift, family or estate transfer that did not go out — past its delivery day still scheduled,
    # past the recipient's deadline still waiting, or failed (its units or amount went back to the sender)
    UnitTransfer = apps.get_model("transfers", "UnitTransfer")
    stuck = (Q(status="scheduled", deliver_on__lt=today - TRANSFER_GRACE)
             | Q(status="waiting", expires_at__lt=now - TRANSFER_GRACE) | Q(status="failed"))
    for t in UnitTransfer.objects.filter(stuck).select_related("sender", "recipient"):
        c.checked += 1
        actual = (f"failed: {t.closed_reason}"[:120] if t.status == "failed"
                  else f"{t.status} since {t.deliver_on:%Y-%m-%d}")
        c.add(K.TRANSFER_STUCK, t.pk, subject=t, party=t.sender, prop=_prop(t.property_slug),
              amount=t.amount or None, expected=f"delivered on {t.deliver_on:%Y-%m-%d}", actual=actual,
              details={"kind": t.kind, "asset": t.asset, "status": t.status},
              # a failed transfer is final: once resolved it stays resolved (still shown as present)
              reopen=t.status != "failed",
              test=bool(t.recipient_id and t.recipient.is_test))
    for label, slug_field in (("secondary_market.SecondaryMarketListing", "property_id"),
                              ("lp.LPMarketListing", "property_id")):
        M = apps.get_model(label)
        for lst in M.objects.filter(status="pending", updated_at__lt=now - STUCK_DEAL).select_related("seller"):
            c.checked += 1
            c.add(K.SETTLEMENT_FAILED, lst.pk, subject=lst, party=lst.seller, prop=_prop(getattr(lst, slug_field)),
                  amount=lst.total_value, expected="settled", actual=f"pending since {lst.updated_at:%Y-%m-%d %H:%M}")


def _certificates(c: _Collector):
    Investment = apps.get_model("investments", "Investment")
    qs = (Investment.objects.filter(payment_status="completed", refunded_at__isnull=True)
          .annotate(n=Count("certificates")).filter(n=0).select_related("user", "property"))
    c.checked += Investment.objects.filter(payment_status="completed", refunded_at__isnull=True).count()
    for inv in qs:
        c.add(K.PENDING_CERTIFICATE, inv.pk, subject=inv, party=inv.user, prop=inv.property,
              amount=inv.amount_invested, expected="certificate issued", actual="no certificate")


def _contract_state(token, c=None, pending=None):
    """C14: read the contract's own state (pause switch, units issued, cap) into its ContractCheck.
    Written only from a successful read; a failed read keeps the last real values + the error."""
    from apps.chain import service as chain

    from .models import ContractCheck

    rec, _ = ContractCheck.objects.get_or_create(token=token)
    addr = token.deployed_contract_address
    try:
        paused = chain.is_paused(addr)
        supply = chain.read_total_supply(addr)
        try:
            cap = chain.read_max_supply(addr)
        except Exception:  # noqa: BLE001 — older tokens have no cap function
            cap = None
    except Exception as exc:  # RPC down / wrong network: last real values stay, the error is shown
        rec.check_error = f"{type(exc).__name__}"[:160]
        rec.save(update_fields=["check_error", "updated_at"])
        if c is not None:   # not read: an open supply difference stays open
            c.unchecked.add(f"{K.OWNERSHIP_DIFF}:contract:{token.pk}"[:160])
        return
    rec.paused, rec.has_pause_switch = paused, paused is not None
    rec.onchain_supply, rec.max_supply = int(supply), (int(cap) if cap is not None else None)
    rec.checked_at, rec.check_error = timezone.now(), ""
    rec.save()
    if c is not None:
        _contract_supply(c, token, int(supply), rec, pending)


def _held_units(token) -> int:
    from django.db.models import Sum

    OwnershipToken = apps.get_model("wallets", "OwnershipToken")
    return int(OwnershipToken.objects.filter(property_id=token.property.slug, status="active")
               .aggregate(s=Sum("token_amount"))["s"] or 0)


CONTRACT_RECHECK_SECONDS = 2   # a purchase is minted a moment before its holding is saved
TRANSFER_GRACE = timedelta(days=1)   # the delivery run is daily: a day late is stuck, not just waiting


def _contract_supply(c: _Collector, token, supply: int, rec=None, pending=None):
    """M11-C4: the units issued on a property's contract against the units its holders own in the record
    (listed units included — they stay in the seller's wallet, only locked in the record). Units minted that
    no holding owns (or holdings the contract never issued) are an ownership difference on the contract
    itself. A difference is not flagged on this read: see _recheck_contracts."""
    c.checked += 1
    if supply == _held_units(token):
        return
    if pending is not None:          # read again with the others, after one wait
        pending.append((token, rec, supply))
        return
    _recheck_contracts(c, [(token, rec, supply)])


def _recheck_contracts(c: _Collector, pending):
    """A purchase is minted on the chain a moment before its holding is saved: every contract that differed
    is read again after one short wait, and flagged only if it still differs."""
    import time

    from django.conf import settings

    from apps.chain import service as chain

    if not pending:
        return
    time.sleep(getattr(settings, "CONTROL_CONTRACT_RECHECK_SECONDS", CONTRACT_RECHECK_SECONDS))
    for token, rec, supply in pending:
        try:
            again = int(chain.read_total_supply(token.deployed_contract_address))
        except Exception:  # noqa: BLE001 — the first read stands
            again = supply
        supply, held = again, _held_units(token)
        if rec is not None and rec.onchain_supply != supply:
            rec.onchain_supply = supply
            rec.save(update_fields=["onchain_supply", "updated_at"])
        _flag_contract(c, token, supply, held)


def _flag_contract(c: _Collector, token, supply: int, held: int):
    if supply != held:
        c.add(K.OWNERSHIP_DIFF, f"contract:{token.pk}", subject=token, prop=token.property,
              expected=f"{held} units held in the record", actual=f"{supply} issued on the contract",
              details={"contract": token.deployed_contract_address, "difference": supply - held})


def _onchain(c: _Collector):
    """Compare each holding with the token balance of the holder's wallet on-chain. Escrowed
    (listed) units may sit outside the wallet, so either the full or the unlocked amount
    counts as matching."""
    from apps.chain import service as chain

    TokenMetadata = apps.get_model("properties", "TokenMetadata")
    OwnershipToken = apps.get_model("wallets", "OwnershipToken")
    tokens = list(TokenMetadata.objects.exclude(deployed_contract_address="").select_related("property"))
    contracts = {t.property.slug: t.deployed_contract_address for t in tokens}
    pending = []
    for t in tokens:
        _contract_state(t, c, pending)
    _recheck_contracts(c, pending)
    from .models import ChainBalanceRead

    # a contract no longer deployed is not read any more: its old readings go
    ChainBalanceRead.objects.exclude(property_slug__in=list(contracts)).delete()

    def keep(wallet, slug, record, free, onchain, ok):
        if not record and not onchain:   # nothing on either side: no row
            ChainBalanceRead.objects.filter(wallet=wallet, property_slug=slug).delete()
            return
        ChainBalanceRead.objects.update_or_create(
            wallet=wallet, property_slug=slug,
            defaults=dict(contract=contracts[slug], units_record=record, units_free=free, units_onchain=onchain,
                          matches=ok, read_at=timezone.now()))

    held = set()
    for h in OwnershipToken.objects.filter(status="active", property_id__in=list(contracts)).select_related("wallet__user"):
        held.add((h.wallet_id, h.property_id))
        try:
            onchain = chain.read_balance(contracts[h.property_id], h.wallet.wallet_address)
        except Exception as exc:  # RPC down: NOT checked — never "matched", never clears an open difference
            c.unchecked.add(f"{K.OWNERSHIP_DIFF}:{h.pk}"[:160])
            _rpc_error(c, h.property_id, exc)
            continue
        c.checked += 1
        full, free = int(h.token_amount), int(h.token_amount) - int(h.locked_amount or 0)
        keep(h.wallet, h.property_id, full, free, int(onchain), onchain in (full, free))
        if onchain not in (full, free):
            c.add(K.OWNERSHIP_DIFF, h.pk, subject=h, party=h.wallet.user, prop=_prop(h.property_id),
                  expected=f"{full} units (free {free})", actual=f"{onchain} on-chain",
                  details={"contract": contracts[h.property_id], "wallet": h.wallet.wallet_address})
    _onchain_unrecorded(c, contracts, held, keep)


RPC_ERRORS_KEPT = 50        # a run's summary names this many read failures, then counts the rest
RPC_STOP_AFTER = 5          # consecutive failed reads: the RPC is taken as down and the reverse scan stops


def _rpc_error(c: _Collector, slug, exc):
    errs = c.run.summary.setdefault("rpc_errors", [])
    if len(errs) < RPC_ERRORS_KEPT:
        errs.append(f"{slug}: {type(exc).__name__}")
    else:
        c.run.summary["rpc_errors_more"] = int(c.run.summary.get("rpc_errors_more", 0)) + 1


def _onchain_unrecorded(c: _Collector, contracts, held, keep):
    """M10-C5, the other direction: units on a property's contract in a client wallet that holds none of
    it in the platform's records (a transfer the platform did not record, a sale it recorded but the chain
    did not carry out). Bounded by CONTROL_ONCHAIN_REVERSE_MAX reads per run."""
    from django.conf import settings

    from apps.chain import service as chain

    from .models import ChainBalanceRead

    UserWallet = apps.get_model("wallets", "UserWallet")
    Run = apps.get_model("control", "ReconciliationRun")
    budget = max(1, int(getattr(settings, "CONTROL_ONCHAIN_REVERSE_MAX", 2000)))
    pairs = [(w, slug) for w in UserWallet.objects.exclude(wallet_address="").order_by("created_at", "pk")
             .select_related("user") for slug in sorted(contracts) if (w.pk, slug) not in held]
    if len(pairs) > budget:
        # over the budget: each run starts where the last one stopped, so every wallet is read in turn;
        # the pairs left for later runs are not checked — their open differences stay open
        start = (Run.objects.filter(kind=c.run.kind).exclude(pk=c.run.pk).count() * budget) % len(pairs)
        pairs = pairs[start:] + pairs[:start]
        for w, slug in pairs[budget:]:
            c.unchecked.add(f"{K.OWNERSHIP_DIFF}:{w.pk}:{slug}"[:160])
        c.run.summary["unrecorded_not_checked"] = len(pairs) - budget
        pairs = pairs[:budget]
    failed = 0
    for i, (w, slug) in enumerate(pairs):
        key = f"{w.pk}:{slug}"
        if failed >= RPC_STOP_AFTER:   # the RPC is down: the rest are not checked, not waited on one by one
            for w2, slug2 in pairs[i:]:
                c.unchecked.add(f"{K.OWNERSHIP_DIFF}:{w2.pk}:{slug2}"[:160])
            c.run.summary["unrecorded_stopped"] = len(pairs) - i
            break
        try:
            onchain = int(chain.read_balance(contracts[slug], w.wallet_address))
        except Exception as exc:  # noqa: BLE001 — not checked: an open difference stays open
            failed += 1
            c.unchecked.add(f"{K.OWNERSHIP_DIFF}:{key}"[:160])
            _rpc_error(c, slug, exc)
            continue
        failed = 0
        c.checked += 1
        if onchain == 0:
            ChainBalanceRead.objects.filter(wallet=w, property_slug=slug).delete()
            continue
        keep(w, slug, 0, 0, onchain, False)
        c.add(K.OWNERSHIP_DIFF, key, subject=w, party=w.user, prop=_prop(slug),
              expected="0 units (no holding in the records)", actual=f"{onchain} on-chain",
              details={"contract": contracts[slug], "wallet": w.wallet_address})


def _line_usd(line):
    """An unmatched bank line's amount in US dollars, without its sign: as it is on a dollar account, else at the
    rate kept for its booking day (the latest on or before it); None when no rate is kept — the exception then
    shows no dollar figure rather than another currency's number (the line's own amount is in its details)."""
    from .models import FxRate

    amount, cur = abs(line.amount), (line.currency or "USD").upper()
    if cur == "USD":
        return amount
    fx = FxRate.objects.filter(currency=cur, rate_date__lte=line.booked_on).order_by("-rate_date").first()
    return (amount * fx.rate_to_usd).quantize(Decimal("0.01")) if fx else None


def _bank(c: _Collector):
    """Imported bank statement lines vs the platform's bank top-ups and bank withdrawals."""
    from . import bank
    from .models import BankStatementLine

    bank.match()
    Deposit = apps.get_model("wallets", "Deposit")
    Withdrawal = apps.get_model("wallets", "Withdrawal")
    for line in BankStatementLine.objects.select_related("account"):
        c.checked += 1
        if not line.matched_type:
            c.add(K.BANK_UNMATCHED, line.pk, subject=line, amount=_line_usd(line),
                  expected="a platform deposit / withdrawal", actual=f"{line.booked_on} {line.amount} {line.reference}"[:120],
                  details={"account": line.account.label, "reference": line.reference,
                           "direction": "in" if line.amount > 0 else "out",
                           "amount": str(line.amount), "currency": (line.currency or "USD").upper()})
    # A bank transfer that names no platform account can never be checked against a statement: raise it
    # instead of skipping it silently, so finance assigns the account.
    for d in Deposit.objects.filter(payment_method="bank", credited=True, platform_account__isnull=True).select_related("user"):
        c.checked += 1
        c.add(K.BANK_NO_ACCOUNT, f"dep:{d.pk}", subject=d, party=d.user, amount=d.amount,
              expected="the platform bank account that received it", actual="no account recorded")
    for w in Withdrawal.objects.filter(method="bank", status="completed", platform_account__isnull=True).select_related("user"):
        c.checked += 1
        c.add(K.BANK_NO_ACCOUNT, f"wd:{w.pk}", subject=w, party=w.user, amount=w.amount,
              expected="the platform bank account that paid it", actual="no account recorded")
    covered = bank.coverage()
    matched_dep = set(BankStatementLine.objects.filter(matched_type="wallets.deposit").values_list("matched_id", flat=True))
    matched_wd = set(BankStatementLine.objects.filter(matched_type="wallets.withdrawal").values_list("matched_id", flat=True))
    for d in Deposit.objects.filter(payment_method="bank", credited=True, platform_account__isnull=False).select_related("user"):
        span = covered.get(d.platform_account_id)
        when = (d.credited_at or d.created_at).date()
        if not span or not (span[0] <= when <= span[1]):
            continue  # no statement imported for that account and date yet
        c.checked += 1
        if str(d.pk) not in matched_dep:
            c.add(K.BANK_MISSING, f"dep:{d.pk}", subject=d, party=d.user, amount=d.amount,
                  expected="credit on the bank statement", actual="not found on the statement")
    for w in Withdrawal.objects.filter(method="bank", status="completed", platform_account__isnull=False).select_related("user"):
        span = covered.get(w.platform_account_id)
        when = (w.processed_at or w.created_at).date()
        if not span or not (span[0] <= when <= span[1]):
            continue
        c.checked += 1
        if str(w.pk) not in matched_wd:
            c.add(K.BANK_MISSING, f"wd:{w.pk}", subject=w, party=w.user, amount=w.amount,
                  expected="debit on the bank statement", actual="not found on the statement")
    # D12: liquidity providers' bank withdrawals are checked against the statements too.
    LPTransaction = apps.get_model("lp", "LPTransaction")
    lp_wd = LPTransaction.objects.filter(tx_type="withdrawal", withdrawal_method="bank", status="completed")
    matched_lp = set(BankStatementLine.objects.filter(matched_type="lp.lptransaction").values_list("matched_id", flat=True))
    for t in lp_wd.filter(platform_account__isnull=True).select_related("lp__user"):
        c.checked += 1
        c.add(K.BANK_NO_ACCOUNT, f"lpwd:{t.pk}", subject=t, party=t.lp.user, amount=t.amount,
              expected="the platform bank account that paid it", actual="no account recorded")
    for t in lp_wd.filter(platform_account__isnull=False).select_related("lp__user"):
        span = covered.get(t.platform_account_id)
        when = (t.processed_at or t.created_at).date()
        if not span or not (span[0] <= when <= span[1]):
            continue
        c.checked += 1
        if str(t.pk) not in matched_lp:
            c.add(K.BANK_MISSING, f"lpwd:{t.pk}", subject=t, party=t.lp.user, amount=t.amount,
                  expected="debit on the bank statement", actual="not found on the statement")


CHECKS = {
    ReconciliationRun.Kind.GATEWAY: _gateway,
    ReconciliationRun.Kind.BANK: _bank,
    ReconciliationRun.Kind.LEDGER: _ledger,
    ReconciliationRun.Kind.OPERATIONS: _operations,
    ReconciliationRun.Kind.CERTIFICATES: _certificates,
    ReconciliationRun.Kind.ONCHAIN: _onchain,
}
# Which exception kinds each run owns (so a run only clears what it checks).
OWNED = {
    ReconciliationRun.Kind.GATEWAY: {K.UNLINKED_PAYMENT, K.AMOUNT_MISMATCH, K.DUPLICATE_EVENT, K.REVERSED_PAYMENT,
                                     K.UNHANDLED_EVENT, K.DOUBLE_CHARGE},
    ReconciliationRun.Kind.BANK: {K.BANK_UNMATCHED, K.BANK_MISSING, K.BANK_NO_ACCOUNT},
    ReconciliationRun.Kind.LEDGER: {K.LEDGER_DIFF},
    ReconciliationRun.Kind.OPERATIONS: {K.OVERDUE_INSTALLMENT, K.UNMATCHED_WITHDRAWAL, K.SETTLEMENT_FAILED,
                                        K.TRANSFER_STUCK},
    ReconciliationRun.Kind.CERTIFICATES: {K.PENDING_CERTIFICATE},
    ReconciliationRun.Kind.ONCHAIN: {K.OWNERSHIP_DIFF},
}


def run(kind, user=None) -> ReconciliationRun:
    r = ReconciliationRun.objects.create(kind=kind, triggered_by=user)
    c = _Collector(r)
    with audit.suspended():
        CHECKS[kind](c)
        # Findings of this kind not seen this time are no longer present.
        gone = (ReconException.objects.filter(kind__in=OWNED[kind], still_present=True)
                .exclude(key__in=c.keys).exclude(key__in=c.unchecked))
        gone.update(still_present=False, last_run=r)
        r.checked = c.checked
        r.exceptions_found = len(c.keys)
        r.matched = max(0, c.checked - len(c.keys))
        if c.unchecked:
            r.summary["not_checked"] = len(c.unchecked)
        r.finished_at = timezone.now()
        r.save()
    return r


def run_all(user=None) -> list:
    return [run(k, user) for k in (ReconciliationRun.Kind.GATEWAY, ReconciliationRun.Kind.BANK, ReconciliationRun.Kind.LEDGER,
                                    ReconciliationRun.Kind.OPERATIONS, ReconciliationRun.Kind.CERTIFICATES,
                                    ReconciliationRun.Kind.ONCHAIN)]


# --------------------------------------------------------------------------- #
# Jobs + nightly schedule
# --------------------------------------------------------------------------- #
from .jobs import enqueue, handler  # noqa: E402
from .schedules import RECURRING  # noqa: E402


def heal() -> dict:
    """Re-derive what live post-commit hooks keep up to date (FX stamps, the platform ledger),
    so a hook that failed once (logged, never raised) is corrected by the next night. Both are
    idempotent: a record already right is left as is."""
    from . import audit, fx, platform_ledger

    with audit.suspended():
        return {"payment_fx": fx.backfill(), "platform_ledger": platform_ledger.backfill()}


@handler("reconciliation")
def _job(job):
    healed = heal() if job.params.get("heal", True) else {}
    kinds = job.params.get("kinds") or [k for k in CHECKS]
    runs = [run(k, job.requested_by) for k in kinds]
    job.row_count = sum(r.exceptions_found for r in runs)
    job.result = {"healed": healed,
                  "runs": [{"kind": r.kind, "id": str(r.pk), "checked": r.checked,
                            "exceptions": r.exceptions_found} for r in runs]}


def _due(now):
    from .models import ControlJob

    if now.hour < 2:  # nightly, after 02:00 server time
        return False
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return not ControlJob.objects.filter(kind="reconciliation", created_at__gte=start,
                                         title="Nightly reconciliation").exists()


RECURRING.append(("nightly_reconciliation", _due,
                  lambda now: enqueue("reconciliation", title="Nightly reconciliation", start_now=False)))
