# Control Center — Architecture (decisions)

## Where it lives
- **Backend:** new Django app `apps.control` (models, services, API under `/api/control/`). Existing apps get the
  data-foundation fields they need (migrations in their own app).
- **Frontend:** `src/control/` — a standalone interface inside the same SPA at `/control/*` with its own layout
  (own sidebar of the 16 modules, own header, Capimax BRX identity, AR/EN). Never shown to investors.
- **Auth:** the existing JWT login. Access requires `is_staff` AND an active `StaffRoleAssignment` (superuser =
  General manager implicitly). Every API checks the permission matrix server-side; the UI only mirrors it.

## Core engines (built once, used by every module)
1. **Dataset registry** (`apps/control/datasets/`): every list/statement in the panel is a *dataset* — base queryset,
   typed columns (label EN/AR, type, data category for masking, link target), filters, sorts, default columns.
   One generic endpoint serves list + count + aggregates + export for any dataset with any filters/columns.
   Drill-down = (dataset, filters). Reports = saved dataset configs. Report builder = UI over datasets.
2. **KPI registry** (`apps/control/kpis.py`): 36 KPIs, each with definition EN/AR, source, method, refresh mode,
   `compute(period, filters)` and a `drill()` returning the dataset+filters of the records it counted.
   Unique parties are counted with `COUNT(DISTINCT …)` inside the KPI scope (principle P-03).
3. **Permission matrix** (`apps/control/permissions.py`): 7 capabilities × access level
   (full/view/masked/none). Column data categories: `personal`, `id_documents`, `bank`. Masking is applied in the
   dataset serializer and in exports — the same code path, so screen = search = export (P-05).
4. **Audit** (`apps/control/audit.py`): request-scoped actor (middleware) + model signals on all `apps.*` models →
   `AuditLog` with field-level before/after; explicit events for document preview/download and exports.
5. **Maker–checker** (`ApprovalRequest`): manual settlement, balance adjustment, distribution approval (+ any
   kind added later). The maker's change is stored as a payload; it executes only when a *different* staff member
   with the `approve` capability approves. Before/after values recorded.
6. **Jobs** (`ControlJob`): DB queue for exports, scheduled reports, snapshots, reconciliations, Sumsub archiving.
   Executed by `manage.py run_control_jobs` (cron every minute on the VPS) and kicked immediately in a background
   thread after commit. The panel never blocks on a big file.
7. **Ledger projectors**: idempotent functions that derive the platform revenue ledger, commission states,
   reconciliation results, certificate links… from the source records. The same function runs from signals
   (live) and from the backfill command (history since launch) — one definition, no drift (P-02).

## Data foundation mapping (DF-01…20)
| DF | Implementation |
|---|---|
| 01 | `apps/control/refs.py` stable public refs (`INV-`, `PRP-`, `PAY-`, `WD-`, `CRT-`…) from the immutable PK; search resolves them |
| 02 | `Project` model; `Property.project`, `Property.developer_account`, `PropertyOwnerLink` (property ↔ owner accounts) |
| 03 | `BalanceTransaction` += `source_type/source_id` (link to creating record), `status`, `currency`, `balance_after`; `UserBalance` += `reserved`; writers pass the source object |
| 04 | `PlatformLedgerEntry` (revenue & fees, client-money, payables) — separate from client balances |
| 05 | `PlatformBankAccount`; `Deposit/Withdrawal/LPTransaction.platform_account` |
| 06 | `PaymentEvent` — every Stripe/NOW webhook stored raw + parsed, duplicates/reversals flagged |
| 07 | `FxRate`; original currency, amount, rate and rate date on money records via `MoneySnapshot` fields |
| 08 | `BrokerCommission.status` accrued/approved/paid + timestamps, approver, payout reference |
| 09 | `RentPeriod` per property per period: collected, distributed, remaining, expected vs realised |
| 10 | `PropertyPrice.effective_from` + `phase` FK |
| 11 | `Certificate.property` FK + `Certificate.transfer` FK (plus existing `investment`) |
| 12 | `SupportTicket.assignee`, `first_response_at`, `closed_at`, `linked_ref` |
| 13 | `ArchivedDocument` (party, type, issue/expiry, review status, verification ref, archive status, private file) |
| 14 | `AuditLog` (+ `DocumentAccessLog` view) |
| 15 | `StaffRole`, `StaffRoleAssignment`, `ApprovalRequest` |
| 16 | `Snapshot` + `SnapshotRow` (balances, holdings, arrears) taken daily + month-end |
| 17 | `ReconciliationRun`, `ReconException` (owner, status, action, result) |
| 18 | `is_test` on User / Property (auto-flag demo-* and demo.capimaxbrx.com); live reports exclude by default |
| 19 | `ControlJob` + runner (see Jobs) + `ReportSchedule` |
| 20 | `DataDictionaryEntry` seeded from the dataset + KPI registries (single source) |

## Files
- Excel: `openpyxl` · CSV: stdlib · PDF: ReportLab (existing brand/arabic helpers in `apps/reports`).
- Every exported file carries: platform name, report name, period, filters, currencies, extraction date, extracted by.
- Private files (exports, archived documents) under the existing private-uploads protection; served only through
  permission-checked, audit-logged views.

## Verification rule
Per item: unit/API test against real records → browser drive of the screen → independent reviewer agent.
Status kept in `CHECKLIST.md`, evidence in `VERIFICATION.md`.
