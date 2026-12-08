"""Backfill for 0007: link takeovers of a whole installment plan made before the link existed, and
freeze every earlier holding as it stood when it was handed over. A migration of its own, after the
columns exist: PostgreSQL will not build the new column's index in a transaction that already wrote
rows ("pending trigger events")."""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import migrations

WINDOW = timedelta(minutes=2)
ZERO = Decimal("0")
CENT = Decimal("0.01")
TRANSFER_METHOD = {"gift": "gift", "family": "family_transfer", "estate": "estate"}


def _q(v):
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


class _Book:
    """The plans as they are now, and how to see one as it stood at an earlier moment: a part split
    off later is still in it then (its plan_split row and its share of every row came out of it)."""

    def __init__(self, apps):
        self.Investment = apps.get_model("investments", "Investment")
        Plan = apps.get_model("installments", "InstallmentPlan")
        Payment = apps.get_model("installments", "InstallmentPayment")
        self.plans = {p.pk: p for p in Plan.objects.all()}
        self.children = {}
        for p in self.plans.values():
            if p.split_from_id:
                self.children.setdefault(p.split_from_id, []).append(p)
        self.rows = {}
        for r in Payment.objects.all():
            self.rows.setdefault(r.plan_id, []).append(r)
        self.own = {}
        for inv in (self.Investment.objects.filter(is_installment=True, installment_plan__isnull=False)
                    .order_by("created_at")):
            self.own.setdefault(inv.installment_plan_id, inv)

    def subtree(self, plan_id):
        out = [plan_id]
        for c in self.children.get(plan_id, ()):
            out += self.subtree(c.pk)
        return out

    def as_of(self, plan_id, at):
        """The plans whose units were still `plan_id`'s at `at` (itself + parts split off from `at` on)."""
        out = [plan_id]
        for c in self.children.get(plan_id, ()):
            if c.created_at >= at:
                out += self.subtree(c.pk)
        return out

    def units(self, plan_ids, at):
        n = 0
        for pid in plan_ids:
            own, plan = self.own.get(pid), self.plans[pid]
            n += int(own.token_amount) if own else 0
            # forfeited at a default after `at`: still the plan's then
            if plan.status == "defaulted" and plan.forfeited_tokens and (plan.defaulted_at is None
                                                                        or plan.defaulted_at >= at):
                n += int(plan.forfeited_tokens)
        return n

    def total(self, plan_ids, field):
        return sum((Decimal(getattr(self.own[pid], field) or 0) for pid in plan_ids if pid in self.own), ZERO)

    def all_rows(self, plan_ids):
        return [r for pid in plan_ids for r in self.rows.get(pid, ())]


def _whole_handovers(apps, book):
    """(plan id, new holder id, property slug, when, method, units) of every handover of a WHOLE plan
    on record. A part sale / transfer made a new plan of its own (split off from the plan at that
    moment) — those are not handovers of the plan."""
    Listing = apps.get_model("secondary_market", "SecondaryMarketListing")
    LPListing = apps.get_model("lp", "LPMarketListing")
    Transfer = apps.get_model("transfers", "UnitTransfer")

    def split_then(plan_id, at, holder):
        return any(abs((c.created_at - at).total_seconds()) <= WINDOW.total_seconds()
                   and c.pk in book.own and book.own[c.pk].user_id == holder
                   for c in book.children.get(plan_id, ()))

    out = []
    for l in Listing.objects.filter(status="completed", plan__isnull=False, buyer__isnull=False,
                                    completed_at__isnull=False):
        if l.plan_part and split_then(l.plan_id, l.completed_at, l.buyer_id):
            continue
        out.append((l.plan_id, l.buyer_id, l.property_id, l.completed_at, "secondary_market", l.token_amount))
    for l in LPListing.objects.filter(status="completed", plan__isnull=False, lp__isnull=False,
                                      completed_at__isnull=False).select_related("lp"):
        if split_then(l.plan_id, l.completed_at, l.lp.user_id):
            continue
        out.append((l.plan_id, l.lp.user_id, l.property_id, l.completed_at, "lp_market", l.token_amount))
    for t in Transfer.objects.filter(plan__isnull=False, recipient__isnull=False, delivered_at__isnull=False):
        if split_then(t.plan_id, t.delivered_at, t.recipient_id) or t.kind not in TRANSFER_METHOD:
            continue
        out.append((t.plan_id, t.recipient_id, t.property_slug, t.delivered_at, TRANSFER_METHOD[t.kind], t.units))
    return sorted(out, key=lambda h: h[3])


def _close_own(book, inv, plan_id, until):
    """The plan's own purchase as it stood when the plan was handed over (`until`)."""
    ids = book.as_of(plan_id, until)
    paid = sum((Decimal(r.amount) for r in book.all_rows(ids)
                if r.status == "paid" and (r.paid_at is None or r.paid_at < until)), ZERO)
    down = book.total(ids, "down_payment_amount") if inv.payment_status == "completed" else ZERO
    upfront = down
    if inv.payment_method == "plan_split":
        upfront += sum((Decimal(r.amount) for r in book.all_rows(ids)
                        if r.status == "paid" and r.paid_at and r.paid_at < inv.created_at), ZERO)
    return dict(closed_units=book.units(ids, until), closed_value=book.total(ids, "amount_invested"),
                closed_paid=down + paid, closed_upfront=upfront)


def _taker_now(book, inv, plan_id, start, end):
    """A takeover row written before parts sold off the plan reduced it: the parts sold while it held
    the plan leave it at its own price (as apps/installments/split.py does now), and a default while
    it held the plan leaves it the kept units."""
    amount, units = Decimal(inv.amount_invested), int(inv.token_amount)
    for c in sorted(book.children.get(plan_id, ()), key=lambda p: p.created_at):
        if c.created_at <= start or (end is not None and c.created_at >= end):
            continue
        sold = book.units(book.subtree(c.pk), c.created_at)
        # the plan's units just before this part left it (this part and the later ones still in)
        before = book.units(book.as_of(plan_id, c.created_at), c.created_at)
        if sold and before:
            amount -= _q(amount * sold / before)
            units -= sold
    plan = book.plans[plan_id]
    if (plan.status == "defaulted" and plan.forfeited_tokens and plan.defaulted_at is not None
            and plan.defaulted_at >= start and (end is None or plan.defaulted_at < end)):
        units = int(book.own[plan_id].token_amount) if plan_id in book.own else units
    return amount, units


def _close_taker(book, amount, inv, plan_id, until):
    ids = book.as_of(plan_id, until)
    rows = book.all_rows(ids)
    paid = [r for r in rows if r.status == "paid" and r.paid_at]
    before = sum((Decimal(r.amount) for r in paid if r.paid_at < inv.created_at), ZERO)
    cash = max(ZERO, amount - (sum((Decimal(r.amount) for r in rows), ZERO) - before))
    since = sum((Decimal(r.amount) for r in paid if inv.created_at <= r.paid_at < until), ZERO)
    return cash + since, cash


def link_taken_over_plans(apps, schema_editor):
    """Takeovers of a WHOLE installment plan made before the link existed: the new holder's cost row
    (written in the same transaction as the handover, seconds apart, same channel, same units) is
    linked to the plan; every earlier holding is frozen as it stood when it was handed over (the parts
    split off since are added back), and a takeover row is reduced by the parts sold off while it held
    the plan — what the live code (apps/investments/services.py, split.py) records from now on."""
    book = _Book(apps)
    Investment = book.Investment
    free = Investment.objects.filter(assumed_plan__isnull=True, is_installment=False, payment_status="completed")
    taken = set()
    linked = set()
    for plan_id, user_id, slug, at, method, units in _whole_handovers(apps, book):
        rows = [r for r in free.filter(user_id=user_id, property__slug=slug, payment_method=method,
                                       token_amount=units, created_at__range=(at - WINDOW, at + WINDOW))
                if r.pk not in linked]
        if not rows:
            continue
        inv = min(rows, key=lambda r: abs((r.created_at - at).total_seconds()))
        Investment.objects.filter(pk=inv.pk).update(assumed_plan_id=plan_id)
        linked.add(inv.pk)
        taken.add(plan_id)

    for plan_id in taken:
        own = book.own.get(plan_id)
        takers = list(Investment.objects.filter(assumed_plan_id=plan_id).order_by("created_at"))
        chain = ([own] if own is not None else []) + takers
        for i, held in enumerate(chain):
            nxt = chain[i + 1] if i + 1 < len(chain) else None
            until = nxt.created_at if nxt is not None else None
            if held.assumed_plan_id == plan_id:
                amount, units = _taker_now(book, held, plan_id, held.created_at, until)
                fields = {"amount_invested": amount, "token_amount": units}
                if until is not None:
                    paid, upfront = _close_taker(book, amount, held, plan_id, until)
                    fields.update(closed_at=until, closed_units=units, closed_value=amount,
                                  closed_paid=paid, closed_upfront=upfront)
                Investment.objects.filter(pk=held.pk).update(**fields)
            elif until is not None:
                Investment.objects.filter(pk=held.pk).update(closed_at=until,
                                                             **_close_own(book, held, plan_id, until))


class Migration(migrations.Migration):

    dependencies = [
        ("investments", "0007_investment_assumed_plan"),
        ("installments", "0007_installmentplan_acquired_at_and_more"),
        ("secondary_market", "0005_listing_units_at_sale"),
        ("lp", "0011_listing_units_at_sale"),
        ("transfers", "0004_unittransfer_plan"),
    ]

    operations = [migrations.RunPython(link_taken_over_plans, migrations.RunPython.noop)]
