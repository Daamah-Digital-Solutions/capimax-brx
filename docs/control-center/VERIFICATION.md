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

## Local test data created during verification (local DB only — never on the server)
QA platform account (fake number), 2 bank statement lines, EUR rate, rent period Q2 2026 (QA test),
"QA Test Project" (is_test), template "مشتريات شهرية (اختبار)" + its monthly schedule (no e-mail
recipient), exceptions from the bank check, two draft funding packs "Q4 2026 funding pack",
staff user `dd-qa@example.test` (external due-diligence role, no password).
