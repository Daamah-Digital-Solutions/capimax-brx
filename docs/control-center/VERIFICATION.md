# Capimax BRX Control Center — Verification log

Evidence behind every ticked item in `CHECKLIST.md`. An item is ticked only after (1) an automated
test, (2) a browser run on real records and (3) an independent reviewer pass. This file records
(1) and (2) as they happen; reviewer verdicts are added per item when the review pass runs.

Environment for browser runs: local dev (Django `:8000`, Vite `:8080`), local PostgreSQL with the
platform's own records plus clearly-marked test data (see "Local test data" at the end). UI driven in
**Arabic and English** at 1440×900.

---

## Automated tests (latest runs, 2026-12-06)

| Suite | Result |
|---|---|
| `manage.py test apps.control` | **121 tests, OK** after the reviewer fixes (fault-injection tests log expected errors) |
| `manage.py test apps.reports` (shared PDF engine) | **29 tests, OK** |
| `manage.py test apps` (whole backend, before the reviewer fixes) | **1,120 tests, OK** (20 min) |
| `npx tsc --noEmit -p tsconfig.app.json` (src/control) | clean |
| `npx eslint src/control --quiet` | clean |

Tests added in this pass (all in `backend/apps/control/tests/`):
- `test_reporting.ReportingApiTests.test_schedule_keeps_its_file_language` — a schedule stores its file
  language (defaults to the screen's), rejects anything but en/ar, and its run produces an Arabic file
  with "من … إلى …" and no arrow.
- `test_reporting…test_period_and_bucket_names_follow_the_file_language` — period text and month /
  quarter / year bucket names in both languages.
- `test_reporting…test_arabic_pdf_never_translates_a_person_who_shares_a_property_name` — an investor
  whose name equals a property's name keeps their own name in an Arabic PDF. **Proven to fail without
  the fix** (the name became the property's Arabic name) and pass with it.
- `test_reporting…test_country_names_and_pack_figures` — country codes (legacy "ksa"/"uae"/"uk", KYC
  "UAE", ISO) → names in both languages; funding-pack figure formatting (thousands separators,
  "<0.01%" for a real but tiny share).
- `test_api.ExceptionTextLanguageTests` (2 tests) — exception expected/actual texts, server error
  messages, filter choices and `/me/` value labels follow the reader's language.
- `test_foundation2.PlatformLedgerTests.test_ledger_total_only_within_one_book` — a ledger total is
  shown only when the rows are within one book.

### Independent review of the language/format pass — 14 findings, all fixed
| # | Finding | Fix | Proof |
|---|---|---|---|
| 1 | Two-line PDF headers could run into the next column (shared PDF engine) | Columns lend width so each header word fits; headers go on up to 3 lines, smaller size before any cut; wrapped cells are clipped too | `test_every_pdf_column_header_fits_its_column` (all datasets, EN+AR, 900 headers, 0 cut); rendered wallets EN / family accounts AR PDFs checked by eye |
| 2 | Grouped results (breakdowns, charts, pack tables) showed English property names to Arabic readers; Arabic sort used the English name | `group()` returns [EN, AR] labels next to the stored key (drill-down still filters on the key); dashboard charts, report breakdowns, builder, rent periods use them; Arabic sort on the Arabic name; name cache cleared when a property is saved | `test_grouped_property_names_follow_the_reader`; browser: purchases by property → "برج مارينا باي 8 / مساكن سكاي لاين هايتس 2", click → 8 records; R-11 Arabic PDF |
| 3 | Month chart labels shifted a month west of UTC | Month read from the bucket text in UTC | Simulated New York viewer: before "Oct 26", after "Nov 26" |
| 4 | Arabic day buckets in the left-to-right chart read "01 2026 نوفمبر" | Arabic axis text isolated right-to-left (axis only, not the table) | Browser layout boxes: year < month < day left-to-right = "10 يونيو 2026" read right-to-left |
| 5 | Boolean account status exported as TRUE/FALSE | Active/Inactive (نشط/غير نشط) as on screen | `test_file_words_match_the_screen` |
| 6 | A dimension dropped for a masked role still appeared as an empty file column | File columns come from the dimensions actually grouped | `test_a_breakdown_never_shows_a_dimension_the_role_cannot_group_by` |
| 7 | File header printed filters raw (`{'from': …}`, raw keys) | Date ranges as a period, choices by their labels | `test_file_words_match_the_screen` |
| 8 | Files said "Nowpayments"/"Lp market" vs screen "NOWPayments"/"Liquidity market" | One shared wording (`helpers.value_en`) for screen and files | `test_file_words_match_the_screen` |
| 9 | Text columns with labels not labelled in PDFs | PDFs label any column with choices or a translation (`exports.pdf_label`) | covered by 2 and 5 |
| 10 | Broker / company / holder names could be "translated" in PDFs | Own-name fields never translated (`pdf_raw`) | `test_file_words_match_the_screen` |
| 11 | Tiny negative % lost its sign in the pack | "-<0.01%" | `test_file_words_match_the_screen` |
| 12 | Empty breadcrumb on an approved template report | falls back to the period | code review (`||`) |
| 13 | ~200 extra queries on the approved list | correction counts in one query | list loads, counts shown |
| 14 | A file's language stayed set after building it inside a request | language restored after the rows are read | asserted in `test_grouped_property_names_follow_the_reader` |
Also found on the way: "pronova" shown lowercase in breakdowns (now "Pronova"); a "Total" line printed under an
empty PDF table (removed); Kosovo added to the country names.

---

## Browser sweep — what was driven and what it showed

### M01 Executive dashboard
- Summary, geography and the 36-KPI screen in Arabic: figures, comparison period, "<0.1%" for a real
  but tiny share (offering completion) instead of a flat "0%".
- Geography charts: countries named in Arabic ("الإمارات العربية المتحدة", "المملكة العربية
  السعودية" …), long names wrap onto two lines under the bar instead of overlapping.
- Nationality / residence charts show "(غير محدد)" — no local investor has KYC country data (true).

### M02 Search & 360° profile
- Search "yahia": every hit's summary line shows dates as dates, money as money, countries as names,
  statuses as labels and property names in the reader's language (was raw ISO timestamps, "ksa",
  "ready_portfolio", "52522.00").
- Investor profile: long e-mail wraps instead of being cut; registration source shows
  "مباشر (بدون إحالة)" instead of "direct"; purchases tab shows "برج مارينا باي" (Arabic name).
- Investor statement (R-07) PDF in Arabic: period fits ("من 1 يناير 2020 إلى 6 ديسمبر 2026"),
  property names in Arabic, channel "Pronova" capitalised, totals per section.

### M09 Banks, payments & reconciliation (earlier in this pass)
- Money page: month chart filled between first entry and period end; totals row hidden when rows span
  more than one book; revenue-only total $3.56 matches the card.
- Platform account registered with a fake test number — stored encrypted, shown masked "•••• 4321".
- Bank statement CSV import: 2 lines imported, 1 matched to WD-0A522C1520; re-import → 2 duplicates.
  Bank check: 2 checked, 1 matched, 1 exception EXC-591B0D2C9951 ($500).
- FX: EUR 1.085 recorded; decimal input accepts "1,085" (comma decimal) and Arabic-Indic digits.

### M04 Properties & projects
- Rent period Q2 2026 on Olaya Twin Towers linked to DST-1B1BAB434804: net $6,500, distributed
  $6,000, remaining $500, realised yield 0.2% = 6000×36500 / (12,000,000×91) — checked by hand.
- Test project "QA Test Project / مشروع اختبار" (is_test) linked to Olaya; profile shows the Arabic
  name; projects list hides test projects by default.

### M13 Reports centre
- Builder: purchases by month (8 + 2 = 10 purchases, 17 + 7 = 24 units), saved as template.
- Schedules: a schedule now carries a **file language**; the card shows "ملف عربي / Arabic file";
  "send now" produced an Arabic PDF: title, period "من 1 إلى 30 نوفمبر 2026", month bucket
  "نوفمبر 2026" (was English file, ISO dates, "01 نوفمبر 2026" for a month).
- Schedule text says the run time in the viewer's own time zone (07:00 UTC → 09:00 local).

### M14 History
- Approved reports archive in Arabic: library titles in the reader's language ("المبيعات حسب
  العقار"), periods as dates with the right arrow direction, count "تقريران معتمدان".
- Approved report detail: figures "as approved" vs "today", the breakdown-size figure now says what it
  counts ("عدد البنود حسب العقار" instead of "المجموعات").

### M16 Funding pack
- Pack list and detail in Arabic (dates, arrows, statuses).
- Rebuilt pack PDF (internal version, 7 pages) in Arabic:
  - KPI values with thousands separators ("657,734,692.00 دولار" — was "657734692.00").
  - Period fits the summary box.
  - Portfolio table: countries in Arabic, empty offering status shown as "غير محدد" (all 35 local
    properties have an empty offering status — true).
  - Top-20 investors: the investor "yahia" is shown as "yahia" (was replaced by the Arabic name of a
    test property also called "Yahia" — fixed, see tests).
  - Long column headers wrap onto two lines instead of being cut with "…".

### M15 Permissions (role masking)
- Local staff user with the **external due-diligence** role: dashboard shows aggregated figures only,
  no approve button; investors list shows names and e-mails masked ("•••S•••T", "q•••@e•••"),
  referring broker masked.

### Language & layout (all screens)
- Dates follow the UI language (Arabic month names, Latin digits); date ranges use "←" in Arabic so
  "from" reads first right-to-left; elements holding Arabic dates no longer force `dir="ltr"`
  (verified character order with the browser's layout boxes).
- Arabic counts use proper grammar (سجل واحد / سجلان / 5 سجلات / 12 سجلاً / 100 سجل).
- English UI re-checked after the changes (schedules, dates, arrows).

---

## Screen-by-screen review in the redesigned UI (2026-12-07)

The client approved the new look on 2026-12-07; every screen is now re-driven in it, in Arabic and
English, against the proposal text. Anything found is fixed before the item moves to `[~]`.

### M01 — drill chip (carried over)
- "Showing the records behind" chip now reads words, not raw values: "الشهر: يونيو 2026 · التصنيف: رسوم
  سوق السيولة" (was "period: month = 2026-06-01T00:00:00 · category = lp_fee"). Stacked revenue
  June segment → 2 records, $2.00.

### M02 — Unified search, investor profile, statements
**Search (S1, C1)**
- The search screen now has its own search box (was "type in the box above"); typing searches after a
  short pause and the address keeps `?q=` so a search can be shared; chips list what it searches.
- Each result leads with what it is about (property / person) with its reference as a chip; a payment
  is no longer titled by its gateway ("stripe"). Exact-match band in brand green (was the old gold).
- **Part of a reference** now finds the record: "INV-7CD0" → INV-7CD018815B6A (was "nothing found");
  4+ characters, labelled "Records whose reference starts with this" vs "Exact reference match".
  Test: `test_backend_review.StatementPartsTests.test_part_of_a_reference_finds_the_record`.
- Gateway reference "pi_dev_25830335e6a14a8892" → PAY-25830335E6A1 (payments, M09).
- Switching language refreshes what is on screen (was: Arabic labels kept from the cache after
  switching to English). Browser: same card read "Purchases · Marina Gate Residences" → "عمليات الشراء ·
  مساكن بوابة المارينا" → back.

**Trace (T)** payment reference → purchase → investor → wallet entry → certificate
- PAY-25830335E6A1 (Stripe, $100, succeeded) → INV-C40C19F041D1 → p5card investor; linked payment 1,
  certificate 1, blockchain tx 1; no wallet entry because it was paid by card (correct).
- Wallet-paid INV-1C1858CC1131 (kensington, $100 + $2 fee) → wallet entries 1, certificate 1.
- INV-7CD018815B6A ($15,000 demo seed, 1 Jul) has no wallet debit and no certificate — a seed
  artefact; it is listed in the exceptions ("استثمار مكتمل بدون شهادة") as it should be.

**Record header (all records)**
- Status pill is the record's own status: payment shows "ناجح" (was its purpose "شراء"); investor
  shows "نشط" (was the account type "مستثمر") plus "التحقق: معتمد".
- Reference chip hidden when it equals the title (payment showed PAY-… twice). Currency "USD" (was "usd").

**Investor profile (S2, C2–C7)** — Sara Al-Rashid (investor@demo)
- 7 purchases totalling $54,400 = sum of the rows (100+1,000+300+8,000+10,000+15,000+20,000).
- 534 units = holdings total (203 + 150 + 100 + 80 + 1 + 0): Olaya 200+3 bought; Riyadh 10 sold in the
  installment-position sale; the LP sale expired and both unit gifts were cancelled, so no units left.
- Wallet $30,888 = ledger: in 25,000 + 6,000 + 300 + 5 = $31,305; out 300 + 10 + 102 + 5 = $417.

**Statements (S3, D)**
- Built in the UI what the backend already supported (E1/E16) but no screen offered: on every library
  report — **sections** to include, **property**, **property country**, **investor**, **residence
  country** (only what the report's sections can take; a statement is already about one party), and
  **each section's own filters** and paging. The same choices go into the Excel/CSV/PDF, the saved
  template and the approved copy. A section that cannot take the chosen scope says so.
- New backend option `only` (section numbers): a statement of investments only / installments only /
  wallet only / withdrawals only. Tests: `StatementPartsTests` (6 tests: screen + file + template +
  export job, cleaning, balances note, Arabic property names, partial refs).
- **Opening / in / out / closing balances** now on screen (were only in files): $0.00 / $31,305.00 /
  $417.00 / $30,888.00 for Sara; when a scope is chosen, screen and file say the balances are for the
  whole account.
- Statement from the investor's profile, Excel, sections Purchases + Wallet movements, property
  "برجا العليا التوأم": file has 2 purchases (203 units, $20,300) + 2 wallet entries (reinvestment
  −$300, distribution +$6,000), header "الأقسام: المشتريات، حركة المحفظة · العقار: برجا العليا التوأم".
- Per-section filter: Purchases → channel Card → 1 record (INV-BC77BB67652F).
- Property list/picker now names properties in Arabic for Arabic readers (was English in the picker).
- Arabic "0 سجلات" (was "0 سجل").

**Independent review of M02 — gaps found and what was done** (tests: `test_backend_review.ReviewGapTests`, 9)
- G1 statement PDF kept only the first 8 columns (dropped fees / paid / remaining / status) → each
  statement section names the columns its PDF shows (`Section.pdf`); the investor (same on every row)
  is left to the header. PDF rendered EN + AR and read page by page: Purchases = reference, date,
  property, units, value, fees, paid, remaining, status; references print whole (were "INV-1C1858C…");
  Arabic dates whole (were "28 أكتوبر …"); balances read 31,305.00 (were 31305.00); the "N of M
  columns" note now also shows when the rows note does.
- G2 the referring broker's name in the investor list was not marked personal (it is everywhere else)
  → personal: masked for roles without personal data.
- G3 plan lists counted cancelled / draft plans as outstanding and overdue, and an installment due
  today as overdue → active plans only, overdue = due before today (same rule as the installments
  list, reconciliation and snapshots).
- Found while checking G3 on real data: Sara sold her whole Riyadh plan (14 Oct) and the buyer now
  holds it, yet her purchase INV-BC77BB67652F still showed paid $400 / remaining $600 (the buyer's
  installment and debt) → paid = down payment + installments paid before the sale, remaining = 0 once
  sold. Now $200 / $0; her purchases total $54,400 value / $53,600 paid.
- G4 a payment's own ID (the NOWPayments order id / Stripe metadata) found nothing → a full record ID
  (with or without dashes) opens that record. Browser: 7bfe3e2e-… → "The record with this ID" →
  PAY-7BFE3E2EBBF8 (NOWPayments, INV-6D0B13BF309F).
- G5 staff accounts reachable by reference in search: they are user accounts the role may already see;
  no change (noted).
- G6 / C5 the profile had plans but not each installment → "Installments" section added to the
  investor profile (dates, paid, overdue per installment).
- G7 exit requests not named as such → the liquidity-provider sales section is titled "Exit requests —
  sold or offered to liquidity providers".
- G8 returns due vs distributed → investor fields "Returns distributed" / "Returns due" (credited / not
  yet credited). Sara: $6,000 distributed (= the +$6,000 distribution in her wallet) / $0 due.
- G9 the trace had no test → `test_trace_payment_to_purchase_investor_wallet_entry_and_certificate`
  (payment reference → payment → purchase → investor → wallet entry and certificate of that purchase).
- G10 registration source is a referral code or "direct" — that is what the platform records (noted).
- Also: an investor who never started verification showed a blank status → "Not started" (filterable).

### M03 — Verification & document archive
- **S1 Verification register**: investors 12 (approved 10 / pending 2 / not started 2). The developer,
  owner, broker, LP and partner tabs showed sales and wallet money — now identity + verification only
  (company, contact, country, status, business verification, applied, approved; brokers: licence and
  expiry).
- **S2 Archive**: the 3 local documents belong to the demo account (test data), so the list is empty
  until "Test data" is on — correct. With it on: Broker licence / Licence / ID document, broker party,
  approved, "Kept at Capimax", Preview + Download.
- **Document type** reads as a name in both languages from a single list (was raw `broker_license` /
  Sumsub codes); filterable by type; the document page is titled by its type ("Broker licence").
- **S3 Preview / C7**: Preview and Download sit in the document page header. A preview is logged as
  "Viewed document" by qa-admin at 16:22:39 UTC and shows in the document's own audit trail.
- **Archiving run (S5)**: "Run now" waits for the job and says what happened (3 kept, then "3 already
  up to date"; "Sumsub is not connected on this server" locally) and refreshes the counts (was "file
  being prepared" and stale counts).
- **S4 Missing & expired**: tabs Expired / Expiring soon / Archiving failed / Only at Sumsub / Investors
  without documents / No expiry date; the investors-without-documents tab now shows identity and
  verification columns, not money.
- **Audit trail record type** read "control.archiveddocument" and the description "ArchivedDocument
  object (uuid)" → record types read as names in both languages (مستند مؤرشف / حساب مستخدم / مستثمر …,
  130+ types); a record with no readable name is described by its reference (DOC-0CD699193DAC).
- **Times in UTC**: every screen shows UTC with the label (07 Dec 2026, 16:22 UTC), as the files do —
  the screen showed the browser's local time (18:22) for the same entry.

### Independent review of M02 + M03 fixes — second pass findings and what was done
- **B1 (high) — a plan taken over whole showed fully paid.** The new holder's purchase row (recorded at
  the handover) carried no link to the plan, so it read paid = the whole position value, remaining $0,
  and the plan's unpaid installments sat on no purchase. → The row now records the plan it took over
  (`Investment.assumed_plan`, set by the market's whole-position sale and by a part sale / liquidity
  market / transfer of every unit); takeovers made before the change are linked by the migration
  (the row is written in the same transaction as the handover, matched within 2 minutes; checked: an
  unrelated purchase a day later is not linked). Paid = the seller's cash at the takeover (value − the
  installments then unpaid, never below 0) + the installments paid while they hold it; remaining =
  the plan's unpaid installments while it runs and is theirs. Real data (plan PLN-139A4D6CF962, Sara →
  broker@demo, 14 Oct): broker INV-EB9EE2422F66 value $1,100 / paid $500 ($300 cash + $200 installment
  of 15 Oct) / remaining $600 (was $1,100 / $0); Sara INV-BC77BB67652F $200 / $0. Purchases remaining
  total $1,139 = installment plans outstanding $1,139 (was $539 vs $1,139).
- **B2 — a plan handed over by a part sale of every unit, the liquidity market or a gift/family
  transfer** was not seen as sold, so the first buyer kept the new holder's installments → "sold" is
  now any whole handover (the takeover rows above), on every channel.
- **B3 — "Next due date" skipped a missed installment** → earliest unpaid (pending or missed); a past
  date means the plan is behind. Test: missed 40 days ago + pending in 20 days → the missed date.
- **B4 — an investor's installments were those of the plans they hold now**: a seller lost their own
  history, a buyer was shown the seller's payments, and a part buyer the rows copied from the old plan
  → the profile section and the statement (R-07) list the installments the investor paid while they
  held the plan, plus the unpaid ones of plans they hold. Real data: Sara 0 (she paid only the down
  payment), broker@demo 4 (paid #1 + 3 pending), split buyer / seller 6 pending each.
- Tests (`test_plan_handover.py`, driven through the real market services): whole-position sale and a
  part sale of all 7 units — first buyer, new holder, plans outstanding and each one's installments;
  backfill; a part buyer is not credited the seller's copied payments; next due.
- **PDF columns** (`PDF_COLUMNS`, max 9 per section): test — every listed report/section/column exists,
  and every non-grouped report section wider than 9 columns names its PDF columns (none missing).
- **R-13 price history** now also carries the secondary-market prices (completed deals, in the period);
  M04-S4 has tabs Offering prices / Valuations / Secondary-market prices.
- **A1** the archiving switch said "On approval" but it switches the nightly run (which also retries
  failures) → "Archive automatically every night — after 03:00 UTC … Off: only when someone runs
  archiving now", EN + AR.
- **A2** the type filter missed Sumsub's upper-case types → one choice per kind of document covering
  both (Passport = passport + PASSPORT; ID = id_front/id_back/id_document/ID_CARD/ID_DOC_PHOTO; …;
  Other = anything not listed).
- **A3** the type filter worked for roles that may not see document types → not offered to them and
  ignored if sent (finance: same rows with or without it).
- **A4** an applicant whose documents could not be read was only in the job result → also listed under
  "Archiving failed" (reference = applicant id) until a later run reads it, then removed (it holds no
  file, so retention does not apply to it).
- **A5** "Without documents" counted failed copies and other party types (a developer with only their
  investor KYC) → only documents kept at Capimax for that kind of party.
- **A6** a broker licence was dated by the broker account's creation → by its submission.
- **A7** expired tab showed copies already replaced → Expired / Expiring tabs show current documents
  only; a card's front and back are both current (side counted); an expired document is no longer the
  approved version; a document's party opens that party's own profile (developer, owner, broker, LP,
  partner — investor profile if they have no such account). Tests: `test_archive_review.py` (8).

### Independent review of the handover fix — third pass findings and what was done (2026-12-08)
The reviewer found the "linked takeover row" fix (B1/B2 above) still worked out each holder's figures
from the plan as it stands *now*, which breaks once the plan changes hands again or is split later.
Approach changed to **freezing each holding at the moment it is handed over whole**:
`Investment.closed_at / closed_units / closed_value / closed_paid / closed_upfront` are written on the
outgoing holder's row in the same transaction as the handover (market whole sale, part sale of every
unit, liquidity market, gift / family transfer — all through `record_acquisition_cost(plan=…)`).
A closed row shows its frozen figures and owes $0; only the open row owes the plan's unpaid installments.
- **#1 / #2 — a plan handed on again (A → B → C, or back to A)**: each earlier holder keeps exactly
  what they had paid when they handed it over; B's row no longer grows with C's payments. Test: round
  trip A → B → A — A's first purchase (down + #1, owes $0), B (cash + #2, owes $0), A's second purchase
  (cash + #3, owes the rest); sum of what purchases owe = plans outstanding; each one's installments.
- **#3 — the taker later sells part of the plan**: the part buyer's new row is the offering's units at
  the **original** price (so primary sales and units sold stay the same), the taker's own row is
  reduced by the part's share of what they paid, and the first buyer is untouched (their purchase row
  and their "Invested in offerings" are frozen). Test: 7 → taker → 3 sold on; first buyer identical,
  taker 4 units at 4/7 of their value, part buyer `plan_split` at $103.33, property primary sales and
  units sold unchanged, owed = outstanding.
- **#4 — a taken-over plan defaults** (only when `INSTALLMENT_FORFEIT_ENABLED`, off in production): the
  holder's own row now drops to the kept units too (it kept the full count before). Test.
- **#5 — grouped report sections printed a list's PDF columns** (R-03 / R-37 put a list and groups of
  the same dataset side by side, so a group could lose its measures) → grouped sections never take a
  PDF column list. Test: R-03 and R-37, every grouped section prints all its group + measure columns.
- **#6 — the backfill**: the migration rebuilds the links **and** the frozen figures from the record
  alone (secondary sales, liquidity market, transfers, plan acquisition, in time order, ±2 min). Test:
  after the round trip, wipe every link and frozen figure, run the migration → identical to live.
- **#7 — a filter the role may not use** (document type for finance) was still named in the file
  header and offered in the report library → `filter_usable()` is the one rule for offering, applying
  and naming a filter; the export header, the report options line and the library all follow it. Test.
- **#8 (minor) — archive tests** strengthened: finance sees the documents themselves (the "filter
  ignored" check is not vacuous); a newer front replaces only the older front, the back stays current;
  the investor profile's installments section uses the "held by" rule (seller 1, taker the rest), and
  the property profile lists every installment of its plans and has an Owners section.
- Dev data after the change (purchases list): broker INV-EB9EE2422F66 10 u / $1,100 / paid $500 /
  upfront $300 / owes $600; Sara INV-BC77BB67652F (closed) 10 u / $1,000 / $200 / $200 / $0; split buyer
  INV-C0E0261F45A8 2 u / $200 / $46 / $46 / $154; split seller INV-65F7A55792F7 5 u / $500 / $115 /
  $115 / $385. Purchases owe $1,139 = installment plans outstanding $1,139.

### Independent review — fourth pass (the frozen-holding fix itself), 2026-12-08
Live figures met rules 1, 2, 5 and 6; the reviewer found gaps mostly in rebuilding OLD records:
- **#1 (high) the backfill froze a holding as the plan is now**, not as it was when handed over: a part
  sold off later (or a default) shrank the first buyer's frozen units, and an old takeover row was
  never reduced by the parts sold while it held the plan → the backfill now sees each plan **as it
  stood then** (the parts split off later are added back: their units, value, down payment and their
  share of every installment; units forfeited at a later default too), and reduces an old takeover row
  for each part sold while it held the plan with the same arithmetic as the live code (its share at
  its own price, rounded the same way; kept units after a default). Test: takeover → taker pays #2 →
  sells 3 units → pays #3 → hands the rest on; old state restored, links and figures wiped, migration
  run → every purchase's link, frozen figures, value and units identical to live.
- **#2 (medium) the backfill could take a part sale for a handover** and link an unrelated purchase →
  only whole handovers (a new plan split off within 2 minutes means a part sale; the plan's own
  "acquired" date is no longer used), matched only to a row of the same channel and the same units,
  never linked twice. Test: part sale + a plain purchase of the same units a minute later → nothing
  linked, the seller still holds and owes the plan.
- **#8 (low)** the backfill ignored paid installments with no paid date → counted like the live code.
- **#3 (medium) an investor's installments lost what a later part sale copied** into the new plan
  (the seller paid #1 in full; 70% stayed on the old plan, 30% went to the new one) → the copied paid
  rows are credited to whoever held the plan when they were paid. Test: the seller's paid installments
  add up to what they paid; the part buyer is credited nothing.
- **#4 (medium) "Primary sales only" (R-11) counted units twice after a takeover + part sale** (the
  first buyer's frozen 7 + the part's 3) → a part split off a plan that was already taken over is not
  a sale from the offering (its units are in the first buyer's purchase). Test: primary units/value =
  the property's sales (7 / $723.31).
- **#5 (medium) a developer's / owner's "Collected at purchase" fell after a part sale** → counts the
  part's share of the down payment. Test: equal to the down payment before and after.
- **#6 (low)** a default left the taker's certificate on the forfeited units → refreshed. Test.
- **#7 (low)** saved templates still listed the restricted filter → follow the role. Test.
- **#9 (test gaps)** the older backfill test now wipes and checks the frozen figures too; the liquidity
  market takeover test checks paid / owed and owed = outstanding.
- Each new test was checked to fail with its fix undone (4 failed as expected), then restored.
- **Deploy issue found while re-migrating dev:** adding the columns and writing rows in one migration
  fails on PostgreSQL ("pending trigger events") → `investments 0007` = the columns, `0008` = the
  backfill. Dev re-migrated through both; purchases owe $1,139 = plans outstanding $1,139 (unchanged).
- Earlier in the same pass: two older tests updated to the new behaviour (a test that built a
  takeover by hand now freezes the seller like the real sale does; a totals test expects the
  one-currency marker), full suite 582/582 OK before this round.

**Reviewer's check of these fixes:**
- **Fully fixed:** #3, #5, #6, #7, #8 and #9.
- **Partly fixed, with three new edge cases:**
  - The backfill counted a part at its size *now*. If the part had since been split again, the takeover row was rebuilt too large. → It now counts the part's units at the moment it left the plan.
  - A whole handover made within 2 minutes after a part sale was missed. → A split counts as a part sale only if it was made for *that* recipient.
  - "Primary sales only" checked only the plan's direct parent, so a part of a part was still counted. → The check now walks up the chain of splits.
- **Tests added for each:**
  - The backfill test now includes a part of the part.
  - A part sale followed a minute later by a gift of the rest: links and frozen figures are identical to live.
  - Primary sales stay at 7 units / the property's sales after a part of a part.
- Each of the three tests was confirmed to fail with its fix undone (3 failures as expected), then the fixes were restored.
- The Units column description now says a frozen holding includes any units forfeited at a later default. Forfeiture is off in production.
- **Dev database:** re-migrated from 0006 through the new 0007 and 0008. Figures unchanged: owes $1,139 = outstanding $1,139.
- **Note for deploy:** production never ran the old 0007, which held the backfill. Only this dev database did, and it was rolled back and re-migrated.
- **Full suite before this round:** 585/585 OK.

### M04 — Properties, offering & projects (browser, EN + AR, 2026-12-08)
- **M04-S1 register**: offered = sold + held by test accounts + remaining on screen (Olaya
  0 + 203 + 119,797 = 120,000); Marina Bay 17 sold / 4 buyers / 6 holders checked against the records.
- **M04-S2 property profile**: Marina Bay — 17 units / $1,700 primary sales, same as the register;
  Skyline Heights — new Installments section lists all 12 installments of its two plans ($539.00 =
  the database sum; the last row of each plan carries the rounding: $25.70 / $64.15), each linked to
  its holder; Olaya — Owners "Demo Owner", owner accounts 1, Owners tab 1. Every tab name in Arabic.
- **M04-S3 R-12** (Skyline Heights): purchases 7 units / $700 / paid $161 / owes $539 (= its
  installments); holders 7 units, 6 locked. PDF EN + AR: 9 of 11 purchase columns with the note to use
  Excel for all. Fixed: Arabic section "الحملة الحاليون" (read as "the current campaign") → "الحائزون
  الحاليون"; R-09 description likewise; the screen's Arabic name was different in the menu and on the
  property page → "كشف المشترين والحائزين" in both; a tiny ownership printed "0.00%" in PDFs →
  "<0.01%". The holdings' property link (by slug) opens the property profile.
- **M04-S4**: offering prices with localized phase names ("المرحلة 3"); secondary-market prices tab —
  3 completed live deals, newest first, 4 units / $410 (the broker's takeover is between test
  accounts, so it is left out of live figures, as designed).
- **M04-S5 rental returns**: $8,000 collected − $1,500 expenses = $6,500 net; $6,000 distributed;
  $500 not yet distributed; realised yield 0.2% a year on the $12M approved value (91-day quarter).

### Proposal-text review of M02–M04 (independent reviewer, 2026-12-08)
An independent reviewer compared every M02–M04 item with the proposal's own wording. Result: 35 met,
5 partly met. The 5 were closed as follows (tests: `test_m04_review.ProposalGapTests`; each fails with
its fix undone):
- **M04-T / P-01 — a count opens the records it counts.** A property's "Unique buyers" opens exactly
  the investors it counts. "Current holders" opens the **holdings** behind it, one row per holder
  (see the next section for why). Both links work in lists and on the property profile. A zero has no link.
- **M04-C4 — the buyers statement shows what each buyer owns now.** R-12 has a new "Owned now" column,
  on screen and in the PDF.
- **M04-C1 — location.** The property profile shows the location, in Arabic when there is one.
- **M02-C3 — properties invested in.** The investor profile shows the number of properties and their
  names, in Arabic when the site is in Arabic.
- **M03-C5 / C6 / C1 — documents:**
  - status "Retrieval failed" / "تعذّر الاسترجاع";
  - R-44 has an "Archiving failed" section;
  - M03-S4 has a "without documents" tab for every kind of party: investors, developers, owners,
    brokers, LPs and partners;
  - the profile section is titled "Documents & verification" / "المستندات والتحقق".

**Remaining limitations** (told to the client; nothing more was built for them):
- **M03-C7:** a view-only role sees a document preview opened as a browser file, which the browser can
  still save. Fully preventing that would need a watermark or an in-page viewer.
- **"Missing document":** this means the party has no document kept at Capimax as that kind of party.
  A missing *specific* type, such as no proof of address, is not detected.
- **Sumsub:** the live retrieval path is tested only with mocks, because there are no live Sumsub keys
  on this machine.

### Drill-down follow-ups (browser, EN + AR, 2026-12-08)
- **The holders count and its list did not match.** Marina Bay showed **6** current holders, but its
  list opened **5** investors. The sixth holder is `lpbuyer@example.com`, a liquidity provider that
  holds 2 units bought on the LP market, and the investors list (by design) does not include LP
  accounts. Fix: "Current holders" now opens the **Holdings** list for that property, one row per
  holder, and that list gained an "Account role" column ("Liquidity Provider" / "مزود سيولة"). The
  R-12 holders PDF prints the same column. Result: 6 rows, totalling 17 units and $1,700, the same as
  the 17 units sold. The test also adds an LP holder, which must be counted and listed.
- **The filter chip showed a raw key.** It read "bought_property_id = 17518d3f-0e6". It now reads
  "Bought units in Marina Bay Tower" / "اشتروا وحدات في برج مارينا باي", and the holders chip reads
  "Units held now in Marina Bay Tower" / "الوحدات المملوكة حالياً في برج مارينا باي". Each drill-down
  pin is described by its dataset. Property names come from the database, not from the link.
  Distribution and snapshot pins are described too.
- **A malformed id in an edited link caused a server error.** It now matches nothing ("0 records").
  This applies to every pin; tested with a bad property id and a bad plan id.
- **Page titles stayed in the language they were clicked in.** This happened across the Control
  Center: "Unique buyers" stayed in English after switching to Arabic. Links now carry the title in
  both languages and the page shows the one in use. Where a title exists in only one language, the
  link records which, and in the other language the page shows the list's own name instead. Checked:
  Arabic → English on the holders list, and an Arabic-only title opened in English.
- **The screen and the PDF showed different percentages.** The screen showed "<0.1%" where the PDF
  showed 0.02% and <0.01%. The screen now uses 2 decimals and "<0.01%" / ">-0.01%", as the PDF and
  Excel files do. R-12 on screen: 0.02%, <0.01% ×5. The dashboard tiles were checked: the layout
  is unchanged.
- **Also checked in the browser:**
  - M03-S4 has all six party tabs. The LP tab lists 3 live LPs, each with 0 documents in the
    database; the 4th LP is a test account.
  - The investor profile shows "Properties invested in 1", "Property names: Marina Bay Tower" /
    "برج مارينا باي", and "Documents & verification" / "المستندات والتحقق".
  - The document filter offers "تعذّر الاسترجاع".
  - R-44 lists "تعذرت أرشفتها" among its 8 sections.
  - The R-12 PDF in Arabic: "المملوك حالياً" (owned now) is filled, and "نوع الحساب" (account type)
    shows "مزود سيولة" (liquidity provider) for the LP.
- **Mutation check** (scratchpad `mutate6.py`): each fix was undone one at a time and its test re-run;
  every file was restored afterwards. **10 of 10 were caught:**
  - the buyers link removed;
  - the holders link pointed back at investors;
  - the holdings list no longer requiring units above 0;
  - the holdings list no longer requiring "active" status;
  - the readable pin labels removed;
  - a bad id crashing again;
  - account role missing from the PDF;
  - "Owned now" missing from the PDF;
  - the Arabic location dropped;
  - the "Retrieval failed" label dropped.

  The first run found a gap: the holders test had no sold or emptied position, so the two holdings
  conditions went untested. Two holdings were added to the test: one marked sold that still has units,
  and one active with 0 units. Neither may be listed or counted.
- **Full suite:** 591/591 OK (control, reports, installments, secondary_market, investments, lp,
  transfers, certificates). Run before the test was strengthened; the change was to the test only, and
  test_m04_review + test_plan_handover were re-run afterwards (28 OK). Frontend typecheck clean.

### Independent re-check of 060d06c — findings and what was done (2026-12-08)
An independent reviewer re-read the committed M02–M04 fixes against the proposal. Every finding was
fixed and has a test in `test_m04_followup.py`:
- **R-12 "Current holders" listed former holders.** The report still used the old investors link.
  It now opens the same holdings list as the screen: active positions with units above 0. Test: a
  sold position and an emptied one are not listed, and the list length equals the register's count.
- **Staff and admin accounts were counted as buyers but not listed.** "Unique buyers" (property) and
  "Unique investors" (developer, owner) now count only real people: not test, staff or admin
  accounts. The count and the list it opens are always the same people. Test: a staff purchase, an
  admin purchase and a test purchase, with count = list = 1.
- **"Unique buyers" did not match R-11's "primary sales only".** Both now use one definition:
  - a completed purchase of the offering's own units, not a resale, gift or transfer;
  - an ordinary part of a plan bought from its first holder **is** a purchase from the offering;
  - a part split off a plan that was already handed over whole **is not**, because its units are
    still in the first buyer's purchase.

  Driven through the real market services. Tests: ordinary part sale (buyers = R-11's buyers = seller
  + part buyer) and part sale after a handover (buyers = R-11's buyers = first buyer only).
- **A malformed `ids` value in a link was a server error (500).** It is now a 400 with "A value in this
  link is not valid." / "إحدى القيم في هذا الرابط غير صالحة.", on both the list and the grouped
  query. Test: 4 lists × 2 queries, plus the Arabic message.
- **Wording.** "Archiving failed" is now "Retrieval failed" / "تعذّر الاسترجاع" everywhere: the R-44
  section and description, the M03-S4 tab and intro, and the archive-settings tile. This is the
  proposal's wording: the copy could not be retrieved from Sumsub.
- **M03-S4's "without documents" tabs included applicants still pending.** They now match R-44:
  verified investors, and approved developers, owners, brokers, LPs and partners. Tab titles say so,
  e.g. "مستثمرون متحقق منهم بلا مستندات". Browser: the tab shows "Filters 2" and every row reads
  "معتمد" (approved).
- **Two properties with the same English name were merged in "Property names".** Names are now
  collected per property and each reads its own Arabic name. Test: two "Twin Tower" properties →
  "Twin Tower · Twin Tower" / "البرج الشمالي · البرج الجنوبي".
- **The rental-returns page** put the English property name in the Arabic drill title. Property
  names now load in the language in use, and the title is tagged with its language: "التوزيعات ·
  برجا العليا التوأم". Found while checking it: its "Open the property profile" link, and the property
  chips on the project cards, used the property's slug as its id and opened a 404. Both now link by
  id. Browser: the profile opens.
- **Found while writing the tests:** the reader's language stayed set on the worker thread after a
  request, so the next request handled by that thread could start in the previous reader's language
  until it set its own. Each request now resets it when it ends.
- Not changed, by decision: the property profile's "Holdings" section remains the history of every
  position, like every other profile section. "Current holders" (the figure and R-12) are today's
  holders only.

### M05 — Developers & owners (browser, AR, 2026-12-08)
- **M05-C2 / P-02:** each developer and owner reads like the property register:
  - columns: units offered, sold, held by test accounts and remaining; unique investors; sales;
    collected upfront and in installments; credited; paid out; balance now;
  - a test account's purchase is never a sale;
  - a property owned by several owners is shown in full for each of them, but the register never adds
    it up across owners (no total on those columns).
- **P-01:** the unique-investors figure opens exactly those investors. The chip reads "Bought from the
  properties of devjourney" / "اشتروا من عقارات devjourney".
- **M05-C1 / M05-T:** a property's developer account is its project's developer.
  - Setting a project's developer fills it on the project's properties that have none, with an audit
    line ("Took the developer of its project").
  - A project whose properties belong to another developer is refused.
  - Putting a property into a project of another developer is refused, in the reader's language.
  - A new data-quality check lists older mismatches.
- **M05-S6:** listing-request types read in words, e.g. Residential / سكني.
- **Browser, local data (Arabic):**
  - The QA project was given developer devjourney. Olaya Twin Towers (inside it) took that developer,
    and the audit log shows the line.
  - Moving Riyadh Skyline Tower (developer Demo Developer) into the project was refused with the
    Arabic message, and the dropdown stayed as it was.
  - Marina Bay Tower was linked to devjourney.
  - The register then showed: offered 170,000, sold 17, remaining 169,780, unique investors 4,
    sales $1,700. The same as the property register: Marina 50,000 / 17 / 0 test / 49,983; Olaya
    120,000 / 0 / 203 test / 119,797.
  - The 4 opens exactly those 4 investors, with the chip and the Arabic title.
- **Found in the browser and fixed:**
  - The project dialog's developer list showed id fragments ("c5ca4a38") for developers with no
    company name. It now shows the company, else the contact name, else the reference.
  - Remaining 169,780 did not read as offered − sold (17) on screen. The register now shows "Units
    held by test accounts" (203), as the property register does.
  - Project-card property chips now read in Arabic.
- **Wallet balance (found in the browser):** a developer or owner with no wallet record showed a blank
  balance. A missing wallet now reads $0.00 (nothing is in it), in the developers, owners and
  investors registers. Test: `WalletBalanceTests`.
- **Decision recorded with the a8 test:** an ordinary buyer of part of an installment plan IS a buyer
  of the property: their units are in "units sold", their money is in "sales", and R-11 counts
  them. The exception is a part split off a plan that had already been handed over whole. The
  older test `test_a8_test_accounts_are_not_sales_but_still_take_units` expected the old count, and
  now expects 2 buyers, with this reason in the test.
- **Mutation check** (each fix undone in turn; its test must fail; every file restored), 13 mutants:
  - 12 were caught: staff counted, resold part counted, plan-split buyer dropped, R-12 pin, bad link,
    same English name, R-44 wording, test-units column, project card Arabic names, property of
    another developer, project of another developer, blank wallet balance.
  - 1 equivalent mutant: dropping `developer_account__isnull=True` from the data-quality check
    changes nothing. Django's negated comparison on a nullable column already includes the empty
    values. The test does cover a property with no developer. The clause is kept as written, for
    the reader.

### M06 — Brokers & commissions (proposal p. 10; browser, AR + EN, 2026-12-09)
Gaps found against the proposal text, and what was done:
- **M06-C1 / P-01, brokers register:**
  - Referrals are split between "Referred investors" and "Referred properties" (the broker's property
    referrals, whatever their status).
  - New column "Not paid yet", for commissions accrued or approved and not paid out.
  - Each count and sum opens its records:
    - referred investors → the referrals statement for that broker;
    - referred properties → their property referrals;
    - commissions → that broker's commissions;
    - paid → the paid ones;
    - not paid yet → the accrued and approved ones.
  - The totals of each opened list equal the figure.
- **M06-C2, referrals statement:**
  - Three tabs: referred investors, referred properties, client invitations.
  - An investor row shows:
    - the investor's name and verification ("Not started" when there is no verification record, as
      in the investors register);
    - the properties they bought, by name in the language in use;
    - their purchases and the amount invested.
  - Purchases are counted as "units sold" and R-11 count them: a resale bought on the market is not a
    purchase that resulted from the referral.
  - A referred property row shows its date, status, the property it became, and what it produced:
    units sold from the offering and their value, excluding test accounts, as the property register.
- **M06-C3 / M06-T, each commission:**
  - The currency is shown by default.
  - New column "Purchase": the purchase that produced the commission, which opens it.
  - New column "Earned on": the purchase itself (its price or down payment) or an installment of its
    plan. It is read from the reference the platform's commission service records on the balance
    entry.
- **M06-C5:** new column "Settled by":
  - bank withdrawal / crypto withdrawal (the broker's withdrawal that paid it out);
  - "Payout recorded by finance" (a manual payout with its reference);
  - "Not paid yet".
- **Paid tab:** shows the purchase, how it was settled, the payout reference and the account the
  payout went to. Found in the browser:
  - "Paid via" / "طريقة الدفع" showed a reference, so it is renamed "Payout reference" / "مرجع الصرف".
  - "Bank account used" showed a crypto wallet for a crypto withdrawal, so it is renamed "Paid to
    (account)" / "الحساب المحوَّل إليه".
- **Tests:** `test_m06_review.py`, 5 tests. They use the platform's own `credit_broker_share` and a
  real installment plan. They cover:
  - the split, the drills and their totals;
  - names in both languages and the resale left out;
  - a referred property's sales;
  - purchase, tranche, currency and settlement (crypto and recorded);
  - the installment tranche.
- **R-36 / R-39 (M06-D):**
  - R-36 "Referrals" now has two sections: the referred investors, and the referred properties with
    status and sales.
  - R-39, the broker statement, adds the broker's referred properties.
  - Both name the columns their PDF prints. The referrals list grew to 10 columns, and the full suite
    caught that it had no PDF list.
  - Test: `test_reports_carry_the_referred_properties`.
- **Mutation check (M06), 10 mutants, all caught:**
  - referred properties counting every lead;
  - the referrals drill not narrowed to the broker;
  - a resale counted as a referral purchase;
  - verification blank without a record;
  - test-account sales counted for a referred property;
  - purchase reference blank;
  - installment tranche lost;
  - withdrawal method not read;
  - currency hidden;
  - R-39 without the referred properties.

  The test-account case needed a test account's purchase in the test before it could fail.
- **Full suite:** 614 tests OK (control, reports, installments, secondary_market, investments, lp,
  transfers, certificates). Frontend typecheck has no errors in `src/control`.
- **Browser, local data:**
  - Brokers register (AR + EN): QA Broker shows 2 referred investors, 2 referred properties,
    commissions $7.50, paid $4.50, not paid yet $3.00. The totals row matches.
  - "Not paid yet" opens 1 commission of $3.00: Olaya Twin Towers, purchase INV-ABEED59F178B, earned
    on the purchase, USD, "Not paid yet". The purchase link opens that purchase's record.
  - Referrals statement:
    - Laila Referred: verified, Marina Bay Tower / برج مارينا باي, 1 purchase, $300, commission $4.50.
    - Omar Referred: not started, Olaya Twin Towers, $200, $3.00.
  - Referred properties:
    - "Marina Bay Tower (via QA broker)": listed, 20 units, $2,000. The property register shows the
      same 20 / $2,000.
    - "فيلا الياسمين": under review, 0.
  - Client invitations: "Sami Invited", invited.
  - Paid tab: COM for Marina Bay $4.50, settled by crypto withdrawal, reference QA-WD-1, account
    "USDT (TRC20) ••••9f2a".
  - Broker profile (M06-S2): its figures read the same as the register (2 / 2 / $7.50 / $4.50 /
    $3.00). Its commissions list shows both commissions with purchase, earned on, currency and
    settlement. The list of the broker's property referrals and client invitations was titled
    "Broker leads" / "عملاء الوسطاء المحتملون" ("prospective clients"), which was wrong for property
    referrals. It is renamed "Broker referrals (properties & clients)" / "إحالات الوسطاء (عقارات
    وعملاء)".
  - The commission rate applied is 1.5% (the property's own rate), not the broker's 2%. This is the
    platform's rule: a property rate wins.


### Independent review of M05 + M06 (at 547f45d) — findings and what was done (2026-12-09)
Nine findings, each checked against the code before fixing:
1. **M05-D — no developer / owner statement.** New reports R-51 / R-52 "Sales & settlements
   statement", with the subject a developer / an owner. Four sections: its properties; the sales of
   its properties' offering (the same records "units sold" and "sales" open); the proceeds credited to
   its wallet; its withdrawals with destination and transfer reference. The statement shows the
   wallet's opening / closing balance like the other statements. The record page of a developer /
   owner has the statement button. A new `Section.live_only` keeps a statement section reading like
   the register (test properties and test buyers left out even for the subject).
2. **"Paid" did not open what it counted.** Commissions are credited to the broker's wallet at
   accrual, so money can leave before approval (`settle_commissions_fifo` writes `paid_amount` on
   accrued / approved rows). The figure is renamed "Paid out" / "المصروف" and opens every commission
   with money paid out, whatever its status (new filter "Money paid out"). "Settled by" gains
   "Withdrawn by the broker before approval" and "Partly withdrawn by the broker". New optional
   columns "Accrued, not approved" and "Approved, not paid", each opening its records.
3. **Payout reference, date and amount.**
   - "Payout reference" was the withdrawal's own reference. It is now "Withdrawal" / "عملية السحب"
     (opens it), and a new column "Transfer reference" / "مرجع التحويل" shows the bank / chain reference
     of that payout (or, for a payout recorded without a withdrawal, the reference recorded with it).
   - A commission marked paid takes the withdrawal's payout date, not the approval time.
   - Marking paid is refused when the selected commissions exceed what the withdrawal paid out minus
     what it already settles (message in English and Arabic).
4. **Referred investors counted test accounts** while the list they open does not: now left out.
5. **Test properties in developer / owner figures.** Supply, units sold, test units, remaining,
   unique investors, sales, collected (upfront and installments), project and property counts now
   leave out test properties, as the property register.
6. **"Credited to it" counted proceeds of other parties' properties** (the platform credits the
   account that submitted a property). First fixed by keeping only its own properties; the second
   review (below) showed this hides real money, so it is settled as a wallet figure — see there.
7. **M05-C1 completion milestones.** New datasets "Construction phases" (dates, progress, the phase's
   published status, unit price in the phase, and a state: done / past its date / under way / not
   started) and "Construction milestones" (reached once the property's construction progress gets to
   the threshold). Shown on the project, property and developer profiles.
8. **Units sold, sales and credited did not open their records** on developers / owners. Each opens
   exactly what it adds up (purchases from the offering of its live properties; the ledger entries
   above); the opened totals equal the figure.
9. **Downloads.** R-37 and R-39 commission PDFs print the settlement and the transfer reference.
   R-38 adds "Commissions by broker": commission, paid out, not paid yet.

Found in the browser while checking these:
- A developer without a company name showed an empty "Developer" in the property, project, purchase
  and holding lists. It now reads by its contact name, as the developers register.
- The R-51 PDF printed "170,…" and "169,…" in its totals and "09 ديسمبر 2…" in a date. In every PDF
  (shared `apps/reports/brand.py`) a figure now shrinks to fit before it could ever be cut, and a date
  too long for its column goes on two lines.

Tests: `test_m05_m06_followup.py` (19 tests by the end of the five passes); `test_m06_review.py` updated for the "Withdrawal" /
"Transfer reference" split; R-library test now lists R-01…R-52.
Mutation check: 19 mutants (each fix undone in turn), all caught; the PDF fix fails its test with
the old `brand.py`, and the date case fails without the date fix.
Browser (AR), local data:
- devjourney: units sold 22 opens 10 purchases, total 22 units / $2,200 (chip "المباع من عقارات
  devjourney"). Demo Owner (test data on): credited $85,294 = $294 for Olaya Twin Towers + $85,000
  recorded without a property; Demo Developer $200 for Riyadh Skyline Tower.
- Riyadh Boulevard Phase Project: "مراحل الإنشاء" 4 — الموقع والأساسات منجزة 100%، البناء الإنشائي قيد
  التنفيذ 42%، الواجهة والأنظمة / التسليم لم تبدأ.
- R-51 for devjourney (PDF, AR): 2 pages; properties 170,000 / 22 / 203 / 169,775 / $2,200 in full;
  sales of its properties total 22 units / $2,200, the same as the register.

### M07 — Secondary market (proposal p. 10; browser, AR, 2026-12-09)
Gaps found against the proposal text, and what was done:
- **M07-C1, dashboard (M07-S1):** "completed deals" and "fees" were missing. New K-37 "Completed
  secondary deals" (by completion date) and K-38 "Secondary trading fees" (buyers' fees plus sellers'
  fees, shown as parts). The screen shows K-19, K-20, K-37, K-38, K-21; the primary settlement time
  that sat there is not a secondary-market figure and left it.
- **M07-C3, each deal:** the seller's fee is shown by default next to the buyer's, with a "Fees"
  column for both (optional).
- **M07-C4 / C5 / C6, deal profile (M07-S3):** opens the seller's and the buyer's holding of the
  property as they stand now; for an installment position, the installments of the plan sold; for a
  part of a plan, the buyer's installments taken from it (the buyer's plan split from the seller's).
  Wallet entries, chain transactions and exceptions as before. A deal with no buyer yet has no
  buyer section.
- **M07-D, R-21:** the deals statement carries seller's cash, both fees and the fees total; its PDF
  prints ref, completed, seller, buyer, property, units, value, fees, status.
- **M07-S4, analytics (browser):**
  - "Average execution time by month" showed "No records in this period" with 3 completed deals:
    they executed within minutes, so the average is 0 and the chart took 0 for no activity. An average
    is now empty only where there were no records; months without deals show a gap, not "0 hours".
  - The month labels ran into each other in the narrow card; overlapping labels are now skipped.
- **Tests:** `test_m07_review.py`, 5 tests, including a real partial plan sale
  (`create_part_listing` + `purchase_listing`) where the seller's and the buyer's installments add up
  to the original plan. KPI tests now count 38.
- **Mutation check (M07), 8 mutants, all caught.** The first run left one alive (the buyer's holding
  read for the seller); the test now checks the buyer's own units, and the mutant fails.
- **Browser (AR):** offers register — SMD-C4153168B90E split-seller → split-buyer, 2 units, $210,
  seller's cash $56, buyer's fee $0.56, completed. Its profile: seller's holding 1, buyer's holding 1,
  plan installments 6, buyer's installments 6; figures: installments moved $154, fees $0.56.
  Analytics: points in June and November only.

### Second independent review (M05–M07 working tree) — findings and what was done (2026-12-09)
1. **Two pending payout requests on one withdrawal could both pass** the "does it cover them" check
   (checked only when filed). It is now checked again when the request is carried out, with the
   withdrawal row locked. Test: two $20 commissions on a $30 withdrawal — the second is refused and
   stays approved.
2. **"Credited to it" could lose real wallet credits.** Proceeds go to the account that submitted the
   property; if the property is later linked to another developer / owner, the money showed in no
   register and credited − withdrawn no longer matched the wallet. "Credited to it" is now a wallet
   figure, like "Withdrawn" and "Wallet balance now": every sale proceeds credit to its wallet,
   test properties left out; the description says so in both languages. Local data: Demo Owner
   $85,294, Demo Developer $200 (unchanged).
3. **With test data shown, "units sold" opened a test buyer's purchases** the figure leaves out. The
   drill leaves them out whatever the toggle.
4. **A construction phase read "past its date" on its own due day** (a date compared with a
   timestamp). It now compares with today's date. Test: a phase due today reads "under way".
5. **A deal's buyer installments opened every part the buyer bought of the plan.** It now opens the
   plan that sale created (split from the plan, for the buyer and units, created in that sale). Test:
   two 3-unit parts of the same plan to the same buyer — each deal opens its own plan.
6. Smaller: the R-37 / R-39 commission PDFs keep "Not paid yet" (and R-39 the payout date); R-37
   "By status" adds "Not paid yet"; R-39 adds "Commissions by stage" (accrued → approved → paid with
   what remains, M06-C4); the project name in the phase / milestone lists reads in Arabic.

Mutation check: 8 mutants, all caught after one test change. The first run let one live: the buyer's
split chosen without the time condition. The test bought 3 then 2 units, so the unit count alone told
the plans apart. With two 3-unit parts it is caught, and so is the reversed ordering.

### Third independent pass (on the second-review fixes) — findings and what was done (2026-12-09)
Confirmed correct by the reviewer: the lock holds until the approval commits (`approve()` wraps
`execute` in `transaction.atomic()`), the sold drill, the phase date, the Arabic project name
fallback, the split-plan choice, the R-37 / R-39 columns and grouped section, and the PDF changes.
Fixed:
1. **An entry's test flag is written once.** A property made live after it sold keeps test-flagged
   entries; the figure counted them (by the property's flag now) but the list and R-51 / R-52 hid
   them. The credited drill now opens with test entries shown (the pin itself leaves out test
   properties), and the statement's ledger section reads the same way.
2. **A link to no developer / owner opened every entry recorded without a party.** It now opens
   nothing.
3. **The withdrawal cover check.** Counting a whole commission against the last withdrawal that
   finished it (FIFO keeps only the last) wrongly refused a valid payout. The check is now:
   - the selected commissions do not exceed the withdrawal's own amount;
   - all the broker's paid commissions do not exceed what its completed withdrawals paid out.

   It is checked when filed, and again when carried out with the broker locked. A withdrawal that
   is no longer completed is refused at that point. A withdrawal does not record which money it
   spent (commissions or other proceeds), so this is the tightest check the records allow.
   `settle_commissions_fifo` keeps a payout marked by hand fixed and reserves its money first (by
   design). A commission it matched itself goes back to "approved" only if it is really no longer
   covered.

Tests: a stale test flag; a link to no developer; a $20 commission finished across a $15 and a $25
withdrawal, after which a second $20 marked paid against the $25 one is accepted and a third is
refused; a withdrawal failed after the request. Mutation check: 7 mutants, all caught.

### Fourth independent pass (the payout check) — findings and what was done (2026-12-09)
Confirmed correct: the broker lock lasts until the approval commits; there is no lock-order
inversion with FIFO (which locks only commission rows); no existing path is now wrongly refused; the
Arabic messages match; the credited figure, its drill and the R-51 / R-52 ledger section select the
same entries; the drill's `include_test` reaches the list.
Fixed:
1. **The withdrawal's own limit did not count payouts already marked against it** (80 then 50 on a
   $100 withdrawal both passed). It now counts them: what is already marked by hand on that withdrawal
   plus the request must not exceed its amount. Matches FIFO made itself are not "marked" (no
   reference), so the earlier false refusal stays fixed.
2. **The broker's other commissions were not matched again after a payout was marked**, so a
   commission whose money the payout took kept showing as covered until the next movement. FIFO now
   runs right after, in the same transaction.
3. Also: the withdrawal is locked when re-read at execution. A payout recorded before payouts had to
   go through a withdrawal (a reference, no withdrawal) never left the wallet, so it is not counted
   against the broker's withdrawals.

Tests: a second $20 by hand on a $30 withdrawal is refused; marking a payout un-covers, at once, the
commission whose credit that withdrawal had spent; an older outside payout does not block the next.
Mutation check: 4 mutants, all caught.

### Fifth independent pass (marking commissions paid) — findings and what was done (2026-12-09)
Confirmed correct:
- FIFO never undoes or changes a payout marked by hand. It is fixed; its money is set aside from its
  withdrawal before the others are matched.
- FIFO matches leave the reference empty (the model default; only marking by hand writes it).
- The withdrawal is re-read under a lock, and "completed" is final.
- A failed check rolls everything back (savepoint).
- The Arabic messages match.

Fixed:
1. **Lock order.** Carrying out a request locked only the selected commissions (unordered), then FIFO
   locked all the broker's commissions in order. Two requests for one broker could deadlock. Now:
   - the broker is locked first;
   - then all its commissions, in the order FIFO takes them;
   - for both approving and marking paid.

   This rests on reading; a deadlock cannot be reproduced reliably in a unit test.
2. **A withdrawal could be marked as paying a commission that accrued after it.** Refused now ("accrued
   after withdrawal … was paid out"), in English and Arabic.
3. **A request whose commissions were deleted since** is refused instead of failing or paying the rest.

Tests:
- the date rule;
- deleted commissions;
- money FIFO already matched to one commission cannot pay another (the broker's withdrawals paid out
  $20 and $20 is paid);
- the earlier tests set up in time order (a commission accrues before the withdrawal that pays it).

Mutation check: 7 mutants on the payout checks, all caught.

### Sixth independent pass (lock order and the date rule) — findings and what was done (2026-12-09)
Confirmed correct:
- No lock-order cycle remains with FIFO, the on-commit FIFO runs, `credit_broker_share` or the
  withdrawal flows.
- A commission written at the same moment waits for the broker lock (inserting one takes a key-share
  lock on its broker row).
- Re-reading the selected rows after the locks is current (READ COMMITTED).
- Installment commissions, older rows and time zones are not wrongly refused.
- Both new Arabic messages match.

Fixed:
- **The date rule now compares with the time the withdrawal was requested.** The balance is debited
  then, and FIFO orders by that debit. It no longer uses the time it was completed. A withdrawal
  requested before a commission accrued, and completed after, cannot be marked as having paid it.
- Tested. The mutant (cutoff at completion) is caught.

Browser (AR): the brokers register shows referred investors, referred properties, commissions, "paid
out" and "not paid out yet", with totals.

Full suite after all of the above (2026-12-09): `apps.control apps.reports apps.installments
apps.secondary_market apps.investments apps.lp apps.transfers apps.certificates apps.broker
apps.wallets` — **747 tests, OK**. One earlier run failed once in
`installments.WaveDDefaultForfeitureTests` because the public BSC testnet RPC did not answer; that
test does not touch this code, passed alone, and passed in the full re-run. TypeScript check of
`src/control`: clean. Mutation checks across the six passes: every mutant caught.

---

### M08 — Liquidity providers & liquidity market (proposal p. 11; browser, AR, 2026-12-09)
Gap review against the proposal: 16 points. Each was checked against the code before fixing. All fixed.
1. **Separate from the secondary market (C5).** The M08-S1 dashboard carried the secondary trading value
   (K-19) and the primary purchases' settlement time (K-24). It now shows:
   - executed requests (K-22);
   - **pending requests (K-39, new)**;
   - **liquidity-market fees with the providers' share (K-40, new)**;
   - available liquidity (K-23);
   - committed liquidity, among the at-a-glance figures;
   - the status donut, which also gives units and fees;
   - a new monthly chart of the average time to execution.
2. **"Pending" was never written.** A provider's purchase completes a request in one step, so the
   Pending tab was always empty. The tabs now read:
   - **Incoming:** every request, newest first.
   - **Pending:** listed and still valid, waiting for a provider.
   - **Executed:** bought by a provider.
   - **Closed without a sale:** cancelled or expired.
   - **Open positions:** open positions only.

   Each is defined on the screen. K-39, the Pending tab and R-53's pending section use the same filter.
3. **Committed liquidity (C2).** It did not exist; the column of that key held the registered amount.
   Now there are three, each defined:
   - **registered:** what the provider stated at registration;
   - **available:** the balance in its account;
   - **committed:** the purchase price of the units it still holds.

   The same three appear in R-26 and R-44.
4. **Position value.** It was the purchase price, never updated. It is now the units at today's unit
   price for an open position, and what it sold for once sold, as the provider's own app shows it. A
   gain column was added.
5. **Fee share earned.** It summed only the liquidity-market requests. It now sums the provider's
   completed fee-share entries, so the share of the buyer's fee on secondary resales is counted too.
6. **One test-data rule.** Requests: a test seller, a test provider or a test property. Positions: a
   test provider or a test property. The providers register's figures leave out the same records their
   drill-downs leave out.
7. **Every register figure opens its records:**
   - committed, units and positions value → open positions;
   - paid for units and deals → executed requests;
   - fee share → fee-share entries;
   - balance → the entries counted in the balance.
8. **The source of each entry (C4, T)** — data-foundation change, `LPTransaction.source_type/source_id`,
   migrations lp 0012 (columns) + 0013 (backfill). Each entry now names what produced it:

   | Entry | Source |
   |---|---|
   | purchase, sale, profit, fee share | its LP-market or secondary deal |
   | top-up | its deposit |
   | rental return | its distribution |
   | withdrawal | itself |

   It is set where the entry is written. Older entries are linked from their notes only where certain:
   - the deal id in the note;
   - a profit entry written with its sale;
   - a top-up matched to the only deposit of that user, amount and minute.

   Anything else stays blank and is never guessed; locally the 3 seeded demo entries stay blank. The
   statement shows a "Source record" column that opens the deal, deposit or distribution, and a
   "Payment reference" column (bank reference or crypto transaction).
9. **The statement reconciles (C4).** The balance takes a withdrawal's money when it is requested; the
   statement counted only completed entries, so it disagreed whenever a withdrawal was open. The
   balances and "Account movements" now use the same rows: completed entries, plus a withdrawal holding
   the money (a failed one gave it back).
10. **What the provider sold (C3).** The profile and R-25 show four sections:
    - exit requests it bought;
    - sold on the liquidity market;
    - sold on the secondary market;
    - bought on the secondary market.

    Each shows the counterparty, price, value, fees, status and settlement transaction.
11. **Trace (T).** The request's profile shows:
    - the provider entries it produced;
    - the provider's position;
    - the provider's and the seller's holding of the property now;
    - the plan's installments for a plan part;
    - the wallet entries and chain transactions.

    A secondary deal's profile also shows the entries of a reselling provider.
12. **Market report (D).** The new R-53 "Liquidity market report" has four sections:
    - by status: requests, units, value, seller fees and providers' share;
    - executed, by provider, with hours to execution (one decimal);
    - pending;
    - all requests.
13. **Provider data (C1).** Added: business type, registration number, tax ID, business address and
    source of funds; the bank's country, currency, routing code and address, the intermediary SWIFT
    and the beneficiary address. Also chain wallets and transactions sections. The provider's own
    uploaded files (not the shared templates) are archived with its documents.
14. **Plan part value.** It now reads as units × price, as on the secondary market, with the cash and
    the installments taken over beside it.

Tests: `test_m08_review.py` (11 tests at this point); `test_backend_review.LPScreenTests` updated for the corrected
definitions (registered key; fee share from the entries). Mutation check: 14 mutants, all caught (two
first survived because of the test data, and the tests were tightened).

Browser (AR):
- the dashboard shows only liquidity-market figures;
- S5 shows the five tabs and their definitions;
- the provider profile shows all the new sections;
- the R-25 PDF prints the balances, each movement with its source deal, and the requests bought with
  their settlement transaction;
- the R-53 PDF prints by status, by provider and pending.

For the local provider `lpbuyer@example.com` the statement correctly notes that its entries do not add
up to its balance: the local balance was set directly, with no deposit entry.

### Independent review of M08 — findings and what was done (2026-12-09)
Confirmed correct:
- **Source links.** Every writer of a provider entry sets its source. Withdrawals and the demo seed are
  left blank by design. The backfill patterns match every note format in the history, and safe
  migrations are in place.
- **Statement.** The statement's balances and "Account movements" read the same rows.
- **Pending.** K-39, the Pending tab and R-53 use one filter.
- **Drill-downs.** The register figures agree with their drill-downs.
- **Links and columns.** Every source link resolves, and every report column exists.

Fixed:
1. **Older partial plan sales.** Before a part's fill had its own id in the note, a provider's entries
   were noted under the offer the part was taken from. The backfill now names the part completed at
   that moment (exactly one), or the offer itself when the offer is what completed then. Otherwise the
   entry stays blank.
2. **A provider's part of an installment plan.** Its purchase price is the cash paid, so the
   installments it took over read as profit. A new "Installments taken over" column (its share, pro
   rata to the units in the position) now counts in the gain. Committed liquidity says it counts the
   cash paid only.
3. **Fee share follows the test rule of the deal that produced it.** This applies to the figure and to
   the entries list, so the figure and its records agree.
4. **A request whose validity passed** but which the clean-up job had not closed yet appeared in no
   status tab. It now reads as "Closed without a sale" (a new `closed` filter), never as pending.
5. **The provider profile lists its user's bank accounts.**
6. **Arabic wording.** "السحب سجلٌّ قائم بذاته".

Kept as designed, and noted:
- A profile's or statement's sections show the party's records with test data included, as for the
  other parties (M05). The figures at the top of the profile are live-only.
- An uploaded provider file reads "pending review" until staff review it in the archive. That is what
  it is.
- An old-style withdrawal (from before the balance was taken at request) is dated at its request.

Tests: 5 more in `test_m08_review.py` (16 in all). Mutation check: 6 mutants, all caught.

Second independent review of these fixes. It confirmed:
- the two halves of a split position each keep their share of the installments taken over;
- the test rule matches each deal's own rule;
- the request tabs cover every request exactly once;
- the bank accounts on the profile are masked by role.

Two points were fixed:
1. **Backfill timing.** The old code wrote the entry before the transfer and set the part's
   completion time after it, possibly minutes later. The fills of one offer ran one at a time (the
   offer was locked). So the entry belongs to the first part (or the rest of the offer, sold whole) to
   complete at or after it, within the time one fill can take. A ±30 s window could pick the
   neighbouring part.
2. **Gain on sold plan units.** For units of a plan the provider sold on, the sale value is the cash
   only; the next buyer took over the installments still owed. No gain is stated there rather than a
   wrong one.

Also: a rental return from a test property is test data, and the column now reads "Gain / loss".
Tests: 2 more (18 in all with LPScreenTests). Mutation check: 5 mutants, all caught. Full run before
this round: 863 tests OK. Final full run on the final code (12 apps): **864 tests OK**. Browser check after
the last restart (AR): the provider profile lists its registered bank accounts; the Closed tab carries
the new definition. **M08 signed off.**

### M09 — Banks, payments & financial reconciliation (proposal p. 11; 2026-12-09)
Gap review against the proposal: an independent read-only survey, each point checked against the code
before fixing. Result: 4 of 16 items met, 11 partly, 1 not met. What was done:

1. **Client money vs revenue (C5).**
   - The client-money book reads what clients hold. A fee paid out of a wallet or a balance used to stay
     in client money while also being booked as revenue, so it was counted twice. This covered:
     - a purchase or installment paid from the wallet;
     - secondary and liquidity-market fees;
     - the instant-withdrawal fee;
     - transfer fees.

     It now leaves client money in a new line, "Fee taken from client money" (control 0014). A fee
     inside a direct card or crypto charge never entered client money, as before. Whether a fee came out
     of client money is re-decided when its payment arrives.
   - A purchase refunded to the wallet: the whole charge stays client money (no fee was earned).
   - R-27 now carries the liquidity providers' balances and their held withdrawals, as K-27 counts them.
2. **Money a gateway moved that the books missed (C3).**
   - Crypto paid short of a purchase: the purchase was cancelled and what arrived went back to the
     wallet, but it was never booked. It is now client money, dated by the wallet entry.
   - Cash a gateway refunded after the payment succeeded (a top-up's included) is now cash out
     ("Refunded by the gateway"), one entry per refund notification, dated by it, so a later refund
     never moves an earlier period:
     - Stripe: each `charge.refunded` adds what it reports above the largest amount reported before it
       (Stripe reports the cumulative refund), never above the charge;
     - NOWPayments: `refunded` returns the whole payment, booked once.

     Not booked, left as exceptions for finance: a dispute (the money is contested, not returned) and
     NOWPayments' `partially_refunded` (its notification does not state the amount refunded).
   - The shortfall returned to the wallet is booked from each wallet entry, in USD, on its own date.
3. **Crypto currency (C6).** Since the hosted invoice, the coin is chosen on NOWPayments' page. The
   payment never named it, so the coin read as USD at a rate of 1. The coin and the amount quoted are now
   taken from NOWPayments' signed notification, and with them:
   - the rate (price ÷ coin amount quoted) and its date;
   - the ledger's original currency and amount.

   This also applies to a payment that did not complete, and to history (nightly heal).
4. **Reconciliation results (C2, C3; S2, S3, S5).** Each operation shows one of five results:
   - **Difference:** an open exception on the record, or on a gateway notification for it.
   - **Matched to the bank statement.**
   - **Difference resolved.**
   - **Not reconciled yet:** a bank transfer not on any imported statement, or a request not executed.
   - **No difference.**

   Before, a payment refunded or disputed at the gateway read "No difference", and a bank payout never
   checked read the same. The result shows by default on payments, deposits and withdrawals, with a
   filter.
5. **False and missing differences (C3).**
   - A crypto shortfall within the accepted tolerance (it completes the purchase by design), and a top-up
     credited exactly what arrived, are no longer "amount differences".
   - A second (or third) charge for the same purchase is now its own difference, on that charge.
   - Differences raised on a gateway notification now name the payer and property, so a test account's
     reversal is test data. Their amount reads in USD (a NOWPayments notification reports the coin).
   - A completed bank payout with no execution time no longer stops the bank check (it read a field
     that does not exist).
6. **Discrepancies page (S8).** It now heads with the financial differences still found by the last
   check, as K-29 and R-33 count them, so the three agree. Operations, certificates and ownership checks
   are listed apart as "not financial".
7. **Account actually used (C1, T).**
   - When staff confirm a bank deposit or mark a withdrawal paid (a client's or a liquidity provider's),
     they can name the platform account the money went through. It is recorded with an audit row.
     Otherwise it keeps the one recorded, or takes the default for that direction; before, a withdrawal
     made before any default existed stayed blank forever.
   - A non-bank payout refuses an account.
   - Liquidity providers' withdrawals can now be marked paid or failed from the approvals screen (the
     backend supported it; the screen did not offer it).
   - In the withdrawal's row and profile, "Account used" opens the client's registered account and
     "Paid from" opens the platform account. The profile also lists the matched bank lines, each with its
     reference.
   - The deposit profile lists its bank lines.
   - The payment profile lists the exceptions on its notifications too.
8. **Bank reconciliation screen (S6).**
   - Manual matching covers all four kinds the engine supports:
     - a bank top-up;
     - a gateway payout, by the gateway's payout reference;
     - a client's withdrawal;
     - a liquidity provider's withdrawal.

     Candidates are searched by the date the money moved (credited or executed), not the request date.
   - A new tab, "Platform transfers missing from the statement", lists bank missing / no account. These
     were raised by the check but never shown.
9. **Deposits (S3, C2, C4).**
   - Columns: the currency paid in (the coin for crypto) and the payment reference (bank reference, or
     the gateway's for card and crypto), with method names in words.
   - The gateway payment link and the reconciliation result.
   - A second tab, "Allocated to buying units (from the wallet)", keeps top-ups apart from what was
     spent on units.
10. **Payments (S2).** The amount due and what actually arrived (USD, with a total) sit side by side.
    The currency reads in capitals. An installment for a test property is test data.
11. **Withdrawals (S4, S5).** A liquidity providers' tab on the pending and the executed screens. K-28
    now counts the providers' pending withdrawals too, shown as two parts.
12. **Gateway reconciliation (S7).**
    - The exceptions tab covers every gateway kind: unhandled notification and double charge added,
      only those still found.
    - "Repeated notifications" is explained: NOWPayments re-sending is normal; only the listed cases are
      differences.
13. **Downloads (D, C7).**
    - R-30: clients' and providers' withdrawals with the account sent to, the account paid from, the bank
      reference and the result.
    - R-31: a "missing from the statement" section.
    - R-32: payments with what arrived and their result, plus the open gateway differences, before the
      notifications.
    - R-33: as K-29.
    - R-35: by legal entity, country, original currency and operation type.
    - The client money screen links to them ("Download statements").

**Independent review, round 1** (a read-only reviewer, given the code and not this write-up). It found:
- **Installment charges counted as double charges (high).** A card installment also names the plan's
  purchase, so each one read as a second charge for it. Now only charges for the purchase itself are
  compared.
- **A Nova Sukuk purchase's fee was taken out of client money that never held it.** A part of a plan
  follows the purchase it was split from.
- **A later refund re-dated the earlier one.** Now one entry per refund, as above. NOWPayments' partial
  refund is no longer valued from a figure that is not the refund.
- **A card top-up refunded by Stripe stayed in client money.**
- **A lower fee did not reach the charge.** When a purchase's or installment's fee changes (a part of a
  plan sold on), its charge is now re-read at once, not only at night.
- **Smaller points:**
  - The reconciliation filter was declared twice.
  - A failed withdrawal or deposit read "Not reconciled yet"; it now reads "Nothing moved (failed)".
  - "Difference" now counts only what the last check still finds, as K-29 does.
  - The shortfall was filed under the coin with a USD amount; it is now USD.
  - The account is checked as active again when the checker approves; a closed one stops the
    settlement.
  - The audit's earlier value is read before settling.

All fixed and tested. A repeated refund notification is also guarded against, although it can never
add anything: Stripe repeats the same cumulative figure.

**Independent review, round 2** (a fresh reviewer, on the fixes). It confirmed all eight fixes and found:
- **An installment charge's entries and refund were booked to the first buyer** after the plan was
  taken over whole. The charge also names the plan's first purchase. The plan's current holder now
  comes first, in the books and in the Payments list.
- **A refunded purchase made its plan's installment charges fee-free** in client money.
- **A card or crypto purchase with no confirmed charge had its fee taken from client money.** That
  money never came in. A fee now leaves client money only for:
  - a wallet purchase;
  - a part of a plan whose original purchase was not a Sukuk.
- **Nits:**
  - A removed refund notification takes its entry with it.
  - A failed payment reads "Nothing moved (failed)". Crypto paid short and returned to the wallet does
    not: that money did move.

All fixed and tested.

Tests: `test_m09_review.py` (31).
- Full run, final: **895 OK** (12 apps).
- Type check clean.
- Browser:
  - Arabic: S3 (both tabs), S5, S6 (the new "missing from the statement" tab, and the match dialog's
    gateway-payout mode), S8 (financial vs other).
  - English: S9 (revenue $3.56 equals "Fee taken from client money" −$3.56; "Download statements")
    and S1.
- The local ledger was re-projected by the nightly heal (local DB only); its totals were unchanged by
  the review fixes.

Mutation checks:
- 23/23.
- 9/10: the one left is equivalent, as explained above.
- 8/8. `test_foundation2` and `test_review_fixes` were updated to the
corrected client-money definition: a withdrawal of 40 with a fee of 2 takes 40 out of client money.

Kept honest, open with the client:
- **Legal entity.** The platform's legal entity is a setting (`CONTROL_PLATFORM_ENTITY`), blank until
  the client gives it. Card and crypto money with no property reads under a blank entity until then.
- **Crypto payouts.** These are sent by hand. The platform records the reference, not the coin or the
  rate used.

### M10 — Client wallets (proposal p. 11; 2026-12-10)
Gap review against the proposal, each point checked against the code before fixing. Result: 2 of 11
items met (S1, S3), 9 partly. What was done:

1. **Wallet statement (S2, C1, D).** New report R-54 "Wallet statement" for any wallet. It covers any
   period, and the wallet page has a "Wallet statement" button. It shows:
   - opening balance, money in, money out and closing balance, from the wallet's posted entries;
   - what withdrawals held (reserved) at the period's opening and at its closing: requested by then
     and not paid out or failed by then;
   - what is available and reserved now;
   - every entry with the operation that created it, that operation's status, the property and the
     counterparty;
   - apart from the money, the units held now and the same units as the last on-chain check read
     them ("properties with a contract").

   It is in the wallet's own currency; the owner is masked for roles that see personal data masked,
   the currency is not. PDF, Excel and CSV in Arabic and English. The R-07 PDF also gains "Operation",
   "Property" and "Counterparty".
2. **Entries in words (C2).** Every operation the ledger writes has an English and Arabic name (refunds,
   auto-debits, estates, family releases included); the operation filter lists them, and any new one
   still appears. A currency filter was added.
3. **Per entry (C3, T).**
   - Operation status: the status of the record that created the entry (a withdrawal still pending, a
     transfer delivered, a distribution paid…). The entry's own status is a separate column.
   - Property: from the purchase, plan, deal, transfer or distribution. A unit gift with only a
     property code reads the property's name. A cash gift has none.
   - Counterparty: the buyer of a sale, the seller of a purchase, the other side of a gift, the
     investor whose purchase or installment paid a broker or owner. Never the owner themselves.
     An installment names whoever paid it: the wallet it was debited from, or the plan's holder only
     if they already held it when it was paid. Otherwise it is left blank: a plan handed over whole
     keeps no earlier holder.
   - The description is personal data (it can name people): masked where personal data is masked,
     and not searchable there.
   - A part of a plan sold on the secondary market had its entries on the offer (still listed), so
     they read "listed" and no counterparty. Control 0015 re-points them at the deal completed first
     within ten minutes: a part, or the offer itself once it completed (the same rule as lp 0013).
     Locally 2 entries were re-pointed.
4. **Blockchain address (C4).**
   - The wallets register links the blockchain address to its wallet record and has a currency column.
   - The wallet record lists its holdings, the record-vs-blockchain readings and the blockchain
     transactions next to its entries. The blockchain wallet record has the readings too.
   - The blockchain wallets' transaction count no longer counts off-chain records.
5. **Money apart from units, compared both ways (C5, S4).**
   - Each on-chain check now keeps what it read per wallet and property next to the record (control
     0016 `ChainBalanceRead`). A listed holding matches with either all its units or the unlocked
     ones.
   - New direction: a client wallet holding units on a contract with no holding in the records
     becomes an ownership difference, cleared once the units are gone.
   - Limits:
     - At most `CONTROL_ONCHAIN_REVERSE_MAX` reads a run (2,000); over that, each run starts where the
       last stopped, and the wallets not read keep their open differences.
     - Five failed reads in a row stop the scan (the RPC is down); the rest stay unchecked, never
       cleared.
     - The run names up to 50 read failures.
     - Readings of a contract no longer deployed are removed; nothing on either side keeps no row.
   - S4:
     - A "Units: record vs blockchain" tab.
     - Its tile compares the same wallets on both sides: blockchain units against the record's units.
       Its mark goes by rows, so two opposite differences never read as a match.
     - The page no longer counts test data in its run summary.
6. **Ledger check.** It adds up posted entries, as the statement does.

Locally the on-chain check was run read-only on BSC Testnet: 13 holdings read, all matching (17 units
on both sides).

**Independent review, round 1** (a read-only reviewer, given the code and not this write-up). It found:
- **Migration 0015 left an entry on the offer once the rest of the offer sold whole (high).** The entry
  then named the later buyer. Fixed as above.
- **An installment paid before a whole-plan handover named the new holder (high).** This affected
  broker and owner credits on that installment, and the payer's own entries. Fixed as above.
- **The entry lookups could not use an index (medium).** They now cast the entry's side to the linked
  record's UUID key. Every linked model has a UUID key, and all local links are UUIDs.
- **Wallets over the read budget lost their open differences (medium).** The same oldest wallets were
  also never read. Fixed with the rotation above.
- **A dead RPC was waited on read by read (medium).** Its error list also grew without limit. Fixed
  with the stop and the cap above.
- **Low:**
  - The tile's mark compared sums.
  - Old readings were kept.
  - Masking hid the currency.
  - A distribution credit had no operation status.
  - Reserved was given only "now".
- **Nits:**
  - The statement lists every entry status while its balances add up posted entries; the column now
    shows. Nothing writes another status today.
  - Money tiles assume USD; everything is USD.

All fixed and tested, except the USD nit, which is kept as is.

Tests: `test_m10_review.py` (20). `test_reporting` now expects R-54 in the library.
- Full run, final: **915 OK** (12 apps).
- Mutation checks: 12/12 on the first fixes, 13/13 on the review fixes. Each run had one survivor
  until the test was strengthened: a second wallet in the statement test, and a withdrawal requested
  at the period's first moment.
- Type check clean.
- Browser:
  - English: a wallet record with its four linked lists; the readings tab (2 = 2); the statement
    download dialog with its three sections; R-54 on screen (opening $0, in $6,161, out $1,201,
    closing $4,960 = available, $550 reserved now).
  - Arabic: S3 (operations in Arabic, operation status, property, counterparty); S4 (blockchain 17 =
    record 17, mark by rows); R-54 for November (reserved $0 at opening, $550 at closing).

Kept honest:
- A plan handed over whole keeps no earlier holder, so an installment paid by card before a handover
  names no counterparty.
- Arabic spells blockchain three ways across the app. This module's text uses "البلوكشين"; M11 made
  it the same across the Control Center.

### M11 — Smart contracts, digital ownership & certificates (proposal p. 12; 2026-12-10)
Gap review against the proposal, each point checked against the code before fixing. Result: 5 of 15
items met (S5, S6, C5, C6, C7), 10 partly. What was done:

1. **Contracts register (S1, C1).**
   - The register compared the units on the blockchain with the property's offering (50,000 here), so a
     contract not sold out always read as a difference. It now compares them with the units held in the
     record: every active holding, listed units included (on-chain they stay in the seller's wallet,
     only locked in the record). New columns "Units held" and "On-chain minus record"; the "Supply
     differs" filter uses them.
   - Version (1 for the first contract, +1 per earlier deployment it replaced) and the explorer link
     are shown by default; the audit report link is a column.
2. **Explorer links per network (C2).** Each row carries its own network: a testnet contract or
   transaction opens on testnet.bscscan.com and a mainnet one on bscscan.com, whatever network the
   platform runs on now. The record page uses the record's own network the same way.
3. **Blockchain transactions (S3, C3).** Operation and status filters read in words in both languages;
   the other wallet of a transfer is personal data (masked, and not searchable, for roles that see
   personal data masked). Migration control 0017 fills the units of older market-deal transfers
   from the deal they belong to, only when the deal completed within ten minutes of the transfer
   (locally 12 rows filled; the 2 June mints with no source stay empty).
4. **Holdings reconciliation (S4, C4).**
   - The on-chain check now also compares each contract's units with the units held in the record and
     raises an ownership difference on the contract itself. A difference is read again after a short
     wait (a purchase is minted a moment before its holding is saved) and flagged only if still there;
     one wait covers every contract that differed.
     A contract the RPC cannot read keeps its open difference.
   - S4 tabs: per wallet (record against blockchain), per contract, and "Paid after the contract was
     deployed, not issued on-chain". That list leaves out purchases made before the contract was
     deployed or on another network (they settle in the ledger by design; their units reach the chain
     by the holdings sync, checked per wallet and per contract). A contract with no deployment date
     lists them rather than hide them.
   - "Pending / failed purchases" keeps refunds apart (a refund marks the purchase failed).
   - The certificate check counts only the purchases it checks (refunded ones are not).
5. **Contract profile (S2).** Its blockchain transactions, holdings, readings per wallet, certificates,
   its own difference and every ownership difference on its property (contract and wallets).
6. **Trace (T).** Certificate → the purchase (or unit transfer) it certifies → the transaction that
   issued its units (a gift, family or estate certificate: the transfer's delivery to the holder; units
   bought on a market moved in the deal, shown under the holder's movements) → the holder's movements of
   that property → the holding now. A purchase shows its
   holding and the buyer's movements; a unit transfer shows its blockchain transactions.
7. **Reports (D).**
   - R-40 adds units held and the difference; its PDF prints held next to on-chain, not the offering.
   - R-41 has explicit columns; its PDF adds wallet, other wallet and linked record.
   - R-42 sections: open ownership differences; per contract; per wallet; open settlements pending or
     failed; paid after the contract, not issued; purchases pending or failed (refunds apart); runs.
   - Excel sheet names drop the characters Excel refuses (":" and others) and stay unique whatever the
     case. This also fixes R-44's Excel download (M03), which failed on its "Developers: approved, …"
     sections.
8. **Wording.** "Smart contract" as the record type; Arabic spells blockchain "البلوكشين" across the
   Control Center (backend and screens). The investor-facing PDFs (`apps/reports/doc_strings.py`) are
   left as they are.

Locally the on-chain check found a real difference: Marina Bay Tower's contract has 19 units issued
against 17 held. Every wallet reading matches; the 2 units are the two June mints with no source
record. The difference is open on the contract (CTR-2), as it should be. Three completed purchases
without a certificate (S6) are local test data created directly in the database, not by the platform's
purchase flow, which issues the certificate.

**Independent review, round 1** (a read-only reviewer, given the code and not this write-up). No high
findings. It confirmed that the units issued on a contract should equal the units held (no pre-mint;
supply changes only by mint and clawback; transfers, splits, handovers, family and estate moves only
move units). It found:
- **"Paid, not issued on-chain" listed purchases settled in the ledger by design (medium).** Bought
  before the contract was deployed, or the contract on another network. Fixed as above.
- **The record page ignored the record's network (medium).** Fixed as above.
- **Low:**
  - R-42 listed resolved settlement failures and differences; it now lists open ones.
  - Refunds counted as failed purchases.
  - The R-40 PDF still compared with the offering.
  - A purchase being minted while the check reads could raise a short-lived difference.
  - One cause can show as two differences (wallet and contract); K-36 now says so.
- **Nits:** the contract profile showed only its own difference (now also its property's); the
  description of listed units.

All fixed and tested.

**Independent review, round 2** (the round-one fixes):
- **A gift, family or estate certificate pointed its issuing transaction at the cost record the
  transfer writes (medium)**, and a market buyer's at its cost record; both showed 0. The transfer now
  comes first, on the holder's side; a market purchase shows its movements instead.
- **Low:** one wait per differing contract (now one for all); real waits in tests; the sheet-name loop
  could repeat a taken name (now counts up, case-blind, never ends on a quote).
- **Nit:** the property's differences include resolved ones; the title says so.

All fixed and tested.

Tests: `test_m11_review.py` (21). `test_backend_review` expects the contract as a second "not
checked" item when the RPC is down; `test_reporting` checks the shorter "Units held" header.
- Full run, final: **936 OK** (12 apps).
- Mutation checks: 12/12 on the first fixes, 9/9 and 1/1 (sheet names) on round one, 8/8 on round two.
  Each run had survivors until the tests were strengthened: a sold holding in the supply test, a second
  chain read that differs, refunds that are not as many as the failed purchases, and the exact sheet
  names (openpyxl renames duplicates on its own).
- Type check clean.
- Browser:
  - Arabic: S4 with its five tabs and the contract difference (CTR-2); the contract profile (offered
    50,000, held 17, on-chain 19, difference 2; 14 transactions, 6 holdings, 6 readings, 8
    certificates; the property's differences); explorer links on testnet.
  - English: S1 (units offered, held, on-chain, difference, version, explorer links on testnet); S5;
    a certificate traced to its purchase, the issuing transaction, the buyer's movements and the
    holding; a plan-part certificate with no issuing transaction (its units moved in the deal); R-42
    with its seven sections.
  - Files: R-40 to R-43 in PDF, Excel and CSV, English and Arabic (24 files).

### M12 — After-sales, requests & customer service (proposal p. 13; 2026-12-10)
Gap review against the proposal, each point checked against the code before fixing. Result: 2 of 13
items met (S6, C5), 11 partly. What was done:

1. **Installments & collection (S1, C1).**
   - New "Paid by" column: the wallet a paid installment was taken from, else the plan's holder when
     it was paid. It is blank for an unpaid installment and for one paid before the plan changed
     hands. "Investor" says it is the plan's holder now. Both are personal data.
   - New "Collected" tab (paid, latest first).
   - An installment's record opens its gateway payments, wallet entries and exceptions.
   - New R-60 "Installments collected": paid in the period by the day they were paid, not the due
     date, with who paid, the plan, property, amount and fee.
2. **Returns & distributions (S2).**
   - Cadence reads in words; filters by status, property and cadence.
   - The investors count leaves test accounts out (the column says so).
   - Payouts:
     - each has a reference and links to its distribution;
     - property filter and search;
     - test data is a test investor or a test property's distribution, as for distributions;
     - a payout's record opens the wallet entry that credited it.
3. **Transfers & gifts (S3).**
   - Asset and property filters.
   - New columns: recipient's name (personal), the recipient's deadline, why it was returned, and
     the plan, family account and estate claim it belongs to.
   - A cancelled, expired or failed transfer reads "— returned" (its units or amount went back).
   - Tabs: all, units, wallet amounts, waiting to go out, certificates issued.
   - A transfer's record adds its wallet entries and exceptions.
   - Test data: from or to a test account, or units of a test property.
4. **Family, beneficiaries & claims (S4).**
   - Claims:
     - who decided, the decision note and notes (personal);
     - the estate transfers it produced; search;
     - "Approved — estate distributed".
     - A claim's record opens the estate's transfers and the deceased holder's holdings,
       beneficiaries and certificates.
   - Beneficiaries show whether the holder's estate was claimed (submitted or approved; a rejected
     claim does not count).
   - Family accounts:
     - count their transfers; search;
     - a family account's record opens its transfers.
   - Beneficiaries and family accounts carry a reference that opens their record (found in the browser
     check: before, their records could not be reached from the list).
5. **Support requests (S5, C3).**
   - Register:
     - first-response hours: until now while there is no reply; blank when closed with no reply;
     - handling hours; priority, owner and "linked" filters;
     - tabs: open, without an owner, all.
   - Requests had no way to be worked from the Control Center (the backend action had no screen).
     A "Work" dialog now does it on the screen, the requests list and the request's record:
     - assign or remove the owner;
     - link the transaction by its reference;
     - unlink;
     - mark pending or resolved.
     Each is recorded in the audit trail; resolving stamps the close time and reopening clears it.
   - A request's record lists the requester's other requests.
6. **Exceptions (S6, C4, C5).**
   - A confirmed payment not linked to a purchase names its payer and property. That is the
     top-up's owner, the installment plan's holder or the buyer, by the same rule the payment
     record uses. Before, an installment payment named no one.
   - A transaction that failed to settle now also covers a gift, family or estate transfer that did
     not go out, as its own type, "Transfer not delivered" (control 0018). It is raised when the
     transfer is:
     - still scheduled a day past its delivery day;
     - still waiting a day past the recipient's deadline;
     - failed, with its reason.
     Before, only market deals stuck in pending were listed. Kept apart from those deals, it does not
     change the figures signed off in M09 and M11 (K-29, R-33, R-42, M11-S4). A failed transfer is
     final: once resolved it stays resolved. A late one that is still late comes back.
   - Overdue installments, unmatched withdrawals and ownership differences were already raised
     (M09–M11).
   - C5 was met: assign, start, note, resolve and dismiss, each audited, with the action taken and
     the result on the exception's record.
7. **Trace (T).** Unlinked-payment exception → the payment → its purchase and investor → the owner,
   the action taken and the result.
8. **Reports (D).** New category "After-sales & requests":
   - R-55 Exceptions by status (open now; detected in the period, with the action taken and the
     result in the PDF too);
   - R-56 Requests & support (open now; opened in the period);
   - R-57 Transfers & gifts (units; wallet amounts; waiting to go out);
   - R-58 Distributions & payouts (distributions paid; payouts);
   - R-59 Family, beneficiaries & inheritance;
   - R-60 Installments collected.

**Independent review, round 1** (a read-only reviewer, given the code and not this write-up).
No data leaks; every new link really filters its list (each checked against a random id, 0 of N).
It found:
- `test_reporting` still expected 9 report categories (high, a missed test).
- First-response hours kept growing on a request closed with no reply (medium).
- "Failed to settle" left transfers that did not go out unlisted (medium).
- No download of installments collected in a period (medium).
- Low:
  - payouts of a test property's distribution, and transfers to a test account, counted as live;
  - a rejected claim marked the estate "claimed";
  - the unlinked-payment party repeated the payment record's rule instead of using it;
  - R-55's PDF left out the action taken.
- Nits:
  - R-58 "paid" without a status filter;
  - a request's owner could not be removed.

All fixed and tested.

**Independent review, round 2** (the round-one fixes):
- **Medium:**
  - Stuck transfers were filed with the stuck market deals. That counted them in K-29, R-33, R-42
    and the M11-S4 tab. They now have their own type.
  - A failed transfer's exception reopened every night after it was resolved. It now stays resolved.
- **Low:** its Arabic text kept English words ("failed:", "delivered on", "scheduled", "waiting").
- **Minor:** a transfer to a test account was live in the exceptions only; a moved comment.

All fixed and tested.

Tests: `test_m12_review.py` (20). `test_reporting` expects R-01 to R-60 and 10 categories.
- Full run, final: **956 OK** (12 apps).
- Mutation checks: 16/16 on the first fixes, 8/8 on round one, 7/7 on round two.
- Type check clean.
- Browser:
  - Arabic:
    - S1 "Collected" with "Paid by", and an installment's record (its 2 wallet entries);
    - S2 distributions, payouts and rent against distributed;
    - S3 with its five tabs and "Cancelled — returned", and a transfer's record (2 wallet entries);
    - S4 and a beneficiary's record (opened from its new reference);
    - S6 and the trace below.
  - English: S5 and the "Work" dialog. TKT-0001 was assigned to qa-admin; the toast said "recorded
    in the audit trail"; the request left "Without an owner" and stayed in "Open".
  - Trace (T), on a QA case: exception EXC-080BDBDBF273 → payment PAY-585B13142C9A → its purchase
    INV-44068580E949 and investor qa-investor@example.test → assigned to qa-admin → action and result
    written → resolved, with the time and who resolved it, and 2 audit entries.
  - Files: R-55 to R-60 in PDF, Excel and CSV, English and Arabic (36 files). R-60 lists by the day
    paid (1 row in October including test data).

### M13 — Reports centre (proposal p. 13; 2026-12-13)
Gap review against the proposal (code survey + a browser trace). Result before fixes: S1–S5, C1, C2,
C6 and D met; C3, C4, C5 and the trace T partly. What was done:

1. **The scheduler is not on the server (C3, C6, T).** /etc/cron.d on the VPS has backup,
   installments, lp-exit, reconcile and transfers only — `run_control_jobs` was never installed, so
   no schedule would fire and a job whose thread died would never be picked up. New
   `deploy/backend/capimax-control-jobs` (every minute, flock, the same systemd-run pattern) and a
   deploy note in BACKEND_REVIEW.md. Installed on "ارفع" only.
2. **Every file states what it holds (C5).**
   - A saved builder template wrote "Filters: None" and "Live data only" over a filtered file with
     test data: its own filters, search and test-data choice are now in the header.
   - Report filter values read as labels ("Status = Paid", not "paid").
   - KPI reports (R-48/R-49, CSV/Excel/PDF) and dashboard files carry filters, data, currencies and
     the extraction date in UTC like every other file.
   - A drill-down file names its chart bar and data-quality check; selected rows say "only those
     that also match the filters" when filters are on.
3. **Scheduled reports are never silent (C3).**
   - A report that could not be prepared e-mails its recipient (also after the worker stopped three
     times), pointing to their downloads, where the reason shows in one plain line (translated).
   - A schedule paused because its owner lost access e-mails the general managers and the owner and
     is in the audit log.
   - The ready e-mail is sent once, by the run whose result is kept (hooks after compare-and-set).
4. **Current positions vs a period (T).** R-18 (and builder templates over sources with no date)
   reads the position when it runs: the e-mail says "position as of …" and the schedule card "The
   position when it runs" — no longer "for 1–30 Nov" over a file that says otherwise. KPI reports keep
   their period.
5. **Month-end close is its own timetable.** It was a copy of "Monthly": it now runs at 00:00 UTC on
   the 1st, right as the month closes (monthly stays 07:00). The dialog no longer says "07:00 (your
   time)".
6. **A report narrowed to one person** (scope "party") is refused to roles that do not see personal
   data — run, export, approve, schedule (as creator or recipient) — and someone else's search or
   chosen person shows as "•••" to them.
7. **Selected rows / columns of a library report (C4).** Each table section has "Pick rows or
   columns": the same records in the list (same filters, columns, sort), where rows and columns are
   picked and exported, off-page rows included. Over 5,000 selected rows is refused, not cut silently.
8. **Downloads centre.** A superuser saw everyone's files without the owner column: own files unless
   "All staff", which shows who requested each one.
9. **Approving a saved template** froze platform-wide figures under the template's name (its scope was
   dropped); it now freezes the template's own scope and filters, and a private template of someone
   else cannot be approved.
10. `validate_library()` returns no problems (R-25/R-54 sort by their column key).

Decided, not changed: deleting a shared template removes others' schedules on it (the Templates page
warns); old files stay in the downloads centre (no expiry yet).
Deploy note: a month-end schedule saved before this change runs once more at 07:00, then at 00:00.

**Independent review, round 1** (12 findings; 11 fixed, 1 a deploy note):
- KPI reports were called "position as of" on the card and e-mail (they report on their period);
  builder templates over a source with no date said "for 1–30 Nov" over a file saying "As of" — one
  rule now decides it (`template_now_only`).
- A builder template's search (which can be a person) reached roles that do not see people;
  approving a saved template dropped its scope (platform-wide figures under its name) and a private
  template of someone else could be approved; person-narrowed templates could be scheduled by or to
  roles that cannot run them.
- New messages had no Arabic and a failed job's reason kept its class name (so it was never
  translated); failure / pause e-mails pointed to pages the reader cannot open; "set up by —".
- Drill-down files did not name their chart bar or data-quality check; a stuck job could be failed
  after its run had finished it; dashboard files' extraction time had no UTC.
**Independent review, round 2** (8 findings; 7 fixed, 1 informational):
- Someone else's search still came back in a template run and in the export job's parameters; the
  "•••" stand-in was then searched for in the builder preview (screen ≠ file) and could be saved.
  Now it is left out with a flag: the builder previews through the template itself and says so, and
  the "Pick rows or columns" link is not offered for such a section.
- An approver's extra options replaced the template's scope and filters; they now narrow it key by
  key. A chart bar reads as on screen ("2026-11-01", "(none)", "a hidden column", Arabic units).
  Any class name is dropped from a failure reason and an empty one reads "The file could not be
  prepared." Moving a schedule to a person-narrowed template checks the people already on it. The
  e-mail's "position as of" is the file's own time.
- Informational, unchanged: a statement template's subject id is shown as before (masked roles may run
  statements with masked labels).
Two older tests now read the labels: "Channel = Crypto" (was "crypto") and the dashboard scope on the
"Filters" line (was "Scope").

Tests: `test_m13_review.py` (30).
- Full run, final: **986 OK** (12 apps).
- Mutation checks: 20/20 on the first fixes, 17/17 on round one, 14/14 on round two.
- Type check clean.
- Browser (English and Arabic):
  - S5: own files only, then "All staff" with the owner column.
  - S4: R-18 card "The position when it runs" / "الموقف وقت التشغيل"; switched to "Month-end
    close" → next run 01 Jan 2027 00:00 UTC; "Send now" → one file per recipient, e-mails
    "— الموقف في 2026-12-13 13:49 UTC —" to qa-admin and qa-finance.
  - S1: R-18 "Pick rows or columns" → the same 2 overdue installments ($89.83), one row selected →
    CSV with that one row, "Selected rows: 1".
  - S2: as dd-qa (external due diligence) on a shared template with a search: notice shown, search
    hidden, preview 0 = file 0 rows ("Search: •••"); as the general manager the same template
    searches "split-buyer", 6 rows.
- Trace (T): "QA M13-T month-end arrears" (R-18, shared) → monthly, then month-end close, Excel,
  Arabic → sent to qa-admin and qa-finance (finance role) → each e-mailed when ready, each file
  built with their own access, only their own downloadable.

### M14 — Data quality & history (proposal p. 14; 2026-12-14)
Gap review against the proposal (code survey, three dictionary writers, a browser trace). Before fixes:
S1–S4 present; C1, C2, C3, C5 and the trace T partly; C4 and D mostly. What was done:

1. **Data dictionary (S1, C1, D).** Every field of every list now has its meaning, source and calculation
   in both languages (`dictionary_text/`, checked against each column's real query); the page opens on
   meaning, source, calculation, update and owning team in the reader's language, so a download carries
   them. A staff-edited KPI definition, once approved, is what the KPI screens, dashboards, funding
   packs, report files and approved copies print (`kpis.edited_texts` / `kpis.shown`); a system change
   to a definition withdraws its approval and is audited. The approver's e-mail follows the reader's
   access to personal data on the list and on a single entry.
2. **Data quality (S2, C2, D).** Each check is measured over its own records (the same set its "open the
   records" link shows); a check with nothing to read is "not measurable yet", never a pass. New checks:
   broker licence, provider payout method, developer/owner country, installments paid without a date,
   deals without settlement, paid commissions not linked, duplicate provider / company registrations.
   Each check names the reports a correction changes (with links) and how to correct it. Runs are
   recorded daily and on demand (control 0019); the page compares with the last recorded run and has the
   run history (`quality_results`, live runs only unless test data is asked for). Download menu with the
   impact and previous-run columns.
3. **True zero vs unavailable (C3).** Wallet balances, holdings, held-for-withdrawal amounts and K-05:
   - a rebuilt month end cannot know holdings or what was held for withdrawals → "unavailable — not
     zero", never 0;
   - K-05 (active investors) for a period whose end has no closing snapshot holding units → "unavailable"
     with its reason on the card, in files and in approved copies (was: the traders alone);
   - an approved figure that cannot be computed today reads "Unavailable today — not a change" (was
     "Changed — record the correction"), and the period is then neither "matching" nor "differing".
4. **Past reference dates (C4).** The close of a day is the first scheduled run after midnight; a run taken
   late says so; a manual reading never stops the daily run; every missing month end is rebuilt from the
   dated records (`control_backfill`); a run on the 1st taken after noon is a reading, not a month end
   (it is neither offered as one nor named "close of"). A file exported from a snapshot names its close
   ("Snapshot of: close of 2026-11-30 (rebuilt)"), not the snapshot id.
5. **Approved copies and corrections (C5, T).** Each approved figure keeps its basis (the period's
   figure or the position at approval) and the definition it had: a position that moved, or a definition
   that changed, is never shown as a correction; approving an unfinished period is labelled interim; a
   recorded correction turns "changed" into "corrected"; a position cannot be recorded as a correction;
   the kept PDF has its own fingerprint.
6. **Figures and labels found while writing the dictionary.**
   - The payer of an installment charge is whoever held the plan when it was charged — blank when the plan
     changed hands after it, including a whole plan sold on the secondary market (that sale does not date
     the hand-over; see platform notes).
   - Family accounts' transferred total is read from delivered transfers and withdrawals that did not fail
     (the stored total is overwritten by another path — platform note).
   - Liquidity providers' money in / out counts only what reached their balance.
   - Projects count their live properties; snapshot rows count live rows like the totals.
   - A reopened exception no longer keeps who resolved it.
   - An unmatched bank line in another currency is converted to dollars at the rate kept for its day,
     blank when none is kept (was the foreign figure in a dollar column).
   - The estate claim's "Death certificate no." was the beneficiary certificate number: relabelled, and it
     is personal data, not an identity document.
   - Every coded value in every list reads in both languages (purchase channels name Nova Sukuk and
     Pronova and drop "bank", networks, wallet types, audit actors "النظام", job kinds, document types,
     account status …); a test enforces it over all lists.
   - Signing in on the platform records the last sign-in (and its audit line).

Decided, not changed: approved copies are kept as PDF only (an Excel copy is not in the proposal);
the investors' bank account "verified" flag is never set by the platform — the dictionary says so.

**Independent review, round 1** (5 findings + 1 minor, all fixed): the whole-plan sale payer; approved
dashboard copies did not keep why a figure is blank; a late run on the 1st was offered as a month end and
named "close of"; the approver's e-mail on a single dictionary entry; quality history mixed runs with test
data; the downloads centre had no label for the quality job (and still listed the removed approved-report
job).
**Independent review, round 2** (1 gap + 3 low, all fixed): "unavailable today" only when the figure says
why (a total emptied by a refund or a chart bar gone stays "changed", with its correction button); "Open"
on a late reading opened another snapshot — it now opens its own records; a developer or owner pinned in a
file header was named by its contact person when it had no company name — now the company, else its
reference (screen chip and file alike); the dictionary entry's reader access is required, not optional.
Found in the browser: the snapshot records list identified each row by its account, so a person's balance
and holding rows shared one key (React warning) and selecting one row selected and exported both — rows
now keep their own id and still open the account (`open_field`); the corrections list likewise.

Tests: `test_m14_review.py` (46).
- Mutation checks: 12/12 on the first fixes, 23/23 on the dictionary-review fixes, 5/5 on the
  unavailable status and the bank-line conversion, 9/9 on review round 1, 2/2 on round 2, 1/1 on the
  row identity.
- Type check clean. Full run, final: **1096 OK** (13 apps, apps.core included).
- Browser (Arabic and English): dictionary columns in each language ("مصدر بيانات", التعريف، المصدر، طريقة
  الحساب، الفريق المسؤول); quality page (36%, 18 checks to treat, 231 records, "not measurable — not a
  pass", reports each correction changes); as-of 30 Nov 2026 (rebuilt month end: wallet balances $210K,
  "held for withdrawals: unavailable", holdings "unavailable — not zero", arrears $0.00 as a true zero);
  K-05 for 1–15 Jun 2026 "غير متاح" with its reason; approved R-48 detail (figures as approved vs today,
  positions "not comparable").
- Trace (T): approved R-48 (Dec 2026) → figures as they were at approval → K-05 today "Unavailable
  today — not a change" / «غير متاح اليوم — وليس تغييراً» with "1 figure(s) cannot be computed today — not
  compared", positions apart, corrections log.
- Late reading (13 Dec 2026 14:00 UTC, created locally): listed "Reading on 13 Dec 2026, not a close
  (taken late)"; "Open its records" → its 31 records, chip "Snapshot of 2026-12-13 (reading at 14:00, not
  a close)"; a row opens the investor profile.
- Local: `control_backfill` rebuilt 6 month ends (30 Jun – 30 Nov 2026) and refilled the ledger
  projections; no other counts changed.

### M15 — Permissions, audit & approvals (proposal p. 14; 2026-12-14)
Gap review against the proposal (a read-only code survey of every permission path, the Django admin and
private files, plus a browser pass of S1–S5). Before fixes: S1–S5 present and the maker–checker flow
sound; C1–C5 partly. What was done:

1. **What each role may open (C1).** A list can now require a level (`Dataset.requires`): the audit trail
   and the access log need figures in view — customer service and an external due-diligence party no
   longer open them on any path (list, screen, record page, a record's history section, file, R-46/R-47 in
   the library, run or file). The approvals list classifies its columns: the description, requester,
   reason, decider and note are personal data; a description that can carry an amount needs figures too
   (on the list and on the queue).
2. **The matrix says what is enforced (C1).** Acting and approving are full or none; a file is full,
   masked or refused (export "view" always built the full file). The matrix offers only those levels and
   the server refuses any other; migration control 0020 reads stored roles that way (operations and the
   auditor export in full, as before — nothing anyone can do changes). The general manager counts the
   superusers who act as it (was "0 staff"), and a superuser shows as general manager whatever role row
   they hold.
3. **Bank data and identity documents (C2).** In the platform's own back office (Django admin):
   - a liquidity provider's payout account follows the staff member's Control Center bank level (full →
     editable, view → read-only, masked/none → not shown, not searchable) and each opening is in the
     Control Center access log;
   - a withdrawal's full beneficiary details need the bank level as well as the admin permission, and are
     in the access log;
   - private folders not yet covered (broker leads, certificates, deliverables, submissions, sukuk
     certificates) need a role that sees personal data — never a staff account with no role.
4. **Audit (C3).** The values before and after are shown on every audit row ("Changes" no longer hidden),
   read as "field: before → after" in the reader's language — field names from `field_names.py`, coded
   values by their labels, dates as dates, a linked record by its name ("Role: Auditor → Finance", never
   two ids); files read the same. A staff role assignment is described by the person and the role. Group
   and permission changes on an account (many-to-many, never in a save) are audited with before and after.
5. **Access log (C4).** Admin views of bank details are written to it; its "Detail" column reads in words.
6. **Independent approval (C5).**
   - A checker who cannot see figures cannot approve a money request (the queue does not offer it).
   - "New request" shows only to roles the server lets file (full edit and figures).
   - A balance adjustment's result keeps the balance before and after **at execution** (the request keeps
     them at filing too).
   - A dictionary definition is approved by someone other than whoever last changed it (control 0021 adds
     who changed it; bulk approval leaves those for a colleague and says how many), and a funding pack by
     someone other than who prepared it.
   - In the admin, only a superuser grants superuser, staff status, groups or permissions (a superuser
     approves anything as general manager); family transactions and a member's returns share are
     read-only there (changing them by hand moved money with no second approval).
   - The operations under maker–checker: manual settlement, balance adjustment, distribution, commission
     approval, and from the admin withdrawals, bank deposits, estate claims, provider withdrawals and
     transfer cancellations. Anything else the client wants under it is the client's call (open).
7. **Menu by role (RL).** A screen the role cannot open is not in its menu (figures screens for roles
   without figures, the audit and access logs), a module with nothing left is not listed, and a role
   without figures lands on unified search instead of a dashboard that refuses it. Arabic labels added on
   the approvals page (provider balance, returned to, beneficiaries, transfer statuses).

Decided, not changed: role edits and staff role assignments stay with the general manager alone (no second
approval — not in the proposal's list); `CONTROL_MAKER_CHECKER` is a code setting that is on unless a
settings file turns it off (no staff member can).

**Independent review, round 1** (2 medium + 4 low, all fixed):
- a pack edited (title, notes for the funder) or rebuilt by a colleague could be approved by that colleague:
  whoever last writes or rebuilds a pack is now its preparer;
- in the admin, a staff member allowed to change users could set a superuser's password or e-mail (the
  login) and sign in as the general manager, and one allowed to change groups could give their own group
  any permission: a superuser's account is changed by a superuser only, groups are managed by a superuser
  only, and a group's permissions are audited;
- searching the approvals list for an amount found the requests whose description holds it, for roles
  that do not see figures (a search path can now need other categories too);
- a change kept as [before, after] (dictionary edits and approvals, bank matching, report corrections) read
  as raw JSON: those writers now keep before/after, and older rows read the same way on screen and in files;
- an approved copy of the audit-trail report was listed and opened by roles that cannot open the trail
  (now refused, and its figures are not recomputed for them); the exact search is guarded the same way
  (an audit entry's number is not resolved by it today);
- a role reading the trail but exporting masked got a file with no rows: refused with a reason.

Tests: `test_m15_review.py` (18) + updated `test_m14_review` (diffs as before/after), `test_funding`, `test_backend_review`, `test_datasets`,
`wallets/tests_beneficiary`.
- Mutation checks: 38/43 killed on the first pass; the 5 survivors: two equivalent (the approvals
  requester is already classified as personal data in the central list `SENSITIVE_COLUMNS` — confirmed by
  running the list with the column's own category removed; the seeded auditor export level is corrected
  by migration 0020), two redundant layers of the admin bank hiding (killed together), and the stored
  assignment description (assertion added, killed). Second pass 6/6; review fixes 15/15 (two after
  added assertions); team and field names 3/3.
- Type check clean. Full run (14 apps, apps.family added): **1133 OK**; after the team and field names,
  apps.control + core + wallets + lp + family again: **708 OK**.
- Browser (Arabic and English):
  - matrix: "General manager 3 staff"; approve offers Full / Hidden, export Full / Masked / Hidden, bank
    all four.
  - customer service (local `qa-cs@example.test`): lands on unified search; no dashboards, reports, packs,
    audit or access log in the menu; the audit log by URL says "This list is not available for your role";
    no "New request".
  - audit log (297 records) and access log (173) in Arabic: «الحالة: قيد الانتظار ← معتمد»،
    «الرصيد الحالي: 4960.00 ← 4965.00»، «الدور: خدمة العملاء».
- Trace (T): qa-admin files APR-F59FCA1C5BBF, a $5 credit to qa-investor ($4,960.00 → $4,965.00) →
  "waits for a second staff member" → qa-finance approves from the Arabic screen → history: filed by
  qa-admin, decided by qa-finance → result: balance before $4,960.00 and after $4,965.00 at execution,
  ledger entry ENT-273734DFE834 → the audit trail holds the request, the approval and the balance change.
- Download (D): the audit log (297 rows) and the access log (173 rows) built as CSV by finance in Arabic:
  header (report, period, filters, live data, extraction time UTC, extracted by and role), the changes and
  details in words.

### M16 — Funding & acquisition pack (proposal p. 15; 2026-12-14)
Gap review against the proposal: the four screens (builder, internal version, external version, approved
register) were present, the files were built in the background and the external version held no
identities. The gaps were in what the files said and in one missing download. What was done:

1. **A figure that cannot be computed says so (C1, C4).** In the PDF a KPI with no value for a stated
   reason (e.g. K-05 for a quarter with no closing snapshot) reads "Unavailable †", with "† K-05: reason"
   under its section, never a dash that reads like "nothing"; one note explains the dash (nothing to
   average or compare — a true zero is printed as 0). In Excel such a value reads "Unavailable — reason".
2. **Definitions print whole and are kept (C4).** The definitions and sources table no longer cuts a
   definition after two lines (K-05's ran to "For a peri…"). The pack stores each KPI's definition,
   source, method and refresh as they were when its figures were computed; its PDF, Excel and screen
   print those, so an approved pack keeps the meaning its figures had even if the dictionary changes.
3. **The statement of data still being completed (C4).** A check with nothing to read is "not measurable
   yet (nothing to check)", not "no data yet"; the others read "X of Y".
4. **The index of supporting documents (C4).** The internal version lists the archived documents by type
   and archive status in words in both languages (was "broker license / archived"); the external version
   keeps the total only.
5. **Readable figures (C1, C2).** The change against the previous period is signed ("+12.5%",
   "-100.0%"); the funnel is titled "investors registered in the period" (it is a cohort, unlike K-01,
   which is cumulative); in Excel the KPI values are numbers that add up, with the unit in words (USD,
   Count, Days…); sheet names are cut at a word and drop a trailing "(as of …)" (was "Arrears ageing (as
   of 2026-12-1").
6. **Arabic files (C4, D).** A date inside an Arabic sentence is spelled out ("30 سبتمبر 2026"): the
   layout re-ordered an ISO date (2026-12-14 printed as 14-12-2026). The build time in the summary, the
   "as of" headings and the Excel summary are spelled out the same way.
7. **PDF engine (shared with investor documents).** A summary value too long for its box wraps to a
   second line instead of being cut ("identities redacted"); a long e-mail or reference in a table
   shrinks, and an e-mail still too long breaks at the "@", never cut with "…".
8. **Both Excel files can be downloaded (D, S3).** The screen offered only the internal tables; the
   external (aggregated) workbook, which the server already built and served, had no button, so an
   external reviewer could not download any supporting tables. The register and the pack page now offer
   "External tables (Excel)" next to the external PDF, and "Internal tables (Excel)" to roles that see
   the internal version. The builder and the approval dialog say four files (was "three").
9. **The preparation date (C6).** The register and the pack page date a pack by its last build (with who
   built it), not by when the record was first created; a rebuilt pack shows when its current figures
   were computed.
10. **Staff names follow the reader's level (C5, M15).** Who prepared and who approved a pack, and the
    requester of its last build job, are shown at the reader's level for people (as an approval
    request's maker and checker): the external reviewer reads the external version without staff
    e-mails, as the external PDF already did.

**Independent review, round 1** (1 medium + 1 low-medium + 5 low, all fixed):
- an approved pack's PDFs still read "Status: Draft" and named no approver (the files were built before
  approval and never touched again). The build now keeps, with the pack, the supporting tables exactly as
  printed, the document references and who built it; approval prints both PDFs again from those stored
  figures and tables — nothing recomputed, the same references — marked "Approved" with the date (and the
  approver in the internal version only), adds the same to both workbooks' summary, and removes the draft
  files. A pack built before this change is asked to be rebuilt first. A draft reads "Draft — not
  approved yet". The register's title and the files now match after a title edit;
- the PDF engine: a single word too wide for a summary box (a long "Extracted by" e-mail on any Control
  Center PDF) ran into the next box after the summary wrap — every wrapped line is clipped to its box;
- a definition printed whole could in theory run past a page: capped at 14 lines (sources 6), far above
  the longest definition today;
- the pack's API gave a role on the external version the archived documents by type (counts only), which
  its PDF and screen give as a total: the external version now gets the total only;
- a KPI the reader's role may not see printed as a blank or "—": it reads "Not shown in this version" in
  the PDF and in Excel;
- the stored definitions were not shown on screen if today's dictionary entry had not loaded;
- a sheet name lost everything after any " (" (e.g. "Sales (USD) by …" → "Sales"): only a trailing
  bracket is dropped; "-0.0%" reads "0.0%".

Tests: `test_m16_review.py` (10) + `test_funding` (the staff e-mails at the reader's level).
- Mutation checks: 18/18 killed on the fixes, 12/12 on the review fixes.
- Type check clean. Full run (14 apps) before the review fixes: **1140 OK**; after: **1143 OK**.
- Browser (Arabic and English):
  - S1 builder: refused to the external due-diligence role ("needs full access to the figures and
    export"); in English as finance, "Prepare pack" for last quarter → the pack page while it builds, then
    its figures, with four downloads;
  - S2 internal version (finance, general manager): KPI cards with comparison, "Unavailable" K-05 with its
    reason, funnel "investors registered in the period", reconciliation, completion checks ("not
    measurable yet" / "X / Y"), archived documents in words («رخصة الوسيط — محفوظ لدى كابيماكس»);
  - S3 external version (local `dd-qa@example.test`, external due diligence): only "External PDF" and
    "External tables (Excel)", no investor, document or staff e-mail on the page;
  - S4 register (`?status=approved`): "Prepared 14 Dec 2026 14:24 UTC · qa-finance · Approved 14 Dec 2026
    14:26 UTC · qa-admin"; the preparer is told a different staff member approves.
- Trace (T): the Q3 2026 pack → K-01 "Registered investors" 8 (vs 8) → its definition (definition, source
  M02, method, refresh, last computed) → "Open records" → the investors list, 8 records.
- Download (D): read from the files on the server side (no browser download): internal PDF 8 pages,
  external PDF 7 pages (no "@", no document types); internal workbook 11 sheets (incl. top 20 investors
  and referral channels), external 9 sheets; Arabic sheet names whole; the approved pack's PDFs and
  workbooks read «الحالة: معتمدة» and «تاريخ الاعتماد: 14 ديسمبر 2026، 15:30 UTC · qa-admin…» (the
  external without the name).

### M01 — Executive management dashboard (proposal p. 6; 2026-12-14)
Gap review against the proposal: the eight screens (summary, sales & collection, installments & arrears,
liquidity & trading, revenue, investor journey, geography, concentration) were present with their KPIs,
charts, "Open records", definitions, export and approval. The gaps were in what the summary held, the
comparison, one view by residence, Arabic names on one chart and what the screen's files printed. What
was done:

1. **The summary holds every C1/C2 figure (S1, C1, C2).** Next to the counts of properties and parties,
   primary sales, collection, secondary trades, revenue and overdue installments, the summary now shows
   the value of contracted properties (K-11), the offering value (K-12) and the outstanding installments
   (K-14) — before, they were only on the sales and installments screens.
2. **Any period compared with any other (C3).** The comparison offered the previous period, the same
   period last year or none; it now also offers "Another period…" with its own dates (kept while moving
   between screens). The screen's PDF / Excel / CSV compared with the previous period whatever the screen
   showed: the export now carries the comparison the screen used, names it in the file header ("Compared
   with: 1–30 November 2026" or "No comparison") and heads its column "Compared period" when it is not
   the previous one.
3. **Sales by investor residence (C3).** The geography screen had sales by property country and
   investors by residence; it now also has primary sales by investor residence, beside sales by property
   country — two separate views as the proposal asks (an investor without a residence country reads
   "(none)", never a guessed country).
4. **Property names in Arabic (S2).** "Offering progress by property" printed the English names in the
   Arabic screen; the properties list's name column now reads in the reader's language in every chart
   grouped by it.
5. **The screen's PDF (D).** The indicator table made the code column the wide one and cut the names
   ("المستثمرون النشطون في ا…"); the name column is now the wide one and wraps. A KPI that cannot be
   computed reads "Unavailable" with its reason after its name, never a dash.
6. **The approved monthly executive report (R-48, D).** Its figures read 330614.44 while every other file
   reads 330,614.44: they are formatted the same way; an unavailable KPI reads "Unavailable" with its
   reason.
7. **Chart labels (all screens).** In a narrow card the labels of a bar chart ran into each other
   ("United Arab Emirates" over "Saudi Arabia", "United Kingd…"): each label now wraps to its own bar's
   width, or is tilted when the bar is too narrow.

**Independent review, round 1** (2 medium + 7 low; 8 fixed, 1 kept as it is):
- the summary screen is approved as the monthly executive report (R-48), which did not hold the
  contracted-property value (K-11) or the offering value (K-12) the summary now shows: R-48 holds them, so
  the approved summary matches the screen;
- R-48 in Excel / CSV left an unavailable figure as an empty cell (the PDF already said why): it reads
  "Unavailable — reason"; its unit column reads in words (USD, count) instead of the code ("money");
- clearing a date of "Another period…" compared the month with itself (every change 0.0%): an incomplete
  custom period means no comparison until both dates are set;
- a malformed comparison date returned a server error: refused with a message (export and approval);
- with no comparison, the file headed its dash column "Compared period": it reads "No comparison";
- a figure both unavailable and outside the chosen scope printed two contradicting reasons: the scope
  message alone;
- a compared figure that is itself unavailable (K-05 with no snapshot at the compared month's end)
  printed a dash: it reads "Unavailable";
- approving any screen other than the summary always compared with the previous period: the approval
  carries the comparison the screen used and keeps it with the approved copy;
- kept as it is: a chart listing its top 12 countries gives each one's share of all of them — the same
  as the existing "Investors by residence" chart.

Tests: `test_m01_review.py` (14).
- Mutation checks: 6/6 killed on the fixes, 7/7 on the review fixes.
- Type check clean (Control Center). Full run (14 apps) before the review fixes: **1151 OK**; after: **1157 OK**.
- Browser (Arabic and English, general manager):
  - all eight screens open with their KPIs, charts and "Open records"; the summary shows the counts of
    the nine party types and K-11, K-12, K-14 among its indicators;
  - "Offering progress by property" reads «برج مارينا باي، برجا العليا التوأم…»;
  - the comparison "Another period…" 1–30 Nov 2026: primary sales $500.00 vs $700.00 (-28.6%),
    collection $500.00 vs $115.00, kept on reload;
  - the journey funnel shows the conversion between each stage; "Registration source" = broker referral
    code or direct (C6); liquidity shows available liquidity (K-23) and average settlement time (K-24);
  - geography: sales by property country, sales by investor residence, properties by country, investors
    by residence and by nationality (nationality hidden from the external due-diligence role, as before);
  - concentration: sales and holdings by property, developer and owner, top investors;
  - bar labels in a narrow card (800 px) tilted and readable; at 1440 px the Arabic names wrap on two
    lines («برجا العليا / التوأم»);
  - clearing a date of "Another period…" shows the figures with no comparison.
- Trace (T): summary → "Primary sales" $500.00 → "Open records" → purchases list, 2 records totalling
  $500.00 (INV-ABEED59F178B, INV-08D3879F0D21) → the investor's 360° profile (Laila Referred,
  USR-3CDC68659AB4, 2 purchases) → the property's profile (Marina Bay Tower, PRP-17518D3F0E69, with its
  buyers, holdings, certificates, valuations, documents, market deals, contract…).
- Download (D), read from the files on the server side (no browser download): the export menu offers
  PDF / Excel / CSV of the screen and the monthly executive report (R-48); the summary PDF (3 pages) prints
  every indicator name whole, "Compared with: 1–30 November 2026" and the column "فترة المقارنة";
  "Approve & archive" (note "QA M01 summary check") archived R-48 for 1–14 Dec 2026 as an interim
  approval (the period had not ended), its PDF with the figures and the approval.

### G — General commitments (proposal §01–§03; 2026-12-14)
- **G-01** Standalone interface at `/control` (its own layout, menu and sign-in check, separate from the
  investor platform), Capimax BRX identity (logo, colours, PDF letterhead), every screen, file and coded
  value in Arabic and English (switch in the menu and the header) — checked module by module (M01–M16).
- **G-02** The four layers of the proposal, each present: interface (executive dashboard, unified search,
  360° profiles, records, reports centre, approvals, exceptions); reporting & analysis engine (KPIs and
  their dictionary, report builder, scheduling, background exports, historical snapshots,
  reconciliations); control & security (roles and levels, audit log, dual approval, document access
  log — M15); data foundation (platform records, the 20 developments, document archive, Stripe,
  NOWPayments, Sumsub and BNB Smart Chain records).
- **G-03** The menu (`src/control/nav.ts`) holds the 16 modules and their 84 screens exactly as listed in
  the proposal, grouped by daily work in six sections (Overview, Clients & assets, Markets, Money &
  ledger, Operations, Governance); a role only sees the screens it may open (M15).
- **G-04** Every KPI shows its definition, source, method and last update, and opens the records it
  counts — checked on every dashboard (M01-C7) and module.
- **G-05** Counts on request by status, country and period, from the lists themselves ("Analyse"):
  investors by verification, account status, journey stage, residence and nationality; properties by
  offering, construction, publication and country; liquidity providers by status and country; brokers by
  status — and, new, by **residence country** (column and filter, from the broker's verified country,
  else its profile's, as for investors; a broker with none reads "(none)"). Each list counts by day /
  month / quarter / year of its own date. Browser (AR): brokers list → "تحليل" → «التجميع حسب: دولة
  الإقامة» → (غير محدد) 1. Test: `test_g_review.py` (2).
- **G-06** Frontend already published atomically (a new release folder, then one symlink switch). Backend:
  the API was updated with `systemctl restart` (a few seconds of refused requests). Ready, not yet on the
  server: `deploy/backend/capimax-deploy-backend.sh` (pull, requirements, check, migrate, collectstatic,
  then a **graceful reload** — gunicorn SIGHUP, new workers on the new code while the old ones finish
  their requests — and a health check) with `deploy/backend/capimax-api-reload.conf` (the systemd
  `ExecReload`). All pending migrations were checked to be additive (new tables / columns / backfills,
  no column removed or renamed), so the running code keeps working until the reload. Left unticked until
  installed at the next deploy.

### P — Design principles (proposal §02; 2026-12-14)
- **P-01** Every number opens its records, down to the record itself: traced in every module — e.g. M01
  primary sales $500.00 → 2 purchases → the investor's 360° profile → the property's profile; M16 pack
  K-01 → investors list; M09 a ledger figure → its entries → the transaction that created each.
- **P-02** One source and one definition: the dashboards, the KPI page, the report library, approved
  copies and funding packs all compute through `kpis.compute` over the same datasets
  (`apps/control/datasets`), and print the approved dictionary definition (M14). The M16 trace read the
  same 8 for K-01 in the pack and on its list.
- **P-03** A party is one row of its list (investors, developers, owners, brokers, liquidity providers),
  so a KPI over parties counts each once; its transactions are separate columns (purchases, invested
  properties, deals, referrals, commissions). Test: `test_kpis` — an investor who bought twice is one
  active investor and one repeat buyer.
- **P-04** History: daily closing snapshots, any report re-extracted as of a past date, approved copies
  and later corrections recorded against them (M14).
- **P-05** Permission before data, on screen, in search and in export, at the role's level per data type
  (M15; checked role by role, including the external due-diligence role and a role without figures).
- **P-06** Extensible without rebuilding reports: countries are values (a new one appears in every
  country filter, chart and group-by); currencies go through the exchange-rate table (the local EUR rate
  converted a bank line into dollars, M09); transaction types and statuses are read from the platform's
  own choices (`choices_of`), so a new one shows in every filter and label; a new data source is a new
  dataset the report builder and every list read at once (R-ANY).

### DF — Data foundation, 20 developments (proposal §05; 2026-12-14)
Each development exists in the data and was exercised in the module that uses it (local counts on
2026-12-14 in brackets):
- **DF-01** Stable references (`apps/control/refs.py`: one prefix per record type, from the immutable key;
  a business reference — WD-…, CERT-…, a ticket or transfer reference — kept as is). Found in review:
  20 lists of records that have a reference did not show it (archived documents, leads, platform ledger,
  gateway events, bank lines, rent periods, wallets, positions, prices, contracts, audit and access log,
  jobs…), and property documents and valuations had no reference or record page. Every such list now
  shows the reference first and opens the record (one rule in `datasets/__init__.py`, so a list added
  later gets it too; certificates and tickets already lead with theirs); property documents are
  `PDC-…` and valuations `VAL-…`, each with a record page. Search could not find a reference with a
  short number (`AUD-413`, `VAL-7` — the pattern wanted 4 characters, meant for UUIDs only): it does now,
  and a partial UUID reference still needs 4. Each new reference has its meaning in the data dictionary
  (built from the record's UUID, or from its number); the audit-log reports R-46 / R-47 print the entry's
  reference first. Test: `test_df_review.py` (3); mutation checks 6/6 killed (with G-05).
- **DF-02** Projects (`control.Project`) and each property linked to its developer account and its
  owners through records (`developer_account`, `owner_links`), not free text — M04/M05.
- **DF-03** One wallet ledger: every entry (`BalanceTransaction`, 45) names the record that created it
  (`source_type` / `source_id`), with its status and currency; reserved balance on the balance — M10.
- **DF-04** Platform revenue & fees in their own ledger (`PlatformLedgerEntry`, 29), apart from client
  balances and amounts owed to parties — M09.
- **DF-05** Platform bank accounts registered (`PlatformBankAccount`, number encrypted and masked); deposits
  and withdrawals carry the account (`platform_account`); a bank movement without one is an exception — M09.
- **DF-06** Every Stripe and NOWPayments notification stored (`PaymentEvent`, with its external reference
  and status), used by the gateway reconciliation and its duplicate / reversed checks — M09.
- **DF-07** Original amount, rate and rate date kept with every converted amount (`amount_usd`, `fx_rate`,
  `fx_date` on payments and ledger entries; the rates table `FxRate`: `rate_to_usd`, `rate_date`) — M09.
- **DF-08** Commission lifecycle accrued → approved → paid, with the dates — M06.
- **DF-09** Rent periods: collected (`rent_collected_usd`), distributed (its distribution) and what remains;
  realised vs expected yield (R-14) — M04 / M09.
- **DF-10** Every unit price with its effective date and offering phase (`PropertyPrice`), its history in
  R-13 — M04.
- **DF-11** Each certificate linked to its property and to the purchase or unit transfer that created it —
  M11.
- **DF-12** Support requests with their owner, first response, close date and linked transaction — M12.
- **DF-13** Archived document copies with issue date, expiry date and archive status (`ArchivedDocument`) —
  M03.
- **DF-14** Audit log of who did what and when, each change before → after, document access and exports
  (append-only, control 0009) — M15.
- **DF-15** Roles with levels per data type, dual approval of sensitive operations (`ApprovalRequest`) —
  M15.
- **DF-16** Daily closing snapshots of balances, holdings and arrears (`Snapshot`), past-dated reports
  from them — M14.
- **DF-17** Every reconciliation result stored, its differences in the exceptions list with an owner
  (`ReconException`, 14 locally) — M09 / M11 / M14.
- **DF-18** Test data flagged (`is_test` on accounts and properties) and left out of live reports unless
  included on purpose — every module.
- **DF-19** Background jobs (`ControlJob`): a file is built in a thread as soon as it is asked for (the
  panel is never blocked) and appears in the downloads centre; scheduled reports and recovery of an
  interrupted job run from the worker's cron (`deploy/backend/capimax-control-jobs`, to install at the
  next deploy) — M13.
- **DF-20** The data & KPI dictionary (`DataDictionaryEntry`): an approved definition, source, method and
  owning team for every field and KPI, in both languages — M14.
- Full run (14 apps) after the DF-01 change: **1162 OK**.

### KPI — the 36 approved indicators and the example definition (proposal §06; 2026-12-14)
- **K-01 … K-36** All 36 are in the catalogue under the proposal's names and groups (growth, sales, collection,
  trading & liquidity, revenue & finance, quality & operations), plus K-37…K-40 added in the module reviews.
  Each has a definition, source, calculation method and update time in English and Arabic (the
  "All KPIs and their definitions" screen and the data dictionary, `kpi.k-NN`), computes for any period
  with a comparison, and opens the records it is computed from; `test_kpis` checks that each value equals
  the total of the records it opens, chart by chart. Each was also exercised in the module that owns it
  (M01 summary, M02 journey, M07 / M08 liquidity, M09 finance, M12 quality…).
  Found in review: the calculation method did not say how the period applies when it goes through a filter
  — K-05 read "Count of records (Investors)" with nothing on "active in the period", and the date ranges
  read "Verified between", "Units sold between" with nothing after them. The method now names the filter
  and the part of the period it takes: "between the start and end of the period" for a figure of what
  happened in it, "up to the end of the period" for a position (K-02 "Verified up to the end of the
  period"); the Arabic method uses the Arabic semicolon. (A change to a method withdraws the approval of an
  approved dictionary entry, audited — none are approved on the live site yet.)
- **K-DEF** The example definition, word for word: K-05 "Verified investors holding at least one unit at
  the end of the period, or who bought or sold (primary, secondary or liquidity market) during it. Each
  investor is counted once." — Source: **holdings and transactions** (it read "Investors (M02)", the list it
  is counted on, which is now named after them); Update: **live** — computed from the records each time it
  is shown; each investor counted once (a count of investors, not of trades). Found in review: an investor
  who bought or sold without completed verification was counted active (the earlier reading took
  "verified" for the holders only). The proposal defines a *verified* investor who holds a unit or traded,
  so verification now applies to both; in practice the platform already refuses a purchase before
  verification (`kyc_required`) — locally one test buyer without a verification record dropped out (12 → 11).
  Shown in the browser (Arabic): K-05's definition, source "الحيازات والمعاملات — …", method
  "عدد السجلات (المستثمرون) — بشرط نشط في الفترة", update "مباشر — يُحسب من السجلات في كل مرة يُعرض فيها".
- Tests: `test_kpi_review.py` (3) and the updated `test_backend_review` A1 (an unverified June buyer is
  not active) and `test_kpis` (K-05 is 0 until the three buyers are verified, then 3); mutation checks 6/6
  killed.
- Full run (14 apps): **1165 OK**.

### RPT — the 50-report library (proposal §07; 2026-12-14)
- **R-01 … R-50** All 50 are in the library under the proposal's names and ten categories (plus R-51…R-60,
  the statements the module downloads ask for). Each was checked in the module that owns it; this pass
  built **every report in every format and both languages** from the local data — 59 reports × PDF, Excel,
  CSV × English, Arabic = 354 files, each statement for a real subject: **all built, none failed**.
  Found in review:
  - **R-46 (audit log) never finished as a PDF** — the first run sat on it for over 80 minutes. Each entry
    carries its changes before → after (thousands of characters for a property edit), and the PDF engine
    shortened a value too long for its cell one letter at a time, measuring the whole text again each
    time. It now finds the longest start that fits by halving, never measures more than a cell can show,
    measures a value once to fit its size, and stops wrapping once a cell is full — with exactly the same
    printed output (tests compare with the letter-by-letter way, a whole-text column — a definition —
    stays whole). R-46: from not finishing to 0.4 s (EN) / 1.4 s (AR) for 323 entries; the 354 files take
    20 s in all. The same engine prints every PDF of the Control Center (lists, dashboards, packs).
  - The investor reports (R-01…R-06, R-08) could not be narrowed to a property or a property country — the
    investors list had no path to a property. The investors of a property are now those who bought units
    in it (any completed purchase, primary or resale) or hold units of it now; in the browser (Arabic) the
    register narrowed to برجا العليا التوأم lists its two investors (USR-5FCAABD5EAC3, USR-F7797E6A3B1D).
- Filtering (each by period, property, country, status, party): every report offers what its sections
  can take — the period; a property, a property country, an investor and a residence country (E1, built
  in the UI in M02); each section's own filters (status, channel, method…). A statement is already about
  one party or property. A developer's or owner's properties are its statement (R-51 / R-52); the audit
  and access logs (R-46 / R-47) filter by action, source, record type and staff member. A section that
  cannot take a chosen scope says so on screen and in the file.
- Excel / CSV / PDF, saved as a template and scheduled: M13 (templates, schedules with a file language,
  the downloads centre) and every module's downloads.
- **R-ANY** Any further report from the builder without programming: a source, columns, filters, a
  grouping and measures, saved as a template, run, downloaded and scheduled like a library report (M13:
  purchases by month, 10 purchases / 24 units); a new data source is a new dataset the builder reads at
  once (P-06).
- Tests: `test_rpt_review.py` (6 — the investors of a property and of a property country, R-01 with the
  scope, the PDF engine's shortening = the letter-by-letter one, the audit log as a PDF, a long cell
  printed the same with the bound, wrapping = as before); mutation checks 9/9 killed
  (one, a binary search that never ends, by stopping it).

### ROLE — the 8 ready roles, customisable, and dual approval (proposal §08; 2026-12-14)
- **RL-01 … RL-08** Each ready role is the proposal's row, cell by cell (numbers & reports · personal data ·
  ID documents · full bank data · edit · approve · export): `test_role_review.py` holds the proposal's table
  as written and compares it with each role and with what a staff member holding it is granted. Export
  "view" (operations, auditor) is the file of what the role sees — each column at its own level for its
  data type (M15-C1: a file is full, masked or refused; export "view" always built that file).
  Each role was exercised in the browser during the module reviews (customer service, external
  due-diligence, a role without figures, finance, operations).
- **RL-09** New roles created and any role edited from the panel (M15: matrix of the levels each
  capability offers; the general manager alone edits roles and assignments; every change audited).
- **MC-01 / MC-02 / MC-03** Maker–checker on manual settlement, balance adjustment (value before → after,
  nothing executed before approval) and distribution approval — M15 (with commission approval and, from
  the back office, withdrawals, bank deposits, estate claims, provider withdrawals and transfer
  cancellations); the requester never approves their own request.
- Full run (14 apps) after these changes: **1172 OK**.

### AT — Acceptance tests, run again end to end in the browser (proposal §11; Arabic; 2026-12-14)
- **AT-1** Counts → the list that made them → a profile: the summary's "platform at a glance" — investors
  15 → list of 15 → Omar Referred (USR-5FCAABD5EAC3); properties 35 → 35 → Daamah (PRP-7C87982A3C05);
  brokers 1 → 1 → QA Broker (local) (BRK-4F605F3CA640); liquidity providers 3 → 3 → LPR-A991BA513B7B.
- **AT-2** A slice with chosen columns and filters: the investors list with reference, name, residence and
  amount invested, verification = approved → 9 records → CSV (JOB-F365255890C5). The file holds those 9
  rows and those 4 columns, and states the platform, report, period, filter ("التحقق: معتمد"), live data
  only, currency, extraction date (UTC) and who extracted it.
- **AT-3** A purchase and an installment from the property to the investor and the wallet entry: برج أفق
  الرياض (PRP-B5C1FDAC1CAA) → its installment plan PLN-139A4D6CF962 ($1,000, $200 down, 4 monthly) → the
  investor → their wallet entries → ENT-12246A2EA809, "installment paid from the wallet" $208 = the $200
  installment + $8 fee, created by IPM-F4455E948736 of that same plan.
- **AT-4** A broker referral up to the commission payout: QA Broker (local) → referral of qa-ref1 → purchase
  INV-08D3879F0D21 ($300) → commission COM-3F9F4D44D83E $4.50 (1.5%) → paid, through withdrawal QA-WD-1,
  transfer reference QA-M14-CORRECT, settled in crypto (the other commission, COM-1F628C789D8B $3.00, is
  accrued and "not paid yet").
- **AT-5** A secondary deal and a liquidity-provider operation up to settlement: SMD-C4153168B90E (part of
  plan PLN-E3F31A536672) → seller credited $56.00, buyer debited $56.56 (fee $0.56), the buyer's
  installments carried over, the settlement transaction; LPM-A706031D9A6F (برج مارينا باي, 1 unit at $100,
  seller fee $1.00) → the provider's ledger entry, its position, both holdings, the seller's wallet entry,
  two blockchain transactions and the settlement transaction 0x8103a1…a993f9.
- **AT-6** A document archived at Capimax: the documents archive (test records included) → DOC-0CD699193DAC,
  broker licence, "held at Capimax" → preview served the archived PDF (200), and the access log recorded
  it (view_document, general manager, 20:28 UTC).
- **AT-7** Every report matches its records, with correct filters and permissions: every KPI equals the
  total of the records it opens (`test_kpis`, chart by chart); all 59 reports built in PDF / Excel / CSV ×
  EN / AR (RPT); filters and role levels per module and M15 (lists, files, search, record pages).
- **AT-8** A report re-extracted at a past date: "Reports at a reference date" → close of 31 October 2026
  (a month end rebuilt from the dated records, and it says so) → client wallets $200K (2 parties), arrears
  $0.00, provider balances, holdings "unavailable — not zero" (a rebuilt month end cannot know them); each
  figure opens its snapshot rows. A provider balance there read −$200: that provider's balance ($99,900)
  was set without any deposit in its ledger (local test data); the ledger reconciliation flags exactly
  that (run locally: LPR-B02353856555 balance 99,900 vs entries −200, and two more providers seeded the
  same way).
- Found while running them, and fixed:
  - In the Arabic panel a wallet entry, a blockchain read and a blockchain holding named the property in
    English (a name computed for the row was not translated like a stored one): every property column
    computed for a row now reads the Arabic name (a test fails for any list's property column without
    it). Blockchain transactions showed the property's internal key ("1"): they now show its name, the
    key only when no property has it any more (dictionary text updated). Browser: wallet entries
    "برج أفق الرياض", "برجا العليا التوأم"…; blockchain transactions "برج مارينا باي".
  - A list that does not exist (a mistyped address) showed "0 records" for several seconds before "This
    list is not available for your role": a refusal (4xx) is no longer asked again, so it shows at once;
    a server or network error is still retried and then says "could not be loaded, try again" (not "not
    available for your role"); the report builder asks the same way.

### Independent review of KPI, RPT/ROLE and the AT fixes — findings and what was done (2026-12-14)
- **(medium) A replayed approval moved the verification date.** Approving a KYC that is already approved
  (a Sumsub webhook replayed, an admin re-approving) set the approval date to now, so an investor who
  traded in March and was verified in February dropped out of March's active investors (K-05) after the
  fact. → Approving again keeps the date it was approved on (a re-approval after a rejection is a new
  date). Test: verified only after the period → not active in it (3 → 2); a replayed approval keeps
  the date and the figure. Known limit: K-05 reads today's verification status — an investor rejected
  later no longer counts in past periods.
- **(low) Arabic text was sometimes cut one or two letters shorter than before.** Arabic shaping makes a
  longer start sometimes narrower, so halving could stop early. → `clip` takes letters off the end as
  before, from the most a column can show, dropping at once only as many as can never bring it inside
  (each letter is at most 2 × the size wide, and reshaping changes the rest by less than that): exactly
  the letter-by-letter result. Test: 5 Arabic texts × 2 sizes × 390 widths equal letter by letter, plus
  the reviewer's case.
- **(low) A wrapped cell with a word longer than the bound lost the lines after it.** → A word too long
  for a line (it takes a line of its own and is cut there) is first shortened to just over a line, and
  the bound counts (lines + 1) × (a line + one space): the printed lines are the same with and without
  the bound (test: a 3,000-character token then more words, Arabic text, runs of spaces).
- **(low) Blockchain transactions of a property that no longer exists showed blank** → its key (test).
- **(low) The dictionary still said the property was "shown by its short identifier"** → updated.
- **(low–medium) Any error, not only a refusal, said "not available for your role" without retrying** →
  see above.
- Noted, not changed: blockchain transactions are searched by the property key, not by the name shown.
- Mutation checks: the clip jump made too large, no word shortening (killed after the test token was made
  longer than the bound), a re-approval moving the date, no key fallback — 4/4 killed. All 59 reports
  rebuilt in PDF/Excel/CSV × EN/AR: 354 files, 0 failures, 20 s (the audit log's Arabic PDF 1.7 s).
- Full run (15 apps, adds apps.kyc) after these fixes: **1197 OK**.

### PH — the six phases (proposal §09; 2026-12-14)
Each phase is the sum of items already checked above; here is where each part was verified.
- **PH-0 Analysis & data dictionary** — every record and its source: the data dictionary
  (`/control/dictionary`, M14-S1), one meaning, source and formula per field of every list (a test
  fails if a list field has none); the 36 indicator definitions (KPI section); the 8 roles (ROLE);
  the main screens — all 84 of the 16 modules (M01–M16 sections, screen by screen).
- **PH-1 Data foundation & security** — the 20 developments (DF section, D-01…D-20); audit log,
  permissions and dual approval (M15); the jobs engine (exports, reports, packs, snapshots and the
  nightly reconciliation run as jobs; M13/M14); migration and linking since launch: `control_backfill`
  (dry run inside a rolled-back transaction, idempotent; run locally: 6 month ends rebuilt and the
  ledger refilled, M14).
- **PH-2 Dashboard, profiles & search** — unified search and the investor, property, developer, owner,
  broker and provider profiles (M02, M04–M06, M08); every module's records; Excel and CSV download
  (M13, AT-2).
- **PH-3 Finance & reconciliation** — banks, payments and withdrawals, bank and gateway reconciliation
  (M09); client wallets and revenue (M10, platform ledger); the exceptions list (M12-S6, with owners,
  actions and resolutions).
- **PH-4 Analytics & reports** — the executive dashboard and indicators (M01, KPI); the report library
  (RPT, 59 reports × 3 formats × 2 languages); the builder, templates and schedules (M13); reports at a
  reference date (M14-S3, AT-8).
- **PH-5 Archive, funding & handover** — the Sumsub document archive (M03, AT-6); data quality and its
  guide (M14); the funding and acquisition pack (M16); the acceptance tests (AT-1…8 above); the
  technical handover — `docs/control-center/HANDOVER.md`: going live in order (backup, reload drop-in,
  deploy script with the migrations it brings, `control_backfill` dry run then apply, the worker cron,
  smoke check), giving staff access (staff status, then a role at `/control/staff`), the daily routine
  and what to do when something goes wrong; each panel path in it was opened in the browser and lands on
  its screen. **Left open:** the training session with the client's staff, and the production deploy
  itself (done only on the go-ahead) — as G-06.

## Local test data created during verification (local DB only — never on the server)
QA platform account (fake number), 2 bank statement lines, EUR rate, rent period Q2 2026 (QA test),
"QA Test Project" (is_test; its developer set to devjourney on 2026-12-08, which filled Olaya Twin
Towers' developer), Marina Bay Tower's developer account set to devjourney (2026-12-08, M05 check), template "مشتريات شهرية (اختبار)" + its monthly schedule (no e-mail
recipient), exceptions from the bank check, two draft funding packs "Q4 2026 funding pack",
staff user `dd-qa@example.test` (external due-diligence role, no password).
M06 (2026-12-09, through the platform's own services):
- broker `qa-broker@example.test` "QA Broker (local)": approved, 2%, no password.
- 2 referred investors, no password:
  - `qa-ref1@example.test` "Laila Referred": KYC approved; bought 3 units of Marina Bay Tower
    ($300, commission $4.50 at the property's 1.5%).
  - `qa-ref2@example.test` "Omar Referred": bought 2 units of Olaya Twin Towers ($200, commission
    $3.00, left accrued).
- The Marina commission was approved, then paid by a completed crypto withdrawal "QA-WD-1"
  (USDT ••••9f2a; the broker wallet debited) through `settle_commissions_fifo`.
- 3 broker referrals:
  - "Marina Bay Tower (via QA broker)": listed, linked to Marina Bay Tower;
  - "فيلا الياسمين": under review;
  - client invitation "Sami Invited".
M10 (2026-12-10, local DB only): control 0015 re-pointed 2 secondary-sale entries (split-seller /
split-buyer) at their completed part; the on-chain check (read-only, BSC Testnet) stored 13 readings.
M12 (2026-12-10, local DB only):
- QA purchase INV-44068580E949: qa-investor@example.test, pending, $100, Marina Bay Tower.
- Its Stripe payment PAY-585B13142C9A (`pi_QA_M12_TRACE`, succeeded).
- Its exception EXC-080BDBDBF273: resolved by qa-admin, with its result.
- TKT-0001 assigned to qa-admin.
- Migration control 0018 applied.
M13 (2026-12-13, local DB only):
- staff `qa-finance@example.test` (finance role, no password);
- template "QA M13-T month-end arrears" (R-18, shared) and its schedule (month-end close, Excel,
  Arabic, e-mail to qa-admin + qa-finance), sent now twice (4 files);
- template "QA M13 search split-buyer" (installments, search, shared, by qa-admin);
- one CSV export of one selected overdue installment.
M14 (2026-12-14, local DB only):
- migration control 0019 applied (regenerated once; same tables);
- two manual quality runs; withdrawal QA-WD-1 payout reference set to "QA-M14-CORRECTION" (a later
  correction for the trace);
- `control_backfill` run: 6 month ends rebuilt;
- a late daily reading taken for 2026-12-13 14:00 UTC (snapshot 111cd11e…).
M15 (2026-12-14):
- staff user `qa-cs@example.test` (customer service, no password) to check the screens of a role without
  figures;
- approval request APR-F59FCA1C5BBF: a $5.00 balance adjustment to `qa-investor` filed by qa-admin and
  approved by qa-finance (ledger entry ENT-273734DFE834; balance $4,960.00 → $4,965.00);
- data dictionary entry kpi.k-07: owner team changed to finance and back to executive by qa-finance (to
  read the change in the audit log; the entry was already awaiting approval);
- migrations control 0020 (role levels as enforced) and 0021 (dictionary edited by) applied;
- two CSV exports (audit log, access log) built by qa-finance in Arabic.
M16 (2026-12-14):
- funding pack "QA M16 Q3 2026 funding pack" (3bfc67b3…, 1 Jul–30 Sep 2026): built by qa-admin, rebuilt
  in Arabic by qa-finance and approved by qa-admin at 14:26 UTC — before approval stamped the files, so
  its PDFs still read "Draft"; kept as it is (an approved pack is frozen);
- funding pack "Q3 2026 funding pack" (30ac1cc4…): prepared from the builder in English by qa-finance,
  rebuilt in Arabic, approved by qa-admin at 15:30 UTC — its files read «معتمدة» with the approval date;
- the local `dd-qa@example.test` (external due diligence) signed in to check the external version.
M01 (2026-12-14):
- approved copy of the monthly executive report (R-48) for 1–14 Dec 2026 (interim — the month had not
  ended), note "QA M01 summary check", approved by qa-admin;
- dashboard exports by qa-admin (Arabic): the summary as PDF twice (comparison with the previous period,
  then with 1–30 Nov 2026).
- Ledger reconciliation run locally (3a2970ee) during AT-8: 3 ledger differences raised on provider balances
  seeded without deposits (LPR-B02353856555, LPR-B45691E28C85, LPR-A991BA513B7B) — local test data.
