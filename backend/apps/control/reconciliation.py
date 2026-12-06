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
              "completed": "مكتمل", "cancelled": "ملغى", "rejected": "مرفوض"}
_FIXED_AR = {
    "purchase/top-up settled": "تسوية الشراء أو الشحن",
    "payment confirmed, not settled": "الدفع مؤكد ولم تتم التسوية",
    "single settlement": "تسوية واحدة فقط",
    "paid within 3 days": "الصرف خلال 3 أيام",
    "settled": "تمت التسوية",
    "certificate issued": "إصدار شهادة الملكية",
    "no certificate": "لا توجد شهادة",
    "a platform deposit / withdrawal": "إيداع أو سحب مسجل على المنصة",
    "credit on the bank statement": "قيد دائن في كشف البنك",
    "debit on the bank statement": "قيد مدين في كشف البنك",
    "not found on the statement": "غير موجود في الكشف",
}
_PATTERNS_AR = [
    (re.compile(r"^entries (?P<a>\S+)$"), lambda m: f"مجموع القيود {m['a']}"),
    (re.compile(r"^balance (?P<a>\S+)$"), lambda m: f"الرصيد {m['a']}"),
    (re.compile(r"^paid by (?P<d>\S+)$"), lambda m: f"السداد بحلول {m['d']}"),
    (re.compile(r"^(?P<n>\d+) days overdue$"), lambda m: f"متأخر {m['n']} يوم"),
    (re.compile(r"^(?P<s>[a-z_]+) since (?P<d>.+)$"),
     lambda m: f"{_STATUS_AR.get(m['s'], m['s'].replace('_', ' '))} منذ {m['d']}"),
    (re.compile(r"^(?P<u>\S+) units \(free (?P<f>\S+)\)$"), lambda m: f"{m['u']} وحدة (منها {m['f']} حرة)"),
    (re.compile(r"^(?P<u>\S+) on-chain$"), lambda m: f"{m['u']} على البلوك تشين"),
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

    def add(self, kind, key, *, subject=None, party=None, prop=None, amount=None, expected="", actual="",
            details=None):
        key = f"{kind}:{key}"[:160]
        self.keys.add(key)
        is_test = bool(getattr(party, "is_test", False) or getattr(prop, "is_test", False))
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
            if obj.status == ReconException.Status.RESOLVED:  # it came back
                obj.status = ReconException.Status.OPEN
                obj.resolved_at = None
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
    for p in Payment.objects.filter(status="succeeded").select_related("investment", "deposit", "installment_payment"):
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
        party = (dep.user if dep else inv.user if inv else None)
        if not settled:
            c.add(K.UNLINKED_PAYMENT, p.pk, subject=p, party=party, amount=p.amount,
                  expected="purchase/top-up settled", actual="payment confirmed, not settled")
        if p.received_amount is not None and p.received_amount < p.amount:
            c.add(K.AMOUNT_MISMATCH, p.pk, subject=p, party=party, amount=p.amount - p.received_amount,
                  expected=str(p.amount), actual=str(p.received_amount))
    # Reversals always need a look. Duplicates only when Stripe re-delivered the SAME event id
    # (NOW re-sending a status is its normal retry; processing is idempotent either way).
    for e in PaymentEvent.objects.filter(
            Q(is_reversal=True) | Q(is_duplicate=True, provider="stripe")).select_related("payment"):
        c.checked += 1
        kind = K.REVERSED_PAYMENT if e.is_reversal else K.DUPLICATE_EVENT
        c.add(kind, e.pk, subject=e, amount=e.amount, expected="single settlement",
              actual=f"{e.provider} {e.event_type}", details={"payment": str(e.payment_id or ""),
                                                              "external_ref": e.external_ref})


def _ledger(c: _Collector):
    UserBalance = apps.get_model("wallets", "UserBalance")
    BalanceTransaction = apps.get_model("wallets", "BalanceTransaction")
    sums = dict(
        (row["balance_id"], (row["cr"] or ZERO) - (row["dr"] or ZERO))
        for row in BalanceTransaction.objects.values("balance_id").annotate(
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


def _operations(c: _Collector):
    now = timezone.now()
    today = now.date()
    InstallmentPayment = apps.get_model("installments", "InstallmentPayment")
    for ip in InstallmentPayment.objects.filter(status__in=("pending", "missed"), due_date__lt=today).select_related("plan__investor", "plan__property"):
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
    c.checked += Investment.objects.filter(payment_status="completed").count()
    for inv in qs:
        c.add(K.PENDING_CERTIFICATE, inv.pk, subject=inv, party=inv.user, prop=inv.property,
              amount=inv.amount_invested, expected="certificate issued", actual="no certificate")


def _onchain(c: _Collector):
    """Compare each holding with the token balance of the holder's wallet on-chain. Escrowed
    (listed) units may sit outside the wallet, so either the full or the unlocked amount
    counts as matching."""
    from apps.chain import service as chain

    TokenMetadata = apps.get_model("properties", "TokenMetadata")
    OwnershipToken = apps.get_model("wallets", "OwnershipToken")
    contracts = {t.property.slug: t.deployed_contract_address
                 for t in TokenMetadata.objects.exclude(deployed_contract_address="").select_related("property")}
    for h in OwnershipToken.objects.filter(status="active", property_id__in=list(contracts)).select_related("wallet__user"):
        c.checked += 1
        try:
            onchain = chain.read_balance(contracts[h.property_id], h.wallet.wallet_address)
        except Exception as exc:  # RPC down: record once per run as a failed check, not a diff
            c.run.summary.setdefault("rpc_errors", []).append(f"{h.property_id}: {type(exc).__name__}")
            continue
        full, free = int(h.token_amount), int(h.token_amount) - int(h.locked_amount or 0)
        if onchain not in (full, free):
            c.add(K.OWNERSHIP_DIFF, h.pk, subject=h, party=h.wallet.user, prop=_prop(h.property_id),
                  expected=f"{full} units (free {free})", actual=f"{onchain} on-chain",
                  details={"contract": contracts[h.property_id], "wallet": h.wallet.wallet_address})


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
            c.add(K.BANK_UNMATCHED, line.pk, subject=line, amount=abs(line.amount),
                  expected="a platform deposit / withdrawal", actual=f"{line.booked_on} {line.amount} {line.reference}"[:120],
                  details={"account": line.account.label, "reference": line.reference,
                           "direction": "in" if line.amount > 0 else "out"})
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
        when = (w.processed_at or w.updated_at).date()
        if not span or not (span[0] <= when <= span[1]):
            continue
        c.checked += 1
        if str(w.pk) not in matched_wd:
            c.add(K.BANK_MISSING, f"wd:{w.pk}", subject=w, party=w.user, amount=w.amount,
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
    ReconciliationRun.Kind.GATEWAY: {K.UNLINKED_PAYMENT, K.AMOUNT_MISMATCH, K.DUPLICATE_EVENT, K.REVERSED_PAYMENT},
    ReconciliationRun.Kind.BANK: {K.BANK_UNMATCHED, K.BANK_MISSING},
    ReconciliationRun.Kind.LEDGER: {K.LEDGER_DIFF},
    ReconciliationRun.Kind.OPERATIONS: {K.OVERDUE_INSTALLMENT, K.UNMATCHED_WITHDRAWAL, K.SETTLEMENT_FAILED},
    ReconciliationRun.Kind.CERTIFICATES: {K.PENDING_CERTIFICATE},
    ReconciliationRun.Kind.ONCHAIN: {K.OWNERSHIP_DIFF},
}


def run(kind, user=None) -> ReconciliationRun:
    r = ReconciliationRun.objects.create(kind=kind, triggered_by=user)
    c = _Collector(r)
    with audit.suspended():
        CHECKS[kind](c)
        # Findings of this kind not seen this time are no longer present.
        gone = ReconException.objects.filter(kind__in=OWNED[kind], still_present=True).exclude(key__in=c.keys)
        gone.update(still_present=False, last_run=r)
        r.checked = c.checked
        r.exceptions_found = len(c.keys)
        r.matched = max(0, c.checked - len(c.keys))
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
