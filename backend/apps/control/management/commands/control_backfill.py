"""
Data migration & linking since launch (Phase 1): fills every Control Center foundation field
from the existing records. Idempotent — safe to run again; each step only fills what is
missing or re-derives projections.

    python manage.py control_backfill --dry-run   # everything inside a rolled-back transaction
    python manage.py control_backfill             # apply
    python manage.py control_backfill --archive   # also copy documents into the archive
"""
import json

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.control import audit, fx, ledger, linking, platform_ledger, snapshots


class _DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Backfill / link Control Center foundation data from existing records."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--archive", action="store_true", help="Also run document archiving.")

    def handle(self, *args, **opts):
        report = {}
        steps = [
            ("test_flags", linking.backfill_test_flags),
            ("platform_accounts_seeded", linking.seed_platform_accounts),
            ("platform_accounts_linked", linking.backfill_platform_accounts),
            ("ledger_links", ledger.backfill_links),
            ("balance_after", lambda: {k: v for k, v in ledger.backfill_balance_after().items()}),
            ("reserved", linking.backfill_reserved),
            ("payment_fx", fx.backfill),
            ("certificates", linking.backfill_certificates),
            ("tickets", linking.backfill_tickets),
            ("prices", linking.backfill_prices),
            ("property_parties", linking.backfill_property_parties),
            ("commissions_fifo", linking.backfill_commissions),
            ("platform_ledger", platform_ledger.backfill),
            # B5: month ends before the first snapshot, rebuilt from the dated records (last, so
            # the ledger links and balances above are in place)
            ("month_end_snapshots", snapshots.backfill_month_ends),
        ]
        if opts["dry_run"]:
            # One transaction, rolled back at the end: shows every count, writes nothing.
            try:
                with transaction.atomic(), audit.suspended():
                    for name, fn in steps:
                        report[name] = fn()
                        self.stdout.write(f"{name}: {json.dumps(report[name], default=str)}")
                    raise _DryRun()
            except _DryRun:
                pass
            if opts["archive"]:
                self.stdout.write("archive: skipped in a dry run (it stores files and calls Sumsub)")
            self.stdout.write(self.style.WARNING("DRY RUN — nothing was written."))
            return
        # Apply: each step commits on its own, so live balance updates are never blocked for
        # the whole run (row locks are held only for the step that needs them).
        for name, fn in steps:
            with transaction.atomic(), audit.suspended():
                report[name] = fn()
            self.stdout.write(f"{name}: {json.dumps(report[name], default=str)}")
        if opts["archive"]:
            from apps.control import archive

            report["archive"] = archive.run_archive()  # network-bound: outside any transaction
            self.stdout.write(f"archive: {json.dumps(report['archive'], default=str)}")
        self.stdout.write(self.style.SUCCESS("Backfill complete."))
