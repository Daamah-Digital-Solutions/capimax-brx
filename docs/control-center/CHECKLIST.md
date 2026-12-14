# Capimax BRX Control Center — Master Checklist

Source of truth: `client-docs/Capimax_BRX_Control_Center_Proposal_AR.pdf` (approved by the client 2026-12-06).
Every line in the proposal is an item here. **An item is ticked only when ALL three are true:**
1. **Built** — code merged on `main`.
2. **Proven** — an automated test exercises it against real records, and it was driven in the browser (screens).
3. **Reviewed** — an independent reviewer agent re-checked it against the proposal text and found no gap.

Status legend: `[ ]` not started · `[~]` built, verification pending · `[x]` built + proven + reviewed.
Evidence for each ticked item goes in `VERIFICATION.md` (test name / screenshot / reviewer verdict).

---

## G — General commitments (proposal §01–§03)
- [x] G-01 Standalone Control Center interface, Capimax BRX identity, Arabic + English
- [x] G-02 Four layers: interface · reporting & analysis engine · control & security · data foundation
- [x] G-03 Main menu organised by daily work, 16 modules, each module groups its work screens + records
- [x] G-04 Every KPI carries definition, source, last-update time, opens the records behind it
- [x] G-05 Answers on request: counts of investors / properties / brokers / LPs by status, country, period, with a clear definition per number
- [ ] G-06 Weekly-usable delivery per phase; deploy without platform downtime — graceful-reload deploy script ready (deploy/backend), applies at the next deploy

## P — Design principles (§02)
- [x] P-01 Every number opens its records: total → list → individual profile → transaction/entry/document
- [x] P-02 Single source of truth: all screens and reports read the same records with the same definitions
- [x] P-03 Unique parties counted once within a KPI's scope; their transaction count shown separately
- [x] P-04 History kept: any report re-extractable as of a past date, later corrections recorded
- [x] P-05 Permission before data: staff see only what their permission allows — on screen, in search, in export
- [x] P-06 Extensible: add a country / currency / transaction type / data source without rebuilding core reports

## DF — Data foundation, 20 developments (§05)
- [x] DF-01 Stable unified identifiers for every property, party, transaction, document — used by all screens and reports
- [x] DF-02 Projects table; each property linked to the developer account and the actual owners (not free text)
- [x] DF-03 Unified ledger: every entry linked to the transaction that created it; status, currency, reserved balance
- [x] DF-04 Client money separated from revenue: independent platform revenue & fees ledger, separate from client balances and party payables
- [x] DF-05 Platform bank accounts registered in the system; every deposit and withdrawal linked to one
- [x] DF-06 Payment gateway events log: every Stripe and NOWPayments notification stored, used for reconciliation and duplicate/reversed detection
- [x] DF-07 Currencies & exchange rates: original currency + rate + rate date kept for every transaction converted to the reporting currency
- [x] DF-08 Commission status lifecycle: accrued → approved → paid
- [x] DF-09 Rent collected vs distributed: per period collected, distributed, remaining; realised vs expected yield
- [x] DF-10 Price effective dates: every unit price has an effective date, linked to the offering phase
- [x] DF-11 Certificate linkage: every certificate linked to the property and to the unit-transfer / purchase transaction directly
- [x] DF-12 Support data: owner (assignee), handling time, close date, linked transaction
- [x] DF-13 Document archive: copies archived at Capimax with issue date, expiry date and archive status
- [x] DF-14 Comprehensive audit log: who did what and when, values before/after, document access, export
- [x] DF-15 Permissions & dual approval: permissions by role and data type; independent approval for sensitive operations
- [x] DF-16 Historical snapshots: periodic snapshots of balances, holdings, arrears to re-extract any past-dated report
- [x] DF-17 Reconciliation results & exceptions: every financial and on-chain reconciliation result stored in an exceptions list with an owner
- [x] DF-18 Test data separation: clear flag on test data, excluded automatically from live operating reports
- [x] DF-19 Background & scheduled jobs engine: build large files and scheduled reports without blocking the panel
- [x] DF-20 Data & KPI dictionary: approved definition for every field and KPI, its source and calculation method

## M01 — Executive management dashboard (8 screens)
Screens:
- [x] M01-S1 Executive summary
- [x] M01-S2 Sales & collection
- [x] M01-S3 Installments & arrears
- [x] M01-S4 Liquidity & trading
- [x] M01-S5 Platform revenue
- [x] M01-S6 Investor journey
- [x] M01-S7 Geographic distribution
- [x] M01-S8 Concentration indicators
Capabilities:
- [x] M01-C1 Counts of properties and parties, value of contracted properties and offering value
- [x] M01-C2 Primary sales, secondary trades, collection, platform revenue, outstanding and overdue installments
- [x] M01-C3 Compare any period with another; analysis by property country, with a separate view by investor residence country
- [x] M01-C4 Investor journey funnel: registration → verification complete → first deposit → first purchase → repeat purchase, conversion rate between each stage
- [x] M01-C5 Concentration of sales and holdings in specific properties, developers or owners
- [x] M01-C6 Referral channel performance, available liquidity, average transaction settlement time
- [x] M01-C7 Every KPI carries definition, source, last update; every number opens the records counted in it
- [x] M01-T Trace example: click "primary sales this month" → list of purchases → each investor and property profile
- [x] M01-D Download: approved PDF summary; every table Excel / CSV

## M02 — Unified search & 360° investor profile (3 screens)
- [x] M02-S1 Unified search
- [x] M02-S2 Investor profile
- [x] M02-S3 Investor statements
- [x] M02-C1 Search by person / company / property name, email, transaction or certificate number, payment reference, contract or wallet address — results filtered by staff permission
- [x] M02-C2 Basic data, residence country & nationality, contact data, registration date, account & verification status, registration/referral source, linked broker
- [x] M02-C3 Number and names of distinct properties, total investment, every purchase: date, channel, units, unit price at purchase, value, fees, paid, remaining
- [x] M02-C4 Units currently owned per property; record of what was sold, transferred or received
- [x] M02-C5 Installment schedules: down payment, next installment, dates, paid, remaining, overdue
- [x] M02-C6 Returns due and distributed, certificates, exit requests, wallet movement, transfers, support requests
- [x] M02-C7 Registered bank accounts + status; account actually used in each withdrawal with amount, currency, dates, status, bank reference
- [x] M02-T Trace: search by payment reference → purchase → investor profile → wallet entry → certificate
- [x] M02-D Download: statement of investments / installments / wallet / withdrawals for one investor, for a period or a property

## M03 — Verification & document archive (5 screens)
- [x] M03-S1 Verification register
- [x] M03-S2 Document archive
- [x] M03-S3 Document preview
- [x] M03-S4 Missing & expired documents
- [x] M03-S5 Archiving settings
- [x] M03-C1 "Documents & verification" section in every party profile: investor, developer, owner, broker, LP
- [x] M03-C2 Verification continues via Sumsub; verification file linked to the party's record
- [~] M03-C3 Archive copies the integration allows retrieving and the retention policy allows keeping: migrate existing accounts, automate new ones — *live Sumsub retrieval proven with mocks only (no live keys locally); see VERIFICATION*
- [x] M03-C4 Per document: type, submission date, review status, expiry date, verification reference, approved version
- [x] M03-C5 Clear archive status: kept at Capimax / available only at Sumsub / retrieval failed
- [x] M03-C6 Statement of missing, expired, or failed-to-archive documents
- [~] M03-C7 Separate permissions to view status, preview, download; every preview and download logged with staff name and time — *a view-only preview opens as a browser file the browser can still save; see VERIFICATION*
- [x] M03-T Trace: broker profile → license document → archived copy → who viewed it and when
- [x] M03-D Download: documents statement by status, type, party

## M04 — Properties, offering & projects (5 screens)
- [x] M04-S1 Property register
- [x] M04-S2 Property profile
- [x] M04-S3 Buyers & holders statement
- [x] M04-S4 Price & valuation history
- [x] M04-S5 Rental returns
- [x] M04-C1 Name, location, country, project, developer, owners, legal entity, construction status and offering status each separately, approved value and its currency
- [x] M04-C2 Documents, valuations, insurance, linked smart contract
- [x] M04-C3 Units offered, sold, remaining; unique buyers; current holders
- [x] M04-C4 Buyers statement: units each bought, price, value, date, paid, remaining, currently owned
- [x] M04-C5 Overdue installments, transfers, secondary-market deals, dealings with LPs
- [x] M04-C6 Unit price evolution across offering phases with effective date of each price, valuation updates, secondary deal prices
- [x] M04-C7 Expected vs realised yield, rent collected / distributed / remaining, entitlement period, investors allocated
- [x] M04-T Trace: buyers count in a property → their list → purchase → investor profile
- [x] M04-D Download: buyers statement, holders register, price history — per property

## M05 — Developers & owners (6 screens)
- [x] M05-S1 Developers register
- [x] M05-S2 Developer profile
- [x] M05-S3 Project profile
- [x] M05-S4 Owners register
- [x] M05-S5 Owner profile
- [x] M05-S6 Listing requests
- [x] M05-C1 Developer profile: data, documents, projects, properties under each project, project value, offering values, completion milestones
- [x] M05-C2 Per developer: units offered/sold/remaining, unique investors, sales, collection, payables, settlements
- [x] M05-C3 Open each project and move to its properties and their sales statements
- [x] M05-C4 Owner profile: submitted properties, documents, status of each listing request, published properties, their value, units
- [x] M05-C5 Payables, payments, settlements, and the bank account used in each transfer
- [x] M05-T Trace: developer profile → project → property → sales statement → settlements
- [x] M05-D Download: sales & settlements statement per developer or owner

## M06 — Brokers, referrals & commissions (5 screens)
- [x] M06-S1 Brokers register
- [x] M06-S2 Broker profile
- [x] M06-S3 Referrals statement
- [x] M06-S4 Commissions register
- [x] M06-S5 Commission payouts
- [x] M06-C1 Data, account status, referral codes, total referrals split across investors and properties
- [x] M06-C2 Referrals statement with referred investors' and properties' names, date and status of each, resulting transactions and values
- [x] M06-C3 Commission per transaction: basis, rate, value, currency, status
- [x] M06-C4 Clear commission cycle: accrued → approved → paid, with remaining at each stage
- [x] M06-C5 Date of each payout/withdrawal, bank account actually used, transfer reference
- [x] M06-T Trace: total commissions → transactions that produced them → settlement method of each
- [x] M06-D Download: referrals, commissions and settlements per broker; total report for all brokers

## M07 — Secondary market (4 screens)
- [x] M07-S1 Secondary market dashboard
- [x] M07-S2 Offers register
- [x] M07-S3 Deal profile
- [x] M07-S4 Trading analytics
- [x] M07-C1 Offers by status, sellers/buyers unique, completed deals, units traded, trade value and fees
- [x] M07-C2 Analysis by property and period; time between offer publication and deal execution
- [x] M07-C3 Deal profile: who sold to whom, property, units offered/sold, unit price, value, fees, settlement status
- [x] M07-C4 Partial exit: what the investor sold and what remained in holding
- [x] M07-C5 Deal impact on outstanding installments of seller and buyer when tied to a plan
- [x] M07-C6 Deal linked to wallet entries, ownership record and blockchain transaction
- [x] M07-T Trace: deal → seller entry & buyer entry → blockchain tx on BscScan
- [x] M07-D Download: deals statement by property, period, status

## M08 — Liquidity providers & liquidity market (5 screens)
- [x] M08-S1 Liquidity market dashboard
- [x] M08-S2 Providers register
- [x] M08-S3 Provider profile
- [x] M08-S4 Provider account statement
- [x] M08-S5 Incoming, executed and pending requests
- [x] M08-C1 Data, documents, status, bank accounts, linked wallets
- [x] M08-C2 Registered, available and committed liquidity
- [x] M08-C3 Exit requests it handled, properties and units it bought or sold, counterparty, price, value, fees, settlement status
- [x] M08-C4 Account statement: opening & closing balance, deposits, withdrawals, paid & received, open positions, reference of each entry
- [x] M08-C5 Market level: active providers, incoming/executed/pending requests, units, value, fees
- [x] M08-T Trace: exit request → provider that executed it → payment entry → units transferred
- [x] M08-D Download: account statement per provider; market report

## M09 — Banks, payments & financial reconciliation (9 screens)
- [x] M09-S1 Platform bank accounts
- [x] M09-S2 Payments register
- [x] M09-S3 Deposits
- [x] M09-S4 Pending withdrawal requests
- [x] M09-S5 Executed withdrawals
- [x] M09-S6 Bank reconciliation
- [x] M09-S7 Payment gateway reconciliation
- [x] M09-S8 Financial discrepancies
- [x] M09-S9 Client money & revenue
- [x] M09-C1 Platform bank accounts, parties' registered accounts, accounts actually used in deposits, withdrawals, settlements
- [x] M09-C2 Per operation: party, amount, bank, currency, request & execution dates, payment reference, status, reconciliation result
- [x] M09-C3 Link platform records with gateway operations and bank transfers; show pending, duplicate, reversed and unreconciled operations and discrepancies
- [x] M09-C4 Separate wallet deposit from amount allocated to buying units
- [x] M09-C5 Client money balances, party payables and platform revenue as separate lines
- [x] M09-C6 Original currency + exchange rate and its date kept on conversion to a unified reporting currency
- [x] M09-C7 Statements by legal entity, country, currency, operation type
- [x] M09-T Trace: executed withdrawal → bank account used → matched bank entry → reference
- [x] M09-D Download: financial statements by entity, country, currency, operation type

## M10 — Client wallets (4 screens)
- [x] M10-S1 Wallets register
- [x] M10-S2 Wallet statement
- [x] M10-S3 Entries register
- [x] M10-S4 Financial vs digital comparison
- [x] M10-C1 Opening & closing balance, available and reserved
- [x] M10-C2 Every credit/debit entry: deposit, purchase, installment, transfer, distribution, commission, withdrawal, refund
- [x] M10-C3 Per entry: reference, date, status, the transaction that created it
- [x] M10-C4 Wallet blockchain address, network, related transactions
- [x] M10-C5 Financial balance shown separately from on-chain units, with record comparison for any difference
- [x] M10-T Trace: wallet entry → transaction that created it → property & counterparty
- [x] M10-D Download: wallet statement for any owner, currency, period

## M11 — Smart contracts, digital ownership & certificates (6 screens)
- [x] M11-S1 Smart contracts register
- [x] M11-S2 Contract profile
- [x] M11-S3 Blockchain transactions
- [x] M11-S4 Holdings reconciliation
- [x] M11-S5 Certificates register
- [x] M11-S6 Certificates follow-up list
- [x] M11-C1 Number of contracts and their states, linked properties; per contract: property, network, address, deploy date, version, units, audit report reference
- [x] M11-C2 Open the contract and its transactions in the network explorer directly
- [x] M11-C3 Mint / transfer / settlement ops: tx id, wallet addresses, quantity, date, execution status, internal record that created it
- [x] M11-C4 Internal holdings vs chain reconciliation report showing differences, pending and failed transactions
- [x] M11-C5 Test data separated from live operating reports
- [x] M11-C6 Certificates inventory; each linked to investor, property, purchase or unit-transfer transaction, with status and verification reference
- [x] M11-C7 Follow-up list for every completed investment without an issued certificate
- [x] M11-T Trace: certificate → purchase → on-chain issue tx → current holding
- [x] M11-D Download: contracts register, transactions, reconciliation report, certificates register

## M12 — After-sales, requests & customer service (6 screens)
- [x] M12-S1 Installments & collection
- [x] M12-S2 Returns & distributions
- [x] M12-S3 Transfers & gifts
- [x] M12-S4 Family, beneficiaries & claims
- [x] M12-S5 Support requests
- [x] M12-S6 Exceptions list
- [x] M12-C1 Installments, collection, returns, certificates, unit & balance transfers, gifts, family accounts, beneficiaries, claims
- [x] M12-C2 Inventory of each type by status, period, party, property, opening the linked record
- [x] M12-C3 Requests & support register: requester, date, status, owner, handling time, linked transaction
- [x] M12-C4 Independent exceptions list: confirmed payment not linked to a purchase, overdue installment, unmatched withdrawal, ownership difference, transaction that failed to settle
- [x] M12-C5 Assign each exception to an owner; record the action taken and its result
- [x] M12-T Trace: "unlinked payment" exception → payment → investor → action & result
- [x] M12-D Download: statements of operations, requests, exceptions by status and period

## M13 — Reports center (5 screens)
- [x] M13-S1 Reports library
- [x] M13-S2 Custom report builder
- [x] M13-S3 Saved templates
- [x] M13-S4 Scheduled reports
- [x] M13-S5 Downloads center
- [x] M13-C1 Ready library of 50+ reports covering every platform section
- [x] M13-C2 Report builder: staff picks category, columns, period, filters, grouping, previews, saves as template
- [x] M13-C3 Schedule periodic reports and notify owners when ready
- [x] M13-C4 Download the whole report, or all results matching filters, or selected rows/columns only — including what is outside the displayed page
- [x] M13-C5 Excel & CSV for statements, PDF for approved summaries; each file states platform name, period, filters, currencies, extraction date
- [x] M13-C6 Large files built in the background so the panel stays usable
- [x] M13-T Trace: "month-end arrears" template → monthly schedule → email to finance when ready
- [x] M13-D Download: Excel, CSV, PDF

## M14 — Data quality & history (4 screens)
- [x] M14-S1 Data dictionary
- [x] M14-S2 Data quality dashboard
- [x] M14-S3 Reports as of a reference date
- [x] M14-S4 Approved reports archive
- [x] M14-C1 Dictionary explaining each field and KPI: meaning, source, calculation, owning team
- [x] M14-C2 Show missing fields, duplicate records, unlinked transactions; track correction impact on reports
- [x] M14-C3 Distinguish in every report between a true zero and unavailable data
- [x] M14-C4 Past reference-date reports: holdings, balances, arrears at any month end
- [x] M14-C5 Keep approved report copies with dates; record later corrections to return to the numbers a decision was based on
- [x] M14-T Trace: approved report for a past month → numbers as they were → later corrections
- [x] M14-D Download: data dictionary and quality reports

## M15 — Permissions, audit & approvals (5 screens)
- [x] M15-S1 Users & roles
- [x] M15-S2 Permissions matrix
- [x] M15-S3 Audit log
- [x] M15-S4 Sensitive documents access log
- [x] M15-S5 Approvals queue
- [x] M15-C1 View / edit / approve / download permissions separated by role and data type
- [x] M15-C2 Viewing ID documents and full bank data restricted to authorised staff
- [x] M15-C3 Audit log: who executed or approved, when, record reference, values before and after
- [x] M15-C4 Logging of sensitive document previews/downloads and report exports
- [x] M15-C5 Independent approval from a second staff member for manual settlements, balance adjustments, distribution approval, and whatever you define
- [x] M15-T Trace: balance adjustment → approval request → who approved → value before/after
- [x] M15-D Download: audit log and access log

## M16 — Funding & acquisition pack (4 screens)
- [x] M16-S1 Pack builder
- [x] M16-S2 Detailed internal version
- [x] M16-S3 Redacted external version
- [x] M16-S4 Approved packs register
- [x] M16-C1 Growth, sales, collection, revenue, property portfolio, investor activity KPIs
- [x] M16-C2 Installments & arrears, secondary market, liquidity and brokerage performance
- [x] M16-C3 Financial reconciliation and digital ownership reconciliation results
- [x] M16-C4 KPI definitions and sources, statement of data still being completed, index of supporting operating documents
- [x] M16-C5 Aggregated external version with identity data, personal documents and bank accounts redacted
- [x] M16-C6 Every approved version recorded with its preparation date
- [x] M16-T Trace: Q3 pack → growth KPI → its definition → records that made it
- [x] M16-D Download: PDF pack, Excel supporting tables

## KPI — 36 approved KPIs (§06) — each: definition, source, method, update time, drill-down
Growth: - [x] K-01 Registered investors - [x] K-02 Completed verification - [x] K-03 Completed first purchase - [x] K-04 Current unit holders - [x] K-05 Active investors in period - [x] K-06 Repeat purchase rate
Sales: - [x] K-07 Primary sales - [x] K-08 Units sold - [x] K-09 Average investment value - [x] K-10 Offering completion rate - [x] K-11 Value of contracted properties - [x] K-12 Offering value
Collection: - [x] K-13 Collection in period - [x] K-14 Outstanding installments - [x] K-15 Overdue installments - [x] K-16 Default rate - [x] K-17 Expected collection - [x] K-18 Average days overdue
Trading & liquidity: - [x] K-19 Secondary trade value - [x] K-20 Units traded - [x] K-21 Offer execution time - [x] K-22 Executed liquidity requests - [x] K-23 Available liquidity - [x] K-24 Settlement time
Revenue & finance: - [x] K-25 Platform revenue - [x] K-26 Fees by source - [x] K-27 Client money balances - [x] K-28 Pending withdrawals - [x] K-29 Unreconciled differences - [x] K-30 Distributed returns
Quality & operations: - [x] K-31 Open exceptions - [x] K-32 Average handling time - [x] K-33 Open support requests - [x] K-34 Expired documents - [x] K-35 Pending certificates - [x] K-36 Ownership differences
- [x] K-DEF Example definition honoured exactly: "Active investor = verified investor holding ≥1 unit at period end, or executed a buy/sell in the period. Source: holdings & transactions. Update: real-time. Each investor counted once."

## RPT — 50-report library (§07) — each filterable by period/property/country/status/party; Excel/CSV/PDF; save as template; schedule
Investors (8): - [x] R-01 Comprehensive investors register - [x] R-02 Investors by country & nationality - [x] R-03 Verification & activation path - [x] R-04 Current unit holders - [x] R-05 Inactive investors - [x] R-06 Top investors - [x] R-07 Individual investor statement - [x] R-08 Registrations by referral source
Properties & offering (6): - [x] R-09 Property portfolio - [x] R-10 Offering status & construction status - [x] R-11 Sales by property - [x] R-12 Buyers statement per property - [x] R-13 Price & valuation history - [x] R-14 Expected vs realised yield
Sales & collection (6): - [x] R-15 Daily & monthly primary sales - [x] R-16 Collection by payment method - [x] R-17 Installments due - [x] R-18 Arrears ageing - [x] R-19 Defaults & forfeitures - [x] R-20 Expected collection for coming months
Secondary market & liquidity (6): - [x] R-21 Secondary deals - [x] R-22 Open offers & their age - [x] R-23 Partial exit - [x] R-24 LP transactions - [x] R-25 Provider account statement - [x] R-26 Available & committed liquidity
Finance (9): - [x] R-27 Client money balances - [x] R-28 Platform revenue by source - [x] R-29 Deposits - [x] R-30 Withdrawals - [x] R-31 Bank reconciliation - [x] R-32 Gateway reconciliation - [x] R-33 Pending differences - [x] R-34 Fees collected - [x] R-35 Statements by legal entity
Brokers & partners (4): - [x] R-36 Referrals - [x] R-37 Commissions accrued & paid - [x] R-38 Referral channel performance - [x] R-39 Individual broker statement
Digital ownership (4): - [x] R-40 Smart contracts register - [x] R-41 Blockchain transactions - [x] R-42 Holdings reconciliation - [x] R-43 Certificates issued & pending
Compliance & audit (4): - [x] R-44 Missing & expired documents - [x] R-45 Documents archive status - [x] R-46 Audit log - [x] R-47 Sensitive documents access
Management & funding (3): - [x] R-48 Monthly executive report - [x] R-49 Growth KPIs - [x] R-50 Funding & acquisition pack
- [x] R-ANY Any additional report creatable from the builder without programming

## ROLE — 8 ready roles, customisable (§08)
Permission columns: numbers & reports · personal data · ID documents · full bank data · edit · approve · export.
Access levels: full · view (read-only) · masked (aggregated / identity hidden) · none.
Columns in order: numbers&reports · personal data · ID documents · full bank data · edit · approve · export ("—" = no access)
- [x] RL-01 General manager — full · full · full · full · full · full · full
- [x] RL-02 Executive management — full · view · — · masked · — · full · full
- [x] RL-03 Finance — full · view · — · full · full · full · full
- [x] RL-04 Compliance & verification — full · full · full · view · full · full · full
- [x] RL-05 Operations — full · view · — · masked · full · — · view
- [x] RL-06 Customer service — — · view · — · masked · full · — · —
- [x] RL-07 Auditor — full · view · view · view · — · — · view
- [x] RL-08 External due-diligence party — masked · masked · — · — · — · — · masked
- [x] RL-09 New roles can be created and any role edited from the panel at any time
- [x] MC-01 Maker-checker: manual settlements (any manual settlement of a balance or pending transaction needs a second staff approval)
- [x] MC-02 Maker-checker: balance adjustments (recorded with value before/after, not executed before approval)
- [x] MC-03 Maker-checker: distribution approval (reviewed and approved before being added to investor balances)

## AT — Acceptance tests (§11) — all must pass before handover
- [x] AT-1 Request a count of investors / properties / brokers / LPs, open the list that made the number, reach the individual profile
- [x] AT-2 Download a specific slice of data with chosen columns and filters
- [x] AT-3 Trace a purchase and installment from property profile to investor profile and wallet entry
- [x] AT-4 Review a broker referral up to commission payout
- [x] AT-5 Trace a secondary deal and an LP operation up to settlement
- [x] AT-6 Open a document actually archived at Capimax
- [x] AT-7 Every report matches its original records; filters and permissions correct
- [x] AT-8 Re-extract a historical report at a past reference date

## PH — Phases (§09)
- [x] PH-0 Analysis & data dictionary: inventory of all data/records/sources, KPI definitions, roles, main screens design
- [x] PH-1 Data foundation & security: 20 developments, audit log, permissions & dual approval, jobs engine, data migration & linking (backfill from launch)
- [x] PH-2 Dashboard, profiles & search
- [x] PH-3 Finance & reconciliation
- [x] PH-4 Analytics & reports
- [ ] PH-5 Archive, funding & handover: Sumsub archive, data quality, funding pack, acceptance tests, training & handover — all built and checked; technical handover written (HANDOVER.md); stays open for the training session with the client's staff and the production deploy
