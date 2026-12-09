"""Older liquidity-provider entries: name the record that produced them where it can be told for
certain — the deal named in the entry's note, the profit entry written with its sale, the deposit of a
top-up credited in the same moment for the same amount. Anything else stays blank (never guessed).

A part of an installment plan sold on the secondary market was noted, before its fill had an id of its
own in the note, under the offer it was taken from. The entry was written before the transfer and the fill
completed after it; the fills of one offer ran one at a time (the offer's row was locked). So the entry
belongs to the first of the offer's parts — or the offer itself, sold whole at the end — to complete at or
after it, within the time one fill can take; nothing completes then → nothing is named."""
import re
from datetime import timedelta

from django.db import migrations

UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
PATTERNS = (
    (re.compile(rf"LP[- ]market (?:purchase of (?:installment-plan units, )?)?listing ({UUID})"), "lp.lpmarketlisting"),
    (re.compile(rf"secondary listing ({UUID})"), "secondary_market.secondarymarketlisting"),
)


# One fill: the gas top-up, the transfer and the plan split, each waiting at most 180 s for its receipt.
FILL_TIME = timedelta(minutes=10)


def _secondary_deal(Listing, listing_id, when):
    """The secondary deal an entry noted under `listing_id` belongs to (None when it cannot be told)."""
    from django.db.models import Q

    if not Listing.objects.filter(plan_part=True, notes=f"Part of listing {listing_id}").exists():
        return listing_id
    if when is None:
        return None
    first = (Listing.objects.filter(Q(plan_part=True, notes=f"Part of listing {listing_id}")
                                    | Q(pk=listing_id, status="completed"))
             .filter(completed_at__gte=when, completed_at__lte=when + FILL_TIME)
             .order_by("completed_at").values_list("pk", flat=True).first())
    return str(first) if first else None


def link(apps, schema_editor):
    T = apps.get_model("lp", "LPTransaction")
    Deposit = apps.get_model("wallets", "Deposit")
    Listing = apps.get_model("secondary_market", "SecondaryMarketListing")
    for t in T.objects.filter(source_type="").exclude(notes__isnull=True).exclude(notes=""):
        for rx, label in PATTERNS:
            m = rx.search(t.notes)
            if m:
                sid = m.group(1).lower()
                if label == "secondary_market.secondarymarketlisting":
                    sid = _secondary_deal(Listing, sid, t.processed_at or t.created_at)
                if sid:
                    T.objects.filter(pk=t.pk).update(source_type=label, source_id=str(sid))
                break
    # a profit entry is written with its sale, at the same moment
    for t in T.objects.filter(source_type="", tx_type="earning", notes__startswith="Profit on the sale"):
        sale = T.objects.filter(lp_id=t.lp_id, tx_type="sale", processed_at=t.processed_at).exclude(
            source_type="").first()
        if sale is not None:
            T.objects.filter(pk=t.pk).update(source_type=sale.source_type, source_id=sale.source_id)
    # a top-up: the one LP deposit of that user, amount and moment (within a minute) — only when unique
    for t in T.objects.filter(source_type="", tx_type="deposit", notes="Wallet top-up").select_related("lp"):
        when = t.processed_at or t.created_at
        found = list(Deposit.objects.filter(
            user_id=t.lp.user_id, target="lp", credited=True, amount=t.amount,
            credited_at__gte=when - timedelta(minutes=1), credited_at__lte=when + timedelta(minutes=1),
        ).values_list("pk", flat=True)[:2])
        if len(found) == 1:
            T.objects.filter(pk=t.pk).update(source_type="wallets.deposit", source_id=str(found[0]))


class Migration(migrations.Migration):
    dependencies = [("lp", "0012_lptransaction_source"), ("wallets", "0018_wallettransaction_trace"),
                    ("secondary_market", "0005_listing_units_at_sale")]

    operations = [migrations.RunPython(link, migrations.RunPython.noop)]
