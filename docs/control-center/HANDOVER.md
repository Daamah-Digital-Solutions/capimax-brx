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
   broker 0007 · certificates 0006 · control 0001–0022 · core 0006 · investments 0007–0008 ·
   lp 0009–0013 · payments 0010–0011 · properties 0023 · registers 0001–0002 · secondary_market 0005 ·
   support 0003 · wallets 0017–0018. `registers 0002` seeds the
   departments and categories, and the five providers the client named (Sumsub, Stripe, PayPal,
   NOWPayments, bank transfers) with no prices — prices, legal entities and records are entered by the
   team.
4. **Link the existing records** (data migration since launch, phase 1):
   ```sh
   RUN="systemd-run --pipe --quiet --collect --wait -p EnvironmentFile=/opt/capimax-brx/backend/.env -p WorkingDirectory=/opt/capimax-brx/backend -p User=capimax -p Environment=HOME=/opt/capimax-brx/backend /opt/capimax-brx/backend/.venv/bin/python manage.py"
   $RUN control_backfill --dry-run   # counts only, writes nothing
   $RUN control_backfill             # apply (idempotent)
   $RUN control_backfill --archive   # also copy KYC/KYB documents into the archive (calls Sumsub)
   ```
   (Always with the server's environment, as the API and the crons run: a plain `su capimax` starts
   Django with the development settings.)
   It fills the test flags, platform accounts, ledger links and balances, reserved amounts, FX stamps,
   certificates, tickets, prices, property parties, commissions, the platform ledger and the month ends
   since launch (rebuilt from the dated records, and labelled so).
5. **Install the Control Center worker** (cron, every minute): runs the queued exports, reports and
   packs, re-queues a job whose worker stopped, and fires what is due (scheduled reports, the daily
   snapshot, the nightly reconciliation and its repair of FX stamps / platform ledger):
   ```sh
   cp deploy/backend/capimax-control-jobs /etc/cron.d/ && chmod 644 /etc/cron.d/capimax-control-jobs
   ```
   Its log: `/var/log/capimax-control-jobs.log` (one line a minute: `requeued=… scheduled=… ran=…
   registers=…`). The same worker runs the registers' daily pass once a day (renewal, expiry and
   due-date alerts e-mailed once to their follow-up person, recurring expenses created as drafts);
   without the cron no alert is raised.
5b. **Virus scanning of register uploads (recommended)**: install ClamAV (`apt install clamav-daemon`)
   and set `CLAMAV_SOCKET=/var/run/clamav/clamd.ctl` (or `CLAMAV_HOST` / `CLAMAV_PORT`) in the server
   environment, then reload the API. With it every uploaded document is scanned and a threat is
   refused; without it the file type and content are still verified, and each document says
   "no antivirus on this server". Register documents are stored under the private media (never served
   directly); every preview and download goes through the API and is logged.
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
| Provider fees, technical assets, expenses, ownership & rights | `/control/registers/…` (menu "Costs, assets & rights") | as they occur; renewals and due dates come as alerts at `/control/registers/alerts` |
| Operating result | `/control/dashboard/costs` | monthly; its definition is approved once by the general manager at `/control/registers/settings` (until then it shows as proposed) |
| Who may view / preview / download / edit / approve each register | `/control/registers/settings` → Permissions | when a role changes (general manager only) |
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
- For the registers: the legal entities (none are seeded), the agreed prices of each provider, the
  expense approval limits by amount and role, the approval of the operating-result definition, and
  whether to install ClamAV (§1.5b).
