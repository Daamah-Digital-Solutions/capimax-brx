"""Chain movement trace (Control Center C2 / C8): what each WalletTransaction belongs to.

The backfill only fills rows it can match to EXACTLY ONE business record (a deal / transfer by its
settlement hash, a mint by wallet + token + amount + mint time); anything ambiguous stays blank.
It never changes tx_hash, block or amount.
"""
import datetime as dt

from django.db import migrations, models

OFFCHAIN = "offchain:"


def backfill(apps, schema_editor):
    WT = apps.get_model("wallets", "WalletTransaction")
    SML = apps.get_model("secondary_market", "SecondaryMarketListing")
    LPL = apps.get_model("lp", "LPMarketListing")
    UT = apps.get_model("transfers", "UnitTransfer")
    Inv = apps.get_model("investments", "Investment")
    TM = apps.get_model("properties", "TokenMetadata")

    contracts = {t["property__slug"]: t["deployed_contract_address"]
                 for t in TM.objects.exclude(deployed_contract_address="").values("property__slug",
                                                                                   "deployed_contract_address")}

    def contract(slug, tx_hash):
        return "" if str(tx_hash).startswith(OFFCHAIN) else contracts.get(slug, "")

    # ---- transfers: one deal / transfer per settlement hash
    def owners(model, label, hash_field, seller_of, buyer_of, slug_of, units_of):
        by_hash = {}
        for obj in model.objects.exclude(**{hash_field: ""}):
            by_hash.setdefault(getattr(obj, hash_field), []).append(obj)
        for h, objs in by_hash.items():
            if len(objs) != 1:
                continue
            obj = objs[0]
            rows = list(WT.objects.filter(tx_hash=h, tx_type="transfer", source_type="").select_related("wallet"))
            if not rows or len(rows) > 2:
                continue
            seller_id, buyer_id = seller_of(obj), buyer_of(obj)
            for r in rows:
                other = next((o for o in rows if o.pk != r.pk), None)
                uid = r.wallet.user_id
                r.direction = "out" if uid == seller_id else ("in" if uid == buyer_id else "")
                r.counterparty = other.wallet.wallet_address if other is not None else ""
                r.source_type, r.source_id = label, str(obj.pk)
                r.property_slug = slug_of(obj) or ""
                r.units = units_of(obj)
                r.contract_address = contract(r.property_slug, h)
                r.save(update_fields=["direction", "counterparty", "source_type", "source_id", "property_slug",
                                      "units", "contract_address"])

    owners(SML, "secondary_market.secondarymarketlisting", "settlement_tx_hash",
           lambda o: o.seller_id, lambda o: o.buyer_id, lambda o: o.property_id,
           lambda o: None)   # a partial plan sale moves fewer units than the listing: leave blank
    lp_user = {lp.pk: lp.user_id for lp in apps.get_model("lp", "LiquidityProvider").objects.all()}
    owners(LPL, "lp.lpmarketlisting", "settlement_tx_hash",
           lambda o: o.seller_id, lambda o: lp_user.get(o.lp_id), lambda o: o.property_id,
           lambda o: None)
    owners(UT, "transfers.unittransfer", "tx_hash",
           lambda o: o.sender_id, lambda o: o.recipient_id, lambda o: o.property_slug,
           lambda o: int(o.units) or None)

    # ---- mints: the one purchase minted into that wallet for that amount at that time
    taken = set(WT.objects.filter(source_type="investments.investment").values_list("source_id", flat=True))
    for r in WT.objects.filter(tx_type="mint", source_type=""):
        win = dt.timedelta(minutes=10)
        cands = [i for i in Inv.objects.filter(wallet_id=r.wallet_id, token_symbol=r.token_symbol,
                                                amount_invested=r.amount, tokens_minted=True,
                                                minted_at__gte=r.created_at - win, minted_at__lte=r.created_at + win)
                 .select_related("property") if str(i.pk) not in taken]
        if len(cands) != 1:
            continue
        inv = cands[0]
        taken.add(str(inv.pk))
        r.source_type, r.source_id = "investments.investment", str(inv.pk)
        r.property_slug = inv.property.slug if inv.property_id else ""
        r.units, r.direction = int(inv.token_amount), "in"
        r.contract_address = contract(r.property_slug, r.tx_hash)
        r.save(update_fields=["source_type", "source_id", "property_slug", "units", "direction", "contract_address"])


class Migration(migrations.Migration):
    dependencies = [
        ("wallets", "0017_balancetransaction_balance_after_and_more"),
        ("secondary_market", "0004_fee_schedule_2026_11"),
        ("lp", "0009_lptransaction_platform_account"),
        ("transfers", "0004_unittransfer_plan"),
        ("investments", "0006_investment_reinvested_amount"),
        ("properties", "0023_property_approved_value_currency_and_more"),
    ]

    operations = [
        migrations.AddField("wallettransaction", "source_type",
                            models.CharField(blank=True, db_index=True, default="", max_length=40)),
        migrations.AddField("wallettransaction", "source_id",
                            models.CharField(blank=True, db_index=True, default="", max_length=64)),
        migrations.AddField("wallettransaction", "property_slug",
                            models.CharField(blank=True, db_index=True, default="", max_length=120)),
        migrations.AddField("wallettransaction", "units", models.PositiveIntegerField(blank=True, null=True)),
        migrations.AddField("wallettransaction", "direction", models.CharField(blank=True, default="", max_length=4)),
        migrations.AddField("wallettransaction", "counterparty",
                            models.CharField(blank=True, default="", max_length=66)),
        migrations.AddField("wallettransaction", "contract_address",
                            models.CharField(blank=True, default="", max_length=42)),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
