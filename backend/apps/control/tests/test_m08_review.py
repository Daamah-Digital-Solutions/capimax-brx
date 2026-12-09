"""
M08 screen review against the proposal text (liquidity providers & the liquidity market):
- every provider account entry names the record that produced it, and a statement line opens it (C4, T);
- pending requests are those listed and still valid; the dashboard's figures are the liquidity market's own (C5);
- registered, available and committed liquidity, each defined (C2); positions at today's price;
- the fee share earned on both markets; one test-data rule; the figures open their records;
- the statement reconciles while a withdrawal is held, and lists what the provider bought and sold (C3, C4, D);
- the market report (D); the provider's own files are archived (C1).
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import dashboard, kpis, reports
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.lp import accounting
from apps.lp.models import LiquidityProvider, LPHolding, LPMarketListing, LPTransaction

from .helpers import investor, prop, staff

D = Decimal


def _lp(email, **kw):
    u = investor(email)
    return LiquidityProvider.objects.create(user=u, contact_name=email, email=email, status="approved", **kw)


def _request(seller, p, units, *, lp=None, status="completed", price="100", fee="1.00", share="0.25", **kw):
    return LPMarketListing.objects.create(
        seller=seller, lp=lp, property_id=p.slug, property_name=p.name, token_symbol="BRX1", token_amount=units,
        unit_price=D(price), total_value=D(units) * D(price), platform_fee_amount=D(fee), lp_fee_share_amount=D(share),
        net_amount=D(units) * D(price) - D(fee), status=status,
        completed_at=timezone.now() if status == "completed" else None, **kw)


def _holding(lp, p, units, cost, status="held", listing=None):
    return LPHolding.objects.create(lp=lp, listing=listing, property_id=p.slug, property_name=p.name,
                                    token_symbol="BRX1", token_amount=units, purchase_price=D(cost),
                                    current_value=D(cost), status=status)


class SourceLinkTests(TestCase):
    """C4 / T: an entry names its deal, deposit or distribution."""

    def setUp(self):
        self.gm = grant_for(staff("gm08@ex.com", "general_manager"))
        self.p = prop("m08-src")
        self.lp = _lp("lp08@ex.com", current_balance=D("0"))

    def test_a_resale_and_its_profit_and_fee_share_name_the_deal(self):
        deal = _request(self.lp.user, self.p, 4, lp=None, status="listed")
        _holding(self.lp, self.p, 4, "300", status="listed_lp")
        accounting.book_sale(seller=self.lp.user, property_slug=self.p.slug, units=4, proceeds=D("400"), market="lp",
                             source=("lp.lpmarketlisting", str(deal.pk)))
        accounting.book_fee_share(user=self.lp.user, amount=D("2"), note="share",
                                  source=("secondary_market.secondarymarketlisting", "9" * 32))
        rows = {(t.tx_type, t.source_type, t.source_id) for t in LPTransaction.objects.filter(lp=self.lp)}
        self.assertEqual(rows, {("sale", "lp.lpmarketlisting", str(deal.pk)),
                                ("earning", "lp.lpmarketlisting", str(deal.pk)),
                                ("fee_share", "secondary_market.secondarymarketlisting", "9" * 32)})
        res = ds_base.query(ds_base.get("lp_transactions"), {"columns": ["ref", "type", "source"],
                                                              "pin": {"lp_id": str(self.lp.pk)}}, self.gm)
        sale = [r for r in res["rows"] if r["type"] == "sale"][0]
        self.assertEqual(sale["_links"]["source"], {"entity": "lp_deal", "id": str(deal.pk)})
        self.assertTrue(sale["source"].startswith("LPM-"))
        # the request's profile lists the entries it produced
        c = APIClient()
        c.force_authenticate(staff("gm08b@ex.com", "general_manager"))
        sec = {s["key"]: s for s in c.get(f"/api/control/profile/lp_deal/{deal.pk}/").json()["sections"]}
        self.assertEqual(sec["lp_entries"]["total"], 2)

    def test_a_top_up_names_its_deposit(self):
        from apps.payments.services import _try_credit_lp_deposit
        from apps.wallets.models import Deposit

        dep = Deposit.objects.create(user=self.lp.user, amount=D("500"), target="lp")
        self.assertTrue(_try_credit_lp_deposit(dep))
        t = LPTransaction.objects.get(lp=self.lp, tx_type="deposit")
        self.assertEqual((t.source_type, t.source_id), ("wallets.deposit", str(dep.pk)))

    def test_older_entries_are_linked_from_their_notes_and_never_guessed(self):
        import importlib

        from django.apps import apps as global_apps

        from apps.wallets.models import Deposit

        mig = importlib.import_module("apps.lp.migrations.0013_lptransaction_source_backfill")
        deal = _request(investor("s08@ex.com"), self.p, 1, lp=self.lp)
        now = timezone.now()
        buy = LPTransaction.objects.create(lp=self.lp, tx_type="purchase", amount=D("100"), status="completed",
                                           notes=f"LP-market purchase of listing {deal.pk}")
        sale = LPTransaction.objects.create(lp=self.lp, tx_type="sale", amount=D("90"), status="completed",
                                            notes=f"Sale of 1 BRX1 (secondary listing {'a' * 8}-{'b' * 4}-{'c' * 4}-"
                                                  f"{'d' * 4}-{'e' * 12})", processed_at=now)
        gain = LPTransaction.objects.create(lp=self.lp, tx_type="earning", amount=D("10"), status="completed",
                                            notes="Profit on the sale of 1 BRX1", processed_at=now)
        dep = Deposit.objects.create(user=self.lp.user, amount=D("70"), target="lp", credited=True, credited_at=now)
        top = LPTransaction.objects.create(lp=self.lp, tx_type="deposit", amount=D("70"), status="completed",
                                           notes="Wallet top-up", processed_at=now)
        # two equal top-ups in the same minute: which deposit is which cannot be told — left blank
        Deposit.objects.create(user=self.lp.user, amount=D("55"), target="lp", credited=True, credited_at=now)
        Deposit.objects.create(user=self.lp.user, amount=D("55"), target="lp", credited=True, credited_at=now)
        twin = LPTransaction.objects.create(lp=self.lp, tx_type="deposit", amount=D("55"), status="completed",
                                            notes="Wallet top-up", processed_at=now)
        mig.link(global_apps, None)
        for t in (buy, sale, gain, top, twin):
            t.refresh_from_db()
        self.assertEqual((buy.source_type, buy.source_id), ("lp.lpmarketlisting", str(deal.pk)))
        self.assertEqual(sale.source_type, "secondary_market.secondarymarketlisting")
        self.assertEqual((gain.source_type, gain.source_id), (sale.source_type, sale.source_id))
        self.assertEqual((top.source_type, top.source_id), ("wallets.deposit", str(dep.pk)))
        self.assertEqual((twin.source_type, twin.source_id), ("", ""))


class MarketFiguresTests(TestCase):
    """C2 / C5: the liquidity market's own figures, each defined and opening its records."""

    def setUp(self):
        self.gm_user = staff("gm08m@ex.com", "general_manager")
        self.gm = grant_for(self.gm_user)
        self.p = prop("m08-mkt")
        self.lp = _lp("lpm08@ex.com", current_balance=D("1000"), investment_amount=D("50000"))
        self.seller = investor("sm08@ex.com")
        self.done = _request(self.seller, self.p, 3, lp=self.lp, fee="3.00", share="0.75")
        self.open = _request(self.seller, self.p, 2, status="listed", expires_at=timezone.now() + timedelta(hours=1))
        _request(self.seller, self.p, 5, status="listed", expires_at=timezone.now() - timedelta(minutes=1))  # lapsed
        _holding(self.lp, self.p, 3, "300", listing=self.done)
        _holding(self.lp, self.p, 2, "150", status="sold")
        LPTransaction.objects.create(lp=self.lp, tx_type="fee_share", amount=D("0.75"), status="completed")
        LPTransaction.objects.create(lp=self.lp, tx_type="fee_share", amount=D("1.20"), status="completed",
                                     source_type="secondary_market.secondarymarketlisting", source_id="x")
        # a test property's request and position: left out everywhere
        tp = prop("m08-test", is_test=True)
        _request(self.seller, tp, 9, lp=self.lp, fee="9.00", share="1.00")
        _holding(self.lp, tp, 9, "900")

    def test_pending_requests_are_listed_and_still_valid(self):
        rows = ds_base.query(ds_base.get("lp_deals"), {"columns": ["ref"], "filters": {"open": True}}, self.gm)["rows"]
        self.assertEqual([r["_id"] for r in rows], [str(self.open.pk)])
        k = kpis.compute(kpis.BY_CODE["K-39"], self.gm, {"preset": "this_month"})
        self.assertEqual((str(k["value"]), D(str(k["extra"]["value"]))), ("1", D("200")))

    def test_dashboard_figures_are_the_liquidity_markets_own(self):
        codes = dashboard.SCREENS["lp_market"][3]
        self.assertNotIn("K-19", codes)        # secondary trading value
        self.assertNotIn("K-24", codes)        # primary purchases' settlement time
        fees = kpis.compute(kpis.BY_CODE["K-40"], self.gm, {"preset": "this_month"})
        self.assertEqual((D(str(fees["value"])), D(str(fees["extra"]["value"]))), (D("3.00"), D("0.75")))
        counts = {c["key"]: c["value"] for c in dashboard.lp_counts(self.gm)}
        self.assertEqual(D(str(counts["lp_committed"])), D("300"))

    def test_registered_available_committed_and_positions_at_todays_price(self):
        self.p.token_price = D("120")
        self.p.save(update_fields=["token_price"])
        cols = ["registered", "balance", "committed", "used", "deals", "units", "positions_value", "fee_share"]
        r = [x for x in ds_base.query(ds_base.get("lps"), {"columns": cols}, self.gm)["rows"]
             if x["_id"] == str(self.lp.pk)][0]
        self.assertEqual({k: str(r[k]) for k in cols},
                         {"registered": "50000.00", "balance": "1000.00", "committed": "300.00", "used": "300.00",
                          "deals": "1", "units": "3", "positions_value": "360.00", "fee_share": "1.95"})
        pos = ds_base.query(ds_base.get("lp_positions"), {"columns": ["status", "value", "gain"],
                                                           "pin": {"lp_id": str(self.lp.pk)}}, self.gm)["rows"]
        self.assertEqual(sorted((p["status"], str(p["value"]), str(p["gain"])) for p in pos),
                         [("held", "360.00", "60.00"), ("sold", "150.00", "0.00")])   # sold: what it sold for
        # every figure opens its records
        drills = r["_drills"]
        for key in ("committed", "used", "deals", "units", "positions_value", "fee_share", "balance"):
            self.assertIn(key, drills)
        got = ds_base.query(ds_base.get(drills["deals"]["dataset"]), dict(drills["deals"]["params"]), self.gm)
        self.assertEqual(got["total"], 1)
        got = ds_base.query(ds_base.get(drills["fee_share"]["dataset"]),
                            dict(drills["fee_share"]["params"], columns=["amount"]), self.gm)
        self.assertEqual(got["total"], 2)

    def test_a_part_of_a_plan_reads_its_full_value_with_the_cash_beside(self):
        d = _request(self.seller, self.p, 4, lp=self.lp, assumed_principal=D("250"))
        LPMarketListing.objects.filter(pk=d.pk).update(total_value=D("150"))
        r = [x for x in ds_base.query(ds_base.get("lp_deals"), {"columns": ["value", "cash", "assumed"]}, self.gm)["rows"]
             if x["_id"] == str(d.pk)][0]
        self.assertEqual((str(r["value"]), str(r["cash"]), str(r["assumed"])), ("400.00", "150.00", "250.00"))

    def test_market_report_by_status_and_by_provider(self):
        out = reports.run(reports.BY_CODE["R-53"], self.gm, {"preset": "this_month"})
        by_status = {g["status"]: g for g in out["sections"][0]["groups"]}
        self.assertEqual((by_status["completed"]["n"], by_status["completed"]["u"]), (1, 3))
        self.assertEqual(D(str(by_status["completed"]["s"])), D("0.75"))
        self.assertEqual(out["sections"][2]["total"], 1)       # pending, waiting for a provider
        self.assertEqual(out["sections"][1]["totals"]["h"], "0.0")   # hours to one decimal, as on screen


class StatementTests(TestCase):
    """C3 / C4 / D: the provider's statement."""

    def setUp(self):
        self.gm = grant_for(staff("gm08s@ex.com", "general_manager"))
        self.p = prop("m08-st")
        self.lp = _lp("lps08@ex.com", current_balance=D("0"))

    def test_balances_reconcile_while_a_withdrawal_holds_the_money(self):
        from apps.lp import payouts

        LPTransaction.objects.create(lp=self.lp, tx_type="deposit", amount=D("1000"), status="completed")
        LiquidityProvider.objects.filter(pk=self.lp.pk).update(current_balance=D("1000"))
        payouts.request_lp_withdrawal(self.lp.pk, D("400"), method="bank")
        failed = payouts.request_lp_withdrawal(self.lp.pk, D("100"), method="bank")
        payouts.fail_lp_withdrawal(failed.pk, reason="bounced")
        self.lp.refresh_from_db()
        self.assertEqual(self.lp.current_balance, D("600"))
        out = reports.run(reports.BY_CODE["R-25"], self.gm, {"preset": "this_month"}, str(self.lp.pk))
        b = out["balances"]
        self.assertEqual((b["money_in"], b["money_out"], b["closing"], b["balance_now"]),
                         ("1000.00", "400.00", "600.00", "600.00"))
        self.assertTrue(b["ledger_matches_balance"])
        movements = out["sections"][0]
        self.assertEqual(movements["total"], 2)                  # the deposit and the held withdrawal, not the failed

    def test_what_it_bought_and_sold_on_both_markets(self):
        from apps.secondary_market.models import SecondaryMarketListing

        other = investor("o08@ex.com")
        _request(other, self.p, 2, lp=self.lp)                          # it bought (twice)
        _request(other, self.p, 3, lp=self.lp)
        _request(self.lp.user, self.p, 1, lp=_lp("lp2-08@ex.com"))       # it resold to another provider
        SecondaryMarketListing.objects.create(
            seller=self.lp.user, buyer=other, property_id=self.p.slug, property_name=self.p.name, token_symbol="BRX1",
            token_amount=1, unit_price=D("100"), total_value=D("100"), status="completed", completed_at=timezone.now())
        _holding(self.lp, self.p, 1, "100")
        out = reports.run(reports.BY_CODE["R-25"], self.gm, {"preset": "this_month"}, str(self.lp.pk))
        totals = {s["en"]: s["total"] for s in out["sections"]}
        self.assertEqual(totals["Exit requests it bought"], 2)
        self.assertEqual(totals["Sold on the liquidity market"], 1)
        self.assertEqual(totals["Sold on the secondary market"], 1)
        self.assertEqual(totals["Bought on the secondary market"], 0)
        self.assertEqual(totals["Open positions"], 1)
        # … and the profile shows the same
        c = APIClient()
        c.force_authenticate(staff("gm08p@ex.com", "general_manager"))
        sec = {s["key"]: s for s in c.get(f"/api/control/profile/lp/{self.lp.pk}/").json()["sections"]}
        self.assertEqual((sec["lp_sold"]["total"], sec["sales"]["total"]), (1, 1))
        self.assertIn("chain_wallets", sec)


class ArchiveTests(TestCase):
    def test_a_providers_own_files_are_archived_not_the_shared_templates(self):
        from django.core.files.base import ContentFile

        from apps.control import archive
        from apps.control.models import ArchivedDocument
        from apps.lp.models import LPDocument

        lp = _lp("lpa08@ex.com")
        own = LPDocument(lp=lp, user=lp.user, document_name="Signed agreement", document_type="agreement")
        own.file.save("signed.pdf", ContentFile(b"%PDF-1.4 signed"), save=True)
        # a shared template (here with the staff member who uploaded it): not the provider's document
        tpl = LPDocument(user=staff("up08@ex.com"), document_name="Template", document_type="agreement",
                         is_template=True, uploaded_by="admin")
        tpl.file.save("template.pdf", ContentFile(b"%PDF-1.4 template"), save=True)
        archive.run_archive(sumsub=False)
        got = set(ArchivedDocument.objects.filter(origin="lp.lpdocument.file").values_list("origin_id", flat=True))
        self.assertEqual(got, {str(own.pk)})


class ReviewFollowupTests(TestCase):
    """The independent review of M08."""

    def setUp(self):
        self.gm = grant_for(staff("gm08r@ex.com", "general_manager"))
        self.p = prop("m08-rv")
        self.lp = _lp("lpr08@ex.com")
        self.seller = investor("sr08@ex.com")

    def test_an_older_part_of_a_plan_is_linked_to_the_part_not_its_offer(self):
        import importlib

        from django.apps import apps as global_apps

        from apps.secondary_market.models import SecondaryMarketListing

        mig = importlib.import_module("apps.lp.migrations.0013_lptransaction_source_backfill")
        now = timezone.now()
        common = dict(seller=self.lp.user, property_id=self.p.slug, property_name=self.p.name, token_symbol="BRX1",
                      unit_price=D("100"))
        offer = SecondaryMarketListing.objects.create(token_amount=10, total_value=D("1000"), status="listed",
                                                      plan_part=True, **common)
        part = SecondaryMarketListing.objects.create(token_amount=3, total_value=D("300"), status="completed",
                                                     plan_part=True, completed_at=now,
                                                     notes=f"Part of listing {offer.pk}", **common)
        SecondaryMarketListing.objects.create(token_amount=2, total_value=D("200"), status="completed", plan_part=True,
                                              completed_at=now - timedelta(days=2),
                                              notes=f"Part of listing {offer.pk}", **common)
        hit = LPTransaction.objects.create(lp=self.lp, tx_type="sale", amount=D("300"), status="completed",
                                           processed_at=now, notes=f"Sale of 3 BRX1 (secondary listing {offer.pk})")
        # a moment no part of that offer completed at: cannot be told — left blank
        miss = LPTransaction.objects.create(lp=self.lp, tx_type="sale", amount=D("50"), status="completed",
                                            processed_at=now - timedelta(days=1),
                                            notes=f"Sale of 1 BRX1 (secondary listing {offer.pk})")
        # the entry is written before its fill completes; the next part (or the rest sold whole) is a later fill
        t0 = now + timedelta(minutes=5)
        part_a = SecondaryMarketListing.objects.create(token_amount=1, total_value=D("100"), status="completed",
                                                       plan_part=True, completed_at=t0 + timedelta(seconds=40),
                                                       notes=f"Part of listing {offer.pk}", **common)
        SecondaryMarketListing.objects.filter(pk=offer.pk).update(status="completed",
                                                                 completed_at=t0 + timedelta(seconds=55))
        entry_a = LPTransaction.objects.create(lp=self.lp, tx_type="sale", amount=D("100"), status="completed",
                                               processed_at=t0, notes=f"Sale of 1 BRX1 (secondary listing {offer.pk})")
        entry_rest = LPTransaction.objects.create(lp=self.lp, tx_type="sale", amount=D("400"), status="completed",
                                                  processed_at=t0 + timedelta(seconds=45),
                                                  notes=f"Sale of 4 BRX1 (secondary listing {offer.pk})")
        mig.link(global_apps, None)
        for t in (hit, miss, entry_a, entry_rest):
            t.refresh_from_db()
        self.assertEqual((hit.source_type, hit.source_id), ("secondary_market.secondarymarketlisting", str(part.pk)))
        self.assertEqual((miss.source_type, miss.source_id), ("", ""))
        self.assertEqual(entry_a.source_id, str(part_a.pk))
        self.assertEqual(entry_rest.source_id, str(offer.pk))         # the rest of the offer, sold whole

    def test_part_of_a_plan_costs_its_cash_and_the_installments_taken_over(self):
        req = _request(self.seller, self.p, 10, lp=self.lp, assumed_principal=D("700"))
        LPMarketListing.objects.filter(pk=req.pk).update(total_value=D("300"))
        _holding(self.lp, self.p, 10, "300", listing=req)
        row = ds_base.query(ds_base.get("lp_positions"), {"columns": ["cost", "taken_over", "value", "gain"],
                                                           "pin": {"lp_id": str(self.lp.pk)}}, self.gm)["rows"][0]
        self.assertEqual({k: str(row[k]) for k in ("cost", "taken_over", "value", "gain")},
                         {"cost": "300.00", "taken_over": "700.00", "value": "1000.00", "gain": "0.00"})
        # sold on: the sale value is cash only (the next buyer took over the rest) — no gain is stated
        LPHolding.objects.filter(lp=self.lp).update(status="sold", current_value=D("350"))
        row = ds_base.query(ds_base.get("lp_positions"), {"columns": ["gain"], "pin": {"lp_id": str(self.lp.pk)}},
                            self.gm)["rows"][0]
        self.assertIsNone(row["gain"])

    def test_fee_share_from_a_test_deal_is_test_data(self):
        tp = prop("m08-rv-test", is_test=True)
        live = _request(self.seller, self.p, 1, lp=self.lp)
        test = _request(self.seller, tp, 1, lp=self.lp)
        for deal, amount in ((live, "0.25"), (test, "5.00")):
            LPTransaction.objects.create(lp=self.lp, tx_type="fee_share", amount=D(amount), status="completed",
                                         source_type="lp.lpmarketlisting", source_id=str(deal.pk))
        r = [x for x in ds_base.query(ds_base.get("lps"), {"columns": ["fee_share"]}, self.gm)["rows"]
             if x["_id"] == str(self.lp.pk)][0]
        self.assertEqual(str(r["fee_share"]), "0.25")
        d = r["_drills"]["fee_share"]
        got = ds_base.query(ds_base.get(d["dataset"]), dict(d["params"], columns=["amount"]), self.gm)
        self.assertEqual(got["total"], 1)                         # the figure and its records agree

    def test_a_rental_return_of_a_test_property_is_test_data(self):
        from apps.distributions.models import Distribution

        tp = prop("m08-rv-dist", is_test=True)
        dist = Distribution.objects.create(property_id=tp.slug, property_name=tp.name, pool_amount_usd=D("10"),
                                           pay_date=timezone.localdate())
        LPTransaction.objects.create(lp=self.lp, tx_type="earning", amount=D("10"), status="completed",
                                     source_type="distributions.distribution", source_id=str(dist.pk))
        rows = ds_base.query(ds_base.get("lp_transactions"), {"columns": ["ref"], "pin": {"lp_id": str(self.lp.pk)}},
                             self.gm)["rows"]
        self.assertEqual(rows, [])

    def test_a_lapsed_request_is_closed_not_pending(self):
        lapsed = _request(self.seller, self.p, 2, status="listed", expires_at=timezone.now() - timedelta(minutes=5))
        q = lambda f: [r["_id"] for r in ds_base.query(ds_base.get("lp_deals"), {"columns": ["ref"], "filters": f},
                                                        self.gm)["rows"]]
        self.assertIn(str(lapsed.pk), q({"closed": True}))
        self.assertNotIn(str(lapsed.pk), q({"open": True}))

    def test_the_profile_lists_its_bank_accounts(self):
        c = APIClient()
        c.force_authenticate(staff("gm08rb@ex.com", "general_manager"))
        sec = {s["key"] for s in c.get(f"/api/control/profile/lp/{self.lp.pk}/").json()["sections"]}
        self.assertIn("bank_accounts", sec)
