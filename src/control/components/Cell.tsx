import { Link } from "react-router-dom";
import { Check, Copy, ExternalLink, Minus } from "lucide-react";
import { toast } from "sonner";
import { useControl } from "../ControlContext";
import { drillPath, recordPath } from "../drill";
import { fmtCountry, fmtDate, fmtDateTime, fmtMoneyIn, fmtNumber, fmtPct, fmtPeriod, humanize, rangeArrow, shortHash } from "../format";
import type { ColumnMeta, Row } from "../types";
import { StatusBadge } from "./StatusBadge";

const TX = /^0x[0-9a-fA-F]{64}$/;
const ADDR = /^0x[0-9a-fA-F]{40}$/;

function CopyBtn({ text }: { text: string }) {
  const { L } = useControl();
  return (
    <button
      type="button"
      title={L("Copy", "نسخ")}
      className="text-cc-mist-400 hover:text-cc-ink-900"
      onClick={(e) => {
        e.stopPropagation();
        navigator.clipboard?.writeText(text);
        toast.success(L("Copied", "تم النسخ"));
      }}
    >
      <Copy className="h-3 w-3" />
    </button>
  );
}

const EXPLORERS: Record<number, string> = { 56: "https://bscscan.com", 97: "https://testnet.bscscan.com" };

/** A hash or address: shortened, copyable, with an explorer link — and, when `to` is given, the
 * short text itself opens the record (kept apart so no link sits inside another). */
export function ChainValue({ value, to, chain }: { value: string; to?: string; chain?: unknown }) {
  const { me, L } = useControl();
  // M11-C2: a contract or transaction opens on the network it lives on (a testnet one stays on the testnet
  // explorer after a mainnet switch); without a chain id, the platform's network
  const base = EXPLORERS[Number(chain)] || me?.explorer || "https://testnet.bscscan.com";
  const href = TX.test(value) ? `${base}/tx/${value}` : ADDR.test(value) ? `${base}/address/${value}` : null;
  return (
    <span className="inline-flex items-center gap-1.5 font-mono text-[12px]" dir="ltr">
      {to ? (
        <Link to={to} onClick={(e) => e.stopPropagation()} title={value} className="font-semibold text-cc-ink-800 underline decoration-cc-green-300 decoration-2 underline-offset-4 hover:text-cc-green-700">
          {shortHash(value, 8)}
        </Link>
      ) : (
        <span title={value}>{shortHash(value, 8)}</span>
      )}
      <CopyBtn text={value} />
      {href && (
        <a
          href={href}
          target="_blank"
          rel="noreferrer"
          onClick={(e) => e.stopPropagation()}
          title={L("Open in the block explorer", "فتح في مستكشف البلوكشين")}
          className="text-cc-green-600 hover:text-cc-green-700"
        >
          <ExternalLink className="h-3 w-3" />
        </a>
      )}
    </span>
  );
}

/** One table cell: formatted by column type, masked values shown as such, links open the record. */
export function CellValue({ col, value, row }: { col: ColumnMeta; value: unknown; row?: Row }) {
  const { lang, L, valueLabel } = useControl();
  if (value === null || value === undefined || value === "") {
    if (col.masked) return <span className="text-cc-mist-400" title={L("Hidden by your role", "محجوب حسب صلاحيتك")}>•••</span>;
    return <Minus className="h-3 w-3 text-cc-mist-300" />;
  }
  const link = row?._links?.[col.key];
  let content: React.ReactNode;
  const s = String(value);
  switch (col.type) {
    case "money":
    case "credit":
    case "debit":
      content = <span className="cc-num font-semibold text-cc-ink-900" dir="ltr">{fmtMoneyIn(value, row?._ccy?.[col.key])}</span>;
      break;
    case "int":
    case "number":
      content = <span className="tabular-nums" dir="ltr">{fmtNumber(value)}</span>;
      break;
    case "percent":
      content = <span className="tabular-nums" dir="ltr">{fmtPct(value)}</span>;
      break;
    case "date":
      content = <span className="whitespace-nowrap tabular-nums">{fmtDate(value)}</span>;
      break;
    case "datetime":
      content = <span className="whitespace-nowrap tabular-nums">{fmtDateTime(value)}</span>;
      break;
    case "bool":
      content = value === true || s === "true" ? (
        <Check className="h-4 w-4 text-cc-green-600" />
      ) : (
        <Minus className="h-3 w-3 text-cc-mist-300" />
      );
      break;
    case "status": {
      if (typeof value === "boolean") {
        content = <StatusBadge value={value ? "active" : "inactive"} label={value ? L("Active", "نشط") : L("Inactive", "غير نشط")} />;
        break;
      }
      const ch = col.choices?.[s];
      content = <StatusBadge value={s} label={ch ? (lang === "ar" ? ch[1] : ch[0]) : valueLabel(s) ?? s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())} />;
      break;
    }
    case "hash":
    case "address":
      if (!col.masked) return <ChainValue value={s} to={link ? recordPath(link.entity, link.id) : undefined} chain={row?._chain} />;
      content = <span className="font-mono text-xs">{s}</span>;
      break;
    case "ref":
      content = <span className="whitespace-nowrap rounded-md bg-cc-mist-100 px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-cc-ink-800" dir="ltr">{s}</span>;
      break;
    case "email":
      content = <span dir="ltr">{s}</span>;
      break;
    case "country":
      content = col.masked ? s : fmtCountry(s);
      break;
    case "changes":
      // M15-C3: an audit row's values before and after, one line per field ("Status: pending → completed")
      if (value && typeof value === "object" && !Array.isArray(value)) {
        content = <ChangeLines changes={value as Record<string, unknown>} />;
        break;
      }
      content = s;
      break;
    default: {
      const ch = col.choices?.[s];
      // Currency codes read as codes: "usd" → "USD".
      if (!ch && /currency/.test(col.key) && /^[a-z]{3,4}$/i.test(s)) {
        content = <span className="font-medium">{s.toUpperCase()}</span>;
        break;
      }
      // A coded column (it has labels) never shows a raw code it has no label for: "trade_permit" → "Trade permit".
      // "app.model" record-type codes read by their last part.
      const coded = !ch && col.choices && Object.keys(col.choices).length > 0 && /^[A-Za-z0-9_.]+$/.test(s);
      content = ch ? (lang === "ar" ? ch[1] : ch[0]) : coded ? humanize(s.split(".").pop() || s) : Array.isArray(value) ? value.join(", ") : typeof value === "object" ? JSON.stringify(value) : s;
      // A single token (an e-mail, a code, a slug) stays on one line instead of breaking at a hyphen.
      if (typeof content === "string" && !/\s/.test(content) && content.length <= 48) content = <span className="whitespace-nowrap">{content}</span>;
    }
  }
  // A count opens the records it counts (P-01): e.g. a property's unique buyers → those investors.
  const drill = !link ? drillPath(row?._drills?.[col.key], { en: col.en, ar: col.ar }) : null;
  if (drill) {
    return (
      <Link to={drill} onClick={(e) => e.stopPropagation()}
            className="text-cc-ink-800 underline decoration-cc-green-300 decoration-2 underline-offset-4 transition hover:text-cc-green-700 hover:decoration-cc-green-500">
        {content}
      </Link>
    );
  }
  if (link) {
    return (
      <Link
        to={recordPath(link.entity, link.id)}
        onClick={(e) => e.stopPropagation()}
        className={col.type === "ref" ? "inline-block rounded-md ring-cc-green-400 transition hover:ring-2 [&>span]:hover:bg-cc-green-100" : "font-medium text-cc-ink-800 underline decoration-cc-green-300 decoration-2 underline-offset-4 transition hover:text-cc-green-700 hover:decoration-cc-green-500"}
      >
        {content}
      </Link>
    );
  }
  return <>{content}</>;
}

export function isNumericType(t: string) {
  return ["money", "int", "number", "percent", "credit", "debit"].includes(t);
}

const CHANGE_LINES = 4;

function changeValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "✓" : "✗";
  // a stored date or date-time reads as on every other screen ("14 Dec 2026, 06:12 UTC"), never raw ISO text
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(v)) return fmtDateTime(v);
  if (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v)) return fmtDate(v);
  // a period ({from, to}) reads as a date range, like every period on screen
  if (v && typeof v === "object" && !Array.isArray(v) && ("from" in v || "to" in v) && Object.keys(v).length <= 2)
    return fmtPeriod(v as { from?: string | null; to?: string | null });
  const t = typeof v === "object" ? JSON.stringify(v) : String(v);
  return t.length > 60 ? `${t.slice(0, 59)}…` : t;
}

/** "Field: before → after" per changed field; a value the role may not read stays "•••". */
function ChangeLines({ changes }: { changes: Record<string, unknown> }) {
  const { L, fieldLabel, valueLabel } = useControl();
  const entries = Object.entries(changes).filter(([k]) => k !== "id");
  // a coded value (a status, a kind) reads by its label, like everywhere else
  const word = (x: unknown) => (typeof x === "string" && /^[a-z_]+$/.test(x) && valueLabel(x)) || changeValue(x);
  if (!entries.length) return <Minus className="h-3 w-3 text-cc-mist-300" />;
  const shown = entries.slice(0, CHANGE_LINES);
  return (
    <div className="space-y-0.5 text-xs leading-snug">
      {shown.map(([k, v]) => {
        // older rows kept a change as [before, after]
        const d = Array.isArray(v) && v.length === 2 ? { before: v[0], after: v[1] }
          : v && typeof v === "object" && !Array.isArray(v) ? (v as { before?: unknown; after?: unknown }) : null;
        return (
          <div key={k} className="max-w-[26rem] truncate">
            <span className="font-medium text-cc-ink-800">{fieldLabel(k)}:</span>{" "}
            {d && ("before" in d || "after" in d) ? (
              // the reading direction of the screen (not of the value), so "before → after" / "قبل ← بعد" points the right way
              <span>
                {"before" in d ? `${word(d.before)} ${rangeArrow()} ` : ""}
                {word(d.after)}
              </span>
            ) : (
              <span className={v === "•••" ? "text-cc-mist-400" : undefined}>{word(v)}</span>
            )}
          </div>
        );
      })}
      {entries.length > shown.length && (
        <div className="text-cc-mist-400">{L(`+${entries.length - shown.length} more`, `+${entries.length - shown.length} أخرى`)}</div>
      )}
    </div>
  );
}

