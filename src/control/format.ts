// Number / date formatting for the Control Center. Latin digits in both languages (financial
// figures), USD as the reporting currency. "—" means no value; a masked value shows as "•••".
const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const nf2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nfUnits = new Intl.NumberFormat("en-US", { maximumFractionDigits: 4 });

export function toNum(v: unknown): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : null;
}

export function fmtMoney(v: unknown, compact = false): string {
  const n = toNum(v);
  if (n === null) return "—";
  if (compact && Math.abs(n) >= 10_000) {
    return "$" + new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n);
  }
  return (n < 0 ? "-$" : "$") + nf2.format(Math.abs(n));
}

/** An amount in its own currency: "$1,234.00" for USD (or none given), "1,234.00 EUR" otherwise. */
export function fmtMoneyIn(v: unknown, ccy?: string | null, compact = false): string {
  if (!ccy || ccy.toUpperCase() === "USD") return fmtMoney(v, compact);
  const n = toNum(v);
  if (n === null) return "—";
  return `${n < 0 ? "-" : ""}${nf2.format(Math.abs(n))} ${ccy.toUpperCase()}`;
}

export function fmtNumber(v: unknown): string {
  const n = toNum(v);
  if (n === null) return "—";
  return Number.isInteger(n) ? nf0.format(n) : nfUnits.format(n);
}

export function fmtPct(v: unknown): string {
  const n = toNum(v);
  if (n === null) return "—";
  // Two decimals, as in the PDF and Excel files; a real but tiny share is never a flat 0%.
  if (n !== 0 && Math.abs(n) < 0.005) return n < 0 ? ">-0.01%" : "<0.01%";
  return `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(n)}%`;
}

/** Arabic noun forms by count: [one, two, few (3–10), many (11–99), other (0, 100+)].
 *  "one" and "two" are whole phrases (سجل واحد / سجلان); the others follow the number. */
export type ArForms = [string, string, string, string, string];
export const AR_RECORDS: ArForms = ["سجل واحد", "سجلان", "سجلات", "سجلاً", "سجل"];
const arRules = new Intl.PluralRules("ar");

/** "1 record" / "12 records" — and grammatical Arabic: "سجل واحد", "سجلان", "5 سجلات", "12 سجلاً", "100 سجل". */
export function countLabel(n: unknown, en: [string, string], ar: ArForms): string {
  const v = Number(n ?? 0) || 0;
  const num = fmtNumber(v);
  if (fmtLang !== "ar") return `${num} ${v === 1 ? en[0] : en[1]}`;
  const c = arRules.select(v);
  if (c === "one") return ar[0];
  if (c === "two") return ar[1];
  if (c === "zero") return `${num} ${ar[2]}`; // "0 سجلات", not "0 سجل"
  return `${num} ${c === "few" ? ar[2] : c === "many" ? ar[3] : ar[4]}`;
}

/** Dates follow the UI language (Arabic month names, Latin digits); set by ControlProvider. */
let fmtLang: "ar" | "en" = "en";
export function setFormatLang(lang: "ar" | "en") {
  fmtLang = lang;
}
export function formatLang() {
  return fmtLang;
}
const AR_LOCALE = "ar-EG-u-nu-latn";

function toDate(v: unknown): Date | null {
  const s = String(v);
  // A plain date is a UTC calendar day (the platform keeps every date and time in UTC).
  const d = new Date(s.length === 10 ? `${s}T00:00:00Z` : s);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function fmtDate(v: unknown): string {
  if (!v) return "—";
  const d = toDate(v);
  if (!d) return String(v);
  return fmtLang === "ar"
    ? d.toLocaleDateString(AR_LOCALE, { year: "numeric", month: "long", day: "2-digit", timeZone: "UTC" })
    : d.toLocaleDateString("en-GB", { year: "numeric", month: "short", day: "2-digit", timeZone: "UTC" });
}

/** Times are shown in UTC, as in every file and period filter — the same moment for every office. */
export function fmtDateTime(v: unknown): string {
  if (!v) return "—";
  const d = toDate(v);
  if (!d) return String(v);
  return fmtLang === "ar"
    ? `${d.toLocaleString(AR_LOCALE, { year: "numeric", month: "long", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "UTC" })} UTC`
    : `${d.toLocaleString("en-GB", { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC`;
}

// Countries: properties keep their launch codes ("ksa", "uae", …), KYC stores "USA"/"UAE"/"UK"; everything
// else is ISO alpha-2. Named by the browser's own Intl.DisplayNames in the UI language.
const COUNTRY_LEGACY: Record<string, string> = { ksa: "SA", uae: "AE", qatar: "QA", bahrain: "BH", oman: "OM", uk: "GB", usa: "US" };
const regionNames: Partial<Record<"ar" | "en", Intl.DisplayNames | null>> = {};
export function fmtCountry(v: unknown): string {
  const s = String(v ?? "").trim();
  if (!s) return "—";
  const code = COUNTRY_LEGACY[s.toLowerCase()] ?? (s.length === 2 ? s.toUpperCase() : null);
  if (!code) return s;
  if (regionNames[fmtLang] === undefined) {
    try {
      regionNames[fmtLang] = new Intl.DisplayNames([fmtLang], { type: "region" });
    } catch {
      regionNames[fmtLang] = null;
    }
  }
  try {
    return regionNames[fmtLang]?.of(code) ?? s;
  } catch {
    return s;
  }
}

/** The "from → to" arrow: right-to-left text reads the start on the right, so Arabic points left. */
/** A stored code with no label ("plan_split", "pronova") as words, first letter capitalised. */
export function humanize(s: string): string {
  return s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

/** Text for a chart axis drawn left-to-right: Arabic text is isolated right-to-left so a date such
 *  as "01 نوفمبر 2026" keeps its order (otherwise the year jumps next to the day). */
export function chartText(s: string): string {
  return fmtLang === "ar" && /[؀-ۿ]/.test(s) ? `⁧${s}⁩` : s;
}

export function rangeArrow(): string {
  return fmtLang === "ar" ? "←" : "→";
}

/** A date range in the UI language, e.g. "01 Nov 2026 → 30 Nov 2026" / "01 نوفمبر 2026 ← 30 نوفمبر 2026". */
export function fmtPeriod(p: { from?: string | null; to?: string | null } | null | undefined, fallback = "—"): string {
  if (!p || (!p.from && !p.to)) return fallback;
  return `${p.from ? fmtDate(p.from) : "…"} ${rangeArrow()} ${p.to ? fmtDate(p.to) : "…"}`;
}

/** A grouped period bucket ("period:month" + "2026-11-01T00:00:00") named as such:
 *  "Nov 2026" / "نوفمبر 2026", "Q4 2026" / "الربع 4 من 2026", "2026"; days as the date. */
export function fmtBucket(by: string, v: unknown): string {
  const unit = by.slice(7).split("@")[0];
  const s = String(v ?? "");
  const d = toDate(s.slice(0, 10));
  if (!d) return s;
  if (unit === "year") return String(d.getUTCFullYear());
  if (unit === "quarter") {
    const q = Math.floor(d.getUTCMonth() / 3) + 1;
    return fmtLang === "ar" ? `الربع ${q} من ${d.getUTCFullYear()}` : `Q${q} ${d.getUTCFullYear()}`;
  }
  if (unit === "month")
    return fmtLang === "ar"
      ? d.toLocaleDateString(AR_LOCALE, { month: "long", year: "numeric", timeZone: "UTC" })
      : d.toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });
  return fmtDate(s.slice(0, 10));
}

export function fmtUnit(v: unknown, unit: string, compact = false): string {
  if (v === "•••") return "•••";
  switch (unit) {
    case "money":
      return fmtMoney(v, compact);
    case "percent":
      return fmtPct(v);
    case "days":
      return toNum(v) === null ? "—" : `${fmtNumber(v)}`;
    case "hours":
      return toNum(v) === null ? "—" : `${fmtNumber(v)}`;
    default:
      return fmtNumber(v);
  }
}

/** The UTC calendar day of a moment, "YYYY-MM-DD" — the platform's one clock. */
export function isoDate(d: Date): string {
  const y = d.getUTCFullYear();
  const m = String(d.getUTCMonth() + 1).padStart(2, "0");
  const day = String(d.getUTCDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function shortHash(v: string, n = 10) {
  return v && v.length > n * 2 ? `${v.slice(0, n)}…${v.slice(-6)}` : v;
}

/** What a money / rate field keeps from typing or pasting: digits and one decimal point, so a
 * figure can never hold letters. Arabic-Indic digits are converted and the Arabic decimal mark
 * (٫) is a point. A comma is a thousands separator (dropped) — unless `commaDecimal`, for a rate
 * typed the European way (1,0850). */
export function decimalInput(raw: string, commaDecimal = false): string {
  let latin = raw
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/٫/g, ".")
    .replace(/٬/g, "");
  latin = commaDecimal ? latin.replace(/,/g, ".") : latin.replace(/,/g, "");
  const kept = latin.replace(/[^0-9.]/g, "");
  const dot = kept.indexOf(".");
  return dot === -1 ? kept : kept.slice(0, dot + 1) + kept.slice(dot + 1).replace(/\./g, "");
}
