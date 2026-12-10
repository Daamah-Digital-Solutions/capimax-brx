"""M10-C3: a secondary sale of part of a plan is its own completed record, created after the money moved.
Entries written before they were re-pointed at it still name the offer (still listed for the rest), so the
entry read the offer's status and no counterparty (or, once the rest of the offer sold whole, the other
buyer). Re-point each at the deal completed first within ten minutes after it — one of the offer's parts, or
the offer itself once it completed — the same rule as lp 0013; when that cannot be told it stays."""
from datetime import timedelta

from django.db import migrations
from django.db.models import Q

FILL_TIME = timedelta(minutes=10)
SOURCES = ("secondary_market_sale", "secondary_market_purchase")


def relink(apps, schema_editor):
    Entry = apps.get_model("wallets", "BalanceTransaction")
    Listing = apps.get_model("secondary_market", "SecondaryMarketListing")
    label = "secondary_market.secondarymarketlisting"
    offers = set(Listing.objects.filter(plan_part=True).values_list("notes", flat=True))
    for e in Entry.objects.filter(source__in=SOURCES, source_type=label).iterator():
        if f"Part of listing {e.source_id}" not in offers:
            continue
        deal = (Listing.objects.filter(Q(plan_part=True, notes=f"Part of listing {e.source_id}")
                                       | Q(pk=e.source_id, status="completed"))
                .filter(completed_at__gte=e.created_at, completed_at__lte=e.created_at + FILL_TIME)
                .order_by("completed_at").values_list("pk", flat=True).first())
        if deal and str(deal) != e.source_id:
            Entry.objects.filter(pk=e.pk).update(source_id=str(deal))


class Migration(migrations.Migration):
    dependencies = [
        ("control", "0014_ledger_fee_to_revenue"),
        ("wallets", "0018_wallettransaction_trace"),
        ("secondary_market", "0005_listing_units_at_sale"),
    ]
    operations = [migrations.RunPython(relink, migrations.RunPython.noop)]
