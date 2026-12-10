"""M11 — smart contracts, digital ownership & certificates: the screen review against the proposal.

* a contract's units on the blockchain are compared with the units held in the record (not the offering),
  and a difference is raised on the contract itself;
* a chain transaction opens on its own network; the other wallet is personal data;
* every paid purchase of a property with a contract that was never issued on-chain is listed;
* the trace runs certificate → purchase / transfer → chain movements → holding now.
"""
from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import reconciliation, reports
from apps.control.datasets import base as ds_base
from apps.control.models import ReconException
from apps.control.permissions import grant_for
from apps.investments.models import Investment
from apps.properties.models import TokenMetadata
from apps.wallets.models import UserWallet, WalletTransaction

from .helpers import holder, investor, prop, staff

D = Decimal


def _q(key, params, grant):
    return ds_base.query(ds_base.get(key), params, grant)


def _contract(p, chain=97):
    t, _ = TokenMetadata.objects.update_or_create(property=p, defaults={
        "deployed_contract_address": "0x" + "c" * 40, "deployment_tx": "0x" + "d" * 64,
        "deployment_chain_id": chain, "deployment_network": "bsc-testnet" if chain == 97 else "bsc",
        "deployed_at": timezone.now() - timezone.timedelta(days=1)})
    return t


def _read(supply, balances=None):
    """The chain as a test sees it: totalSupply and per-wallet balances."""
    balances = balances or {}
    return [mock.patch("apps.chain.service.read_total_supply", return_value=supply),
            mock.patch("apps.chain.service.is_paused", return_value=False),
            mock.patch("apps.chain.service.read_max_supply", return_value=None),
            mock.patch("apps.chain.service.read_balance", side_effect=lambda c, a: balances.get(a, 0))]


def _run(patches):
    for p in patches:
        p.start()
    try:
        return reconciliation.run("onchain")
    finally:
        for p in patches:
            p.stop()


@override_settings(CONTROL_CONTRACT_RECHECK_SECONDS=0)
class ContractSupplyTests(TestCase):
    def setUp(self):
        self.gm = grant_for(staff("m11gm@ex.com", "general_manager"))
        self.p = prop("m11-c", token_supply=1000)
        self.t = _contract(self.p)
        self.u = holder("m11h@ex.com", self.p, 5)
        self.addr = UserWallet.objects.get(user=self.u).wallet_address

    def test_a_contract_not_sold_out_is_not_a_difference(self):
        _run(_read(5, {self.addr: 5}))
        row = _q("contracts", {"columns": ["supply", "held", "onchain_supply", "supply_diff"]}, self.gm)["rows"][0]
        self.assertEqual((row["held"], row["onchain_supply"], row["supply_diff"]), (5, 5, 0))
        self.assertEqual(_q("contracts", {"filters": {"supply_differs": True}}, self.gm)["total"], 0)
        self.assertFalse(ReconException.objects.filter(key=f"ownership_diff:contract:{self.t.pk}").exists())

    def test_units_minted_that_no_holding_owns_are_a_difference_on_the_contract(self):
        from apps.wallets.models import OwnershipToken

        sold = holder("m11sold@ex.com", self.p, 3)                 # sold on: no longer held, not counted
        OwnershipToken.objects.filter(wallet__user=sold).update(status="sold")
        _run(_read(7, {self.addr: 5}))
        self.assertEqual(_q("contracts", {"filters": {"supply_differs": True}}, self.gm)["total"], 1)
        exc = ReconException.objects.get(key=f"ownership_diff:contract:{self.t.pk}")
        self.assertEqual((exc.property_id, exc.still_present), (self.p.pk, True))
        self.assertIn("5 units held", exc.expected)
        # an unreadable contract keeps it open; a matching read clears it
        with mock.patch("apps.chain.service.is_paused", side_effect=ConnectionError("rpc down")), \
                mock.patch("apps.chain.service.read_balance", side_effect=ConnectionError("rpc down")):
            reconciliation.run("onchain")
        exc.refresh_from_db()
        self.assertTrue(exc.still_present)
        _run(_read(5, {self.addr: 5}))
        exc.refresh_from_db()
        self.assertFalse(exc.still_present)

    def test_the_contract_profile_lists_its_movements_holders_and_differences(self):
        _run(_read(7, {self.addr: 5}))
        WalletTransaction.objects.create(wallet=UserWallet.objects.get(user=self.u), tx_hash="0x" + "1" * 64,
                                         tx_type="mint", status="confirmed", property_slug=self.p.slug, units=5,
                                         chain_id=97)
        c = APIClient()
        c.force_authenticate(staff("m11p@ex.com", superuser=True))
        j = c.get(f"/api/control/profile/contract/{self.t.pk}/").json()
        got = {s["key"]: s["total"] for s in j["sections"]}
        self.assertEqual((got["chain_txs"], got["holdings"], got["chain_reads"], got["exceptions"]), (1, 1, 1, 1))

    def test_the_reconciliation_report_has_every_side(self):
        _run(_read(7, {self.addr: 5}))
        out = reports.run(reports.BY_CODE["R-42"], self.gm, {"preset": "since_launch"})
        titles = [s["en"] for s in out["sections"]]
        self.assertIn("Per contract: issued on-chain against held in the record", titles)
        self.assertIn("Per wallet: record against blockchain (last check)", titles)
        self.assertIn("Settlements pending or failed (open)", titles)
        self.assertIn("Paid after the contract was deployed, not issued on-chain", titles)
        own = [s for s in out["sections"] if s["en"] == "Ownership differences (open)"][0]
        self.assertEqual(own["total"], 1)


class ChainTxTests(TestCase):
    def setUp(self):
        self.p = prop("m11-t")
        self.u = holder("m11t@ex.com", self.p, 2)
        self.w = UserWallet.objects.get(user=self.u)
        WalletTransaction.objects.create(wallet=self.w, tx_hash="0x" + "2" * 64, tx_type="transfer",
                                         status="confirmed", property_slug=self.p.slug, units=2, chain_id=56,
                                         counterparty="0x" + "e" * 40, direction="in")

    def test_a_row_carries_its_network_and_its_operation_in_words(self):
        gm = grant_for(staff("m11tg@ex.com", "general_manager"))
        row = _q("chain_txs", {"columns": ["hash"]}, gm)["rows"][0]
        self.assertEqual(row["_chain"], 56)
        ch = ds_base.get("chain_txs").filters[0].choices()
        self.assertEqual(ch["transfer"][0], "Transfer")

    def test_the_other_wallet_is_masked_and_not_searchable_without_personal_access(self):
        dd = grant_for(staff("m11dd@ex.com", "external_dd"))
        row = _q("chain_txs", {"columns": ["counterparty"]}, dd)["rows"][0]
        self.assertNotEqual(row["counterparty"], "0x" + "e" * 40)
        self.assertNotIn("counterparty", ds_base.search_fields_for(ds_base.get("chain_txs"), dd))


class TraceTests(TestCase):
    def setUp(self):
        self.p = prop("m11-tr")
        _contract(self.p)
        self.u = holder("m11tr@ex.com", self.p, 3)
        self.inv = Investment.objects.create(user=self.u, property=self.p, property_name=self.p.name,
                                             amount_invested=D("300"), token_amount=3, price_per_token=D("100"), ownership_percentage=D("0.3"),
                                             payment_method="card", payment_status="completed", tokens_minted=True,
                                             minted_at=timezone.now())
        self.gm_user = staff("m11trg@ex.com", superuser=True)

    def test_a_paid_purchase_never_issued_on_chain_is_listed(self):
        gm = grant_for(self.gm_user)
        f = {"status": ["completed"], "issued_here": True, "on_chain": False, "has_contract": True}
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 1)
        WalletTransaction.objects.create(wallet=UserWallet.objects.get(user=self.u), tx_hash="0x" + "3" * 64,
                                         tx_type="mint", status="confirmed", source_type="investments.investment",
                                         source_id=str(self.inv.pk), property_slug=self.p.slug, units=3)
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 0)
        WalletTransaction.objects.all().delete()
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 1)
        # bought before the contract was deployed, or a contract on another network: ledger-only by design
        TokenMetadata.objects.filter(property=self.p).update(deployed_at=timezone.now() + timezone.timedelta(days=1))
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 0)
        TokenMetadata.objects.filter(property=self.p).update(deployed_at=None)
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 1)       # date unknown: listed, not hidden
        TokenMetadata.objects.filter(property=self.p).update(deployment_chain_id=56)
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 0)
        TokenMetadata.objects.filter(property=self.p).update(deployment_chain_id=97, deployed_contract_address="")
        self.assertEqual(_q("purchases", {"filters": f}, gm)["total"], 0)   # no contract: ledger-only by design

    def test_certificate_to_purchase_to_chain_to_holding(self):
        from apps.certificates.services import sync_certificate

        cert = sync_certificate(self.inv, notify_holder=False)
        WalletTransaction.objects.create(wallet=UserWallet.objects.get(user=self.u), tx_hash="0x" + "4" * 64,
                                         tx_type="mint", status="confirmed", source_type="investments.investment",
                                         source_id=str(self.inv.pk), property_slug=self.p.slug, units=3)
        c = APIClient()
        c.force_authenticate(self.gm_user)
        got = {s["key"]: s["total"] for s in c.get(f"/api/control/profile/certificate/{cert.pk}/").json()["sections"]}
        self.assertEqual((got["purchase"], got["issue_txs"], got["holder_chain_txs"], got["holdings"]), (1, 1, 1, 1))
        self.assertNotIn("transfer", got)
        got = {s["key"]: s["total"] for s in c.get(f"/api/control/profile/investment/{self.inv.pk}/").json()["sections"]}
        self.assertEqual((got["holdings"], got["holder_chain_txs"], got["certificates"]), (1, 1, 1))

    def test_the_certificate_check_counts_only_what_it_checks(self):
        Investment.objects.filter(pk=self.inv.pk).update(refunded_at=timezone.now())
        run = reconciliation.run("certificates")
        self.assertEqual(run.checked, 0)        # the refunded purchase is not checked, so not counted


class UnitsBackfillTests(TestCase):
    def test_a_deal_s_transfer_gets_its_units_only_when_it_is_the_deal_s(self):
        import importlib

        from django.apps import apps as A

        from apps.secondary_market.models import SecondaryMarketListing as L

        mig = importlib.import_module("apps.control.migrations.0017_chain_tx_units_backfill")
        p = prop("m11-b")
        a, b = investor("m11ba@ex.com"), holder("m11bb@ex.com", p, 1)
        w = UserWallet.objects.get(user=b)
        now = timezone.now()
        deal = L.objects.create(seller=a, buyer=b, property_id=p.slug, property_name=p.name, token_symbol="BRX9",
                                token_amount=3, unit_price=D("10"), total_value=D("30"), status="completed",
                                completed_at=now)
        mk = lambda h, when: WalletTransaction.objects.create(  # noqa: E731
            wallet=w, tx_hash="0x" + h * 64, tx_type="transfer", status="confirmed", units=None,
            source_type="secondary_market.secondarymarketlisting", source_id=str(deal.pk))
        ours, early = mk("5", now), mk("6", now)
        WalletTransaction.objects.filter(pk=ours.pk).update(created_at=now)
        WalletTransaction.objects.filter(pk=early.pk).update(created_at=now - timezone.timedelta(days=2))
        mig.fill(A, None)
        ours.refresh_from_db()
        early.refresh_from_db()
        self.assertEqual((ours.units, early.units), (3, None))


@override_settings(CONTROL_CONTRACT_RECHECK_SECONDS=0)
class ReviewRoundOneTests(TestCase):
    def setUp(self):
        self.gm_user = staff("m11r@ex.com", superuser=True)
        self.gm = grant_for(self.gm_user)
        self.p = prop("m11-r", token_supply=100)
        self.t = _contract(self.p)
        self.u = holder("m11ru@ex.com", self.p, 5)

    def test_a_purchase_minted_while_the_check_reads_is_not_a_difference(self):
        from apps.wallets.models import OwnershipToken

        def wait(_):               # the chain has the new unit; its holding is saved a moment later
            OwnershipToken.objects.filter(wallet__user=self.u).update(token_amount=6)

        with mock.patch("apps.chain.service.read_total_supply", return_value=6), \
                mock.patch("apps.chain.service.is_paused", return_value=False), \
                mock.patch("apps.chain.service.read_max_supply", return_value=None), \
                mock.patch("apps.chain.service.read_balance", return_value=6), \
                mock.patch("time.sleep", side_effect=wait):
            reconciliation.run("onchain")
        self.assertFalse(ReconException.objects.filter(key=f"ownership_diff:contract:{self.t.pk}").exists())

    def test_a_difference_gone_on_the_second_read_is_not_flagged(self):
        from apps.control.models import ContractCheck

        p = _read(0, {UserWallet.objects.get(user=self.u).wallet_address: 5})
        p[0] = mock.patch("apps.chain.service.read_total_supply", side_effect=[8, 5])   # a burn landing meanwhile
        with mock.patch("time.sleep"):
            _run(p)
        self.assertFalse(ReconException.objects.filter(key=f"ownership_diff:contract:{self.t.pk}").exists())
        self.assertEqual(ContractCheck.objects.get(token=self.t).onchain_supply, 5)   # the screen shows the last read

    def test_a_lasting_difference_is_still_flagged_with_the_second_read(self):
        with mock.patch("time.sleep"):
            _run(_read(8, {UserWallet.objects.get(user=self.u).wallet_address: 5}))
        exc = ReconException.objects.get(key=f"ownership_diff:contract:{self.t.pk}")
        self.assertEqual(exc.details["difference"], 3)

    def test_refunded_purchases_are_kept_apart_from_failed_ones(self):
        mk = lambda **kw: Investment.objects.create(  # noqa: E731
            user=self.u, property=self.p, property_name=self.p.name, amount_invested=D("100"), token_amount=1,
            price_per_token=D("100"), ownership_percentage=D("1"), payment_method="card", **kw)
        mk(payment_status="failed")
        mk(payment_status="pending")
        mk(payment_status="failed", refunded_at=timezone.now())
        f = {"status": ["pending", "processing", "failed"], "refunded": False}
        self.assertEqual(_q("purchases", {"filters": f}, self.gm)["total"], 2)
        f["refunded"] = True
        self.assertEqual(_q("purchases", {"filters": f}, self.gm)["total"], 1)

    def test_the_profile_carries_its_network_and_the_property_s_differences(self):
        with mock.patch("time.sleep"):
            _run(_read(8, {UserWallet.objects.get(user=self.u).wallet_address: 4}))
        c = APIClient()
        c.force_authenticate(self.gm_user)
        j = c.get(f"/api/control/profile/contract/{self.t.pk}/").json()
        self.assertEqual(j["chain"], 97)
        got = {s["key"]: s["total"] for s in j["sections"]}
        self.assertEqual((got["exceptions"], got["property_diffs"]), (1, 2))   # the contract, and wallet + contract

    def test_the_contracts_pdf_compares_issued_with_held(self):
        cols = reports.PDF_COLUMNS[("R-40", "contracts")]
        self.assertIn("held", cols)
        self.assertNotIn("supply", cols)
        self.assertLessEqual(len(cols), 9)


class ExcelSheetNameTests(TestCase):
    def test_every_section_title_makes_a_valid_sheet(self):
        from io import BytesIO

        from openpyxl import load_workbook

        u = staff("m11x@ex.com", superuser=True)
        for code in ("R-42", "R-44"):
            for lang in ("en", "ar"):
                data = reports.build_report_file(reports.BY_CODE[code], u, "xlsx", lang=lang,
                                                 period={"preset": "since_launch"})[0]
                names = load_workbook(BytesIO(data)).sheetnames
                self.assertTrue(all(":" not in n and len(n) <= 31 for n in names), names)
        self.assertEqual(reports._sheet_name("Per contract: issued [on]/off*"), "Per contract - issued on off")



class ReviewRoundTwoTests(TestCase):
    def setUp(self):
        self.p = prop("m11-g")
        _contract(self.p)
        self.giver = holder("m11giver@ex.com", self.p, 4)
        self.u = holder("m11gift@ex.com", self.p, 1)
        c = APIClient()
        c.force_authenticate(staff("m11g@ex.com", superuser=True))
        self.c = c

    def _cert(self, method, transfer=None):
        from apps.certificates.services import sync_certificate

        inv = Investment.objects.create(user=self.u, property=self.p, property_name=self.p.name,
                                        amount_invested=D("100"), token_amount=1, price_per_token=D("100"),
                                        ownership_percentage=D("0.1"), payment_method=method,
                                        payment_status="completed", tokens_minted=True)
        cert = sync_certificate(inv, notify_holder=False)
        if transfer is not None:
            cert.transfer = transfer
            cert.save(update_fields=["transfer"])
        return cert

    def _sections(self, cert):
        j = self.c.get(f"/api/control/profile/certificate/{cert.pk}/").json()
        return {s["key"]: s["total"] for s in j["sections"]}

    def _tx(self, user, h, direction, **src):
        return WalletTransaction.objects.create(wallet=UserWallet.objects.get(user=user), tx_hash="0x" + h * 64,
                                                tx_type="transfer", status="confirmed", property_slug=self.p.slug,
                                                units=1, direction=direction, **src)

    def test_a_gift_certificate_shows_the_transfer_that_delivered_its_units(self):
        from apps.transfers.models import UnitTransfer

        t = UnitTransfer.objects.create(kind="gift", sender=self.giver, recipient=self.u, property_slug=self.p.slug,
                                        property_name="", units=1, status="delivered",
                                        deliver_on=timezone.now().date())
        src = {"source_type": "transfers.unittransfer", "source_id": str(t.pk)}
        self._tx(self.giver, "7", "out", **src)
        self._tx(self.u, "7", "in", **src)
        got = self._sections(self._cert("gift", transfer=t))
        self.assertEqual((got["issue_txs"], got["transfer"]), (1, 1))     # the recipient's side only

    def test_units_bought_on_a_market_show_under_the_holder_s_movements(self):
        self._tx(self.u, "8", "in", source_type="secondary_market.secondarymarketlisting", source_id="x")
        got = self._sections(self._cert("secondary_market"))
        self.assertNotIn("issue_txs", got)
        self.assertEqual(got["holder_chain_txs"], 1)

    def test_contracts_are_read_again_after_one_wait_for_all(self):
        other = prop("m11-g2")
        _contract(other)
        with mock.patch("time.sleep") as slept:
            _run(_read(9))
        self.assertEqual(slept.call_count, 1)
        self.assertEqual(ReconException.objects.filter(key__startswith="ownership_diff:contract:").count(), 2)

    def test_sheet_names_stay_unique_whatever_the_case(self):
        from apps.control.reports import _sheet_name

        self.assertEqual(_sheet_name("'" + "x" * 27 + "'"), "x" * 27)
        from io import BytesIO

        from openpyxl import Workbook, load_workbook
        from apps.control import reports as R

        parts = [("Holdings", "الحيازات", [], [], {}, {}), ("HOLDINGS", "الحيازات", [], [], {}, {}),
                 ("holdings", "الحيازات", [], [], {}, {}), ("Summary", "ملخص", [], [], {}, {})]
        names = load_workbook(BytesIO(R._xlsx(parts, [("Report", "T")], "en", "qa"))).sheetnames
        self.assertEqual(names, ["Summary", "Holdings", "HOLDINGS_2", "holdings_3", "Summary_2"])
        self.assertIsNotNone(Workbook)
