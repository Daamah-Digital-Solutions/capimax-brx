"""M11-C3: chain transfers logged for market deals before the quantity was recorded have no units. A deal's
own record holds the units it moved: fill them in where the transfer is the deal's — its record completed
within ten minutes of the transfer (an offer that later sold the rest whole names other units, so a transfer
long before its completion is left empty rather than guessed). Mints and unlinked rows are left as they are."""
from datetime import timedelta

from django.db import migrations

FILL_TIME = timedelta(minutes=10)
DEALS = {"secondary_market.secondarymarketlisting": ("secondary_market", "SecondaryMarketListing"),
         "lp.lpmarketlisting": ("lp", "LPMarketListing")}


def fill(apps, schema_editor):
    Tx = apps.get_model("wallets", "WalletTransaction")
    for label, (app, model) in DEALS.items():
        Deal = apps.get_model(app, model)
        for tx in Tx.objects.filter(units__isnull=True, source_type=label).iterator():
            deal = Deal.objects.filter(pk=tx.source_id, status="completed").first()
            if deal is None or deal.completed_at is None or not deal.token_amount:
                continue
            if abs(deal.completed_at - tx.created_at) > FILL_TIME:
                continue
            Tx.objects.filter(pk=tx.pk).update(units=int(deal.token_amount))


class Migration(migrations.Migration):
    dependencies = [
        ("control", "0016_chain_balance_read"),
        ("wallets", "0018_wallettransaction_trace"),
        ("secondary_market", "0005_listing_units_at_sale"),
        ("lp", "0013_lptransaction_source_backfill"),
    ]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
