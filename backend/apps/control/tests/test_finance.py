"""M09 — bank statement import & matching, the bank reconciliation check (unmatched lines and
transfers missing from the statement), platform bank accounts (encrypted, masked by role),
exchange rates, on-demand reconciliation runs."""
import datetime as dt
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import bank, jobs, reconciliation
from apps.control.models import BankStatementLine, FxRate, PlatformBankAccount, ReconException
from apps.wallets.models import Deposit, Withdrawal

from .helpers import investor, staff


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _csv(text):
    return SimpleUploadedFile("statement.csv", text.encode("utf-8"), content_type="text/csv")


@override_settings(CONTROL_JOBS_THREAD=False)
class FinanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.fin = staff("fin@ex.com", "finance")
        cls.ops = staff("ops@ex.com", "operations")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.inv = investor("inv@ex.com")
        cls.acc = PlatformBankAccount.objects.create(code="cm", label="Client money", currency="USD",
                                                     account_number_masked="•••• 1234")
        cls.today = timezone.localdate()

    def _deposit(self, amount, ref, credited=True):
        d = Deposit.objects.create(user=self.inv, amount=Decimal(amount), payment_method="bank", reference=ref,
                                   status="credited" if credited else "pending", credited=credited,
                                   credited_at=timezone.now() if credited else None, platform_account=self.acc)
        return d

    def _withdrawal(self, amount, ref, fee="0"):
        w = Withdrawal.objects.create(user=self.inv, amount=Decimal(amount), currency="USD", method="bank",
                                      status="completed", payout_reference=ref, fee_amount=Decimal(fee),
                                      processed_at=timezone.now(), platform_account=self.acc)
        return w

    # ------------------------------------------------------------------ parsing
    def test_parse_handles_bank_formats(self):
        rows, errors = bank.parse(
            "Value Date;Credit;Debit;Narrative;Ref\n"
            "05/11/2026;1,200.50;;Top-up DEP-ABC123;BK1\n"
            "06/11/2026;;300.00;Payout;WD-9\n"
            "bad-date;5;;x;y\n".encode())
        self.assertEqual([(r["booked_on"], r["amount"]) for r in rows],
                         [(dt.date(2026, 11, 5), Decimal("1200.50")), (dt.date(2026, 11, 6), Decimal("-300.00"))])
        self.assertEqual(len(errors), 1)
        rows, _ = bank.parse("التاريخ,المبلغ,المرجع\n2026-11-07,(45.00),R1\n".encode("utf-8-sig"))
        self.assertEqual(rows[0]["amount"], Decimal("-45.00"))
        with self.assertRaises(bank.StatementError):
            bank.parse(b"foo,bar\n1,2\n")

    # ------------------------------------------------------------------ import → match → reconcile
    def test_import_matches_and_reconciliation_lists_what_is_missing(self):
        dep = self._deposit("500", "DEP-7788")
        lone_dep = self._deposit("75", "DEP-0001")             # credited but not on the statement
        wd = self._withdrawal("200", "TRF-555", fee="5")        # bank debits the net 195
        d = self.today.isoformat()
        text = (f"date,amount,reference,description\n"
                f"{d},500.00,,Transfer ref DEP-7788 from investor\n"
                f"{d},-195.00,TRF-555,Payout\n"
                f"{d},999.00,UNKNOWN,Mystery credit\n")
        r = client(self.fin).post("/api/control/finance/statements/import/",
                                  {"account": str(self.acc.pk), "file": _csv(text)}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["imported"], r.json()["matched"]), (3, 2))
        self.assertEqual(BankStatementLine.objects.get(amount=Decimal("500")).matched_id, str(dep.pk))
        self.assertEqual(BankStatementLine.objects.get(amount=Decimal("-195")).matched_id, str(wd.pk))
        # importing the same file again adds nothing
        again = client(self.fin).post("/api/control/finance/statements/import/",
                                      {"account": str(self.acc.pk), "file": _csv(text)}, format="multipart").json()
        self.assertEqual((again["imported"], again["duplicates"]), (0, 3))
        run = reconciliation.run("bank")
        self.assertEqual(run.exceptions_found, 2)
        kinds = {(e.kind, e.subject_id) for e in ReconException.objects.filter(kind__in=("bank_unmatched", "bank_missing"))}
        mystery = BankStatementLine.objects.get(amount=Decimal("999"))
        self.assertEqual(kinds, {("bank_unmatched", str(mystery.pk)), ("bank_missing", str(lone_dep.pk))})
        # staff match the mystery line by hand → it disappears from the next run
        extra = self._deposit("999", "LATE")
        m = client(self.fin).post(f"/api/control/finance/statements/{mystery.pk}/match/",
                                  {"kind": "deposit", "id": str(extra.pk)}, format="json")
        self.assertEqual(m.status_code, 200, m.content)
        self.assertEqual(client(self.fin).post(f"/api/control/finance/statements/{mystery.pk}/match/",
                                               {"kind": "withdrawal", "id": str(wd.pk)}, format="json").status_code, 400)
        reconciliation.run("bank")
        still = ReconException.objects.get(kind="bank_unmatched", subject_id=str(mystery.pk))
        self.assertFalse(still.still_present)
        # permissions
        self.assertEqual(client(self.dd).post("/api/control/finance/statements/import/",
                                              {"account": str(self.acc.pk), "file": _csv(text)},
                                              format="multipart").status_code, 403)

    def test_amount_only_match_needs_a_single_candidate(self):
        self._deposit("100", "A1")
        self._deposit("100", "A2")
        d = self.today.isoformat()
        rows, _ = bank.parse(f"date,amount,description\n{d},100.00,no ref\n".encode())
        res = bank.import_lines(self.acc, rows)
        self.assertEqual(res["matched"], 0)                      # two possible deposits → never guess

    # ------------------------------------------------------------------ accounts
    def test_accounts_encrypted_and_masked_by_role(self):
        self.assertEqual(client(self.ops).post("/api/control/finance/accounts/", {"label": "X"},
                                               format="json").status_code, 403)       # bank data masked for ops
        r = client(self.fin).post("/api/control/finance/accounts/", {
            "label": "Payouts AED", "currency": "aed", "purpose": "payouts", "iban": "AE07 0331 2345 6789 0123 456",
            "account_holder": "Capimax LLC", "is_default_payout": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        a = PlatformBankAccount.objects.get(pk=r.json()["id"])
        self.assertEqual((a.currency, a.iban_masked), ("AED", "•••• 3456"))
        self.assertNotIn("0331", a.iban_encrypted)                # stored encrypted
        self.assertTrue(PlatformBankAccount.objects.filter(is_default_payout=True).count() == 1)
        self.assertEqual(r.json()["iban"], "•••• 3456")
        ops = client(self.ops).get(f"/api/control/finance/accounts/{a.pk}/").json()
        self.assertEqual((ops["iban"], ops["account_holder"]), ("••••", "••••"))
        self.assertEqual(client(self.fin).post("/api/control/finance/accounts/", {"label": "Y", "currency": "dollars"},
                                               format="json").status_code, 400)

    # ------------------------------------------------------------------ fx + recon runs
    def test_fx_rate_and_on_demand_reconciliation(self):
        r = client(self.fin).post("/api/control/finance/fx/", {"currency": "aed", "rate_date": "2026-11-01",
                                                                "rate_to_usd": "0.2723"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(FxRate.objects.get(currency="AED").rate_to_usd, Decimal("0.2723"))
        self.assertEqual(client(self.fin).post("/api/control/finance/fx/", {"currency": "USD", "rate_date": "2026-11-01",
                                                                            "rate_to_usd": "1"}, format="json").status_code, 400)
        self.assertEqual(client(self.dd).post("/api/control/finance/reconciliation/run/").status_code, 403)
        j = client(self.fin).post("/api/control/finance/reconciliation/run/", {"kinds": ["bank", "ledger"]}, format="json")
        self.assertEqual(j.status_code, 201, j.content)
        self.assertEqual(client(self.fin).post("/api/control/finance/reconciliation/run/").status_code, 400)  # already queued
        done = jobs.run_job(j.json()["id"])
        self.assertEqual(done.status, "done", done.error)
        st = client(self.fin).get("/api/control/finance/reconciliation/").json()
        self.assertIsNotNone(next(r for r in st["runs"] if r["kind"] == "bank")["last"])
        self.assertIsNone(next(r for r in st["runs"] if r["kind"] == "onchain")["last"])
