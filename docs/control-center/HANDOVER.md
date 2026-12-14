# Control Center — technical handover (proposal §09, phase 5)

What the team that runs the platform needs to put the Control Center live and keep it running. The
modules, screens, reports and indicators themselves are described in the panel (every list and report
says what it holds; the data dictionary at `/control/dictionary` gives every field's meaning, source and
formula) and checked item by item in `CHECKLIST.md` / `VERIFICATION.md`.

## 1. Going live (once, in this order)

Everything below runs on the API server (`/opt/capimax-brx`). Nothing here reads or prints `backend/.env`.

1. **Back up the database** (`pg_dump`) before anything else.
2. **Install the graceful-reload drop-in** (once), so an update never refuses a connection (G-06):
   ```sh
   install -D -m 644 deploy/backend/capimax-api-reload.conf /etc/systemd/system/capimax-api.service.d/reload.conf
   systemctl daemon-reload
   ```
3. **Update the API**: `sh deploy/backend/capimax-deploy-backend.sh` — pulls, installs the requirements,
   checks the project, applies the migrations, collects the static files, reloads gunicorn gracefully and
   checks the API's health. The migrations this release brings (all additive):
   broker 0007 · certificates 0006 · control 0001–0021 · core 0006 · investments 0007–0008 ·
   lp 0009–0013 · payments 0010–0011 · properties 0023 · secondary_market 0005 · support 0003 ·
   wallets 0017–0018.
4. **Link the existing records** (data migration since launch, phase 1):
   ```sh
   cd /opt/capimax-brx/backend
   su -s /bin/sh capimax -c ".venv/bin/python manage.py control_backfill --dry-run"   # counts only, writes nothing
   su -s /bin/sh capimax -c ".venv/bin/python manage.py control_backfill"             # apply (idempotent)
   su -s /bin/sh capimax -c ".venv/bin/python manage.py control_backfill --archive"   # also copy KYC/KYB documents into the archive (calls Sumsub)
   ```
   It fills the test flags, platform accounts, ledger links and balances, reserved amounts, FX stamps,
   certificates, tickets, prices, property parties, commissions, the platform ledger and the month ends
   since launch (rebuilt from the dated records, and labelled so).
5. **Install the Control Center worker** (cron, every minute): runs the queued exports, reports and
   packs, re-queues a job whose worker stopped, and fires what is due (scheduled reports, the daily
   snapshot, the nightly reconciliation and its repair of FX stamps / platform ledger):
   ```sh
   cp deploy/backend/capimax-control-jobs /etc/cron.d/ && chmod 644 /etc/cron.d/capimax-control-jobs
   ```
   Its log: `/var/log/capimax-control-jobs.log` (one line a minute: `requeued=… scheduled=… ran=…`).
6. **Deploy the frontend** as usual (`capimax-deploy-frontend.sh`); the panel is at `/control`.
7. **Smoke check** (as the general manager): the summary opens and its numbers open their lists; one
   export (CSV) completes in the downloads centre; `/control/history/as-of` lists the month ends; the
   reconciliation page shows last night's run the next morning.

## 2. Giving staff access

- A superuser is the general manager. Every other staff member is an ordinary account with
  **staff status**, set by a superuser in the Django admin (Users → "Staff status"); without it the
  account has no access at all.
- The general manager then gives each one a role at `/control/staff`; the roles themselves (the 8 ready
  ones, or a copy edited per capability and data category: none / masked / view / full) are at
  `/control/roles`. Removing the role removes
  the access at once; every change is in the audit log.
- Money actions (manual settlement, balance adjustment, distribution) need a second person: the maker
  cannot approve their own request, nor one that pays them (`/control/approvals`).

## 3. Running it day to day

| What | Where | When |
| --- | --- | --- |
| Exceptions to work (reconciliation, data quality) | `/control/exceptions`, `/control/quality` | daily; each has an owner, an action and a resolution |
| Approvals waiting | `/control/approvals` | as they come |
| Scheduled reports | `/control/reports/schedules` | sent by the worker; failures show in the downloads centre |
| Month-end figures | `/control/history/as-of`, approved reports at `/control/history/approved` | after each month end; approve the reported figures so they can be re-issued exactly |
| Funding / acquisition pack | `/control/packs` | on request; built from the approved figures |
| Access and audit trail | `/control/s/M15-S3` (audit log), `/control/s/M15-S4` (access log) | every view of personal data, document and export is logged |

## 4. When something goes wrong

- **A job stays "running"**: the worker re-queues a job whose worker stopped; if the cron is not installed
  nothing runs (check the log in §1.5).
- **An update broke the API**: `git -C /opt/capimax-brx checkout <previous commit>` then
  `sh deploy/backend/capimax-deploy-backend.sh --no-pull`.
- **A figure looks wrong**: open it — every number opens the records it counts; the dictionary gives the
  formula. A stored balance its ledger does not explain is raised by the nightly reconciliation
  (ledger difference), never silently corrected.
- **Re-run the linking** after restoring data: `control_backfill` is safe to run again.

## 5. Still with the client / at deploy time

- Training session for the staff who will use the panel (a walk-through of the modules above).
- The production deploy itself (steps 1–7) — done only on the go-ahead.
