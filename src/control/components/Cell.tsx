import { Link } from "react-router-dom";
import { Check, Copy, ExternalLink, Minus } from "lucide-react";
import { toast } from "sonner";
import { useControl } from "../ControlContext";
import { recordPath } from "../drill";
import { fmtCountry, fmtDate, fmtDateTime, fmtMoney, fmtNumber, fmtPct, shortHash } from "../format";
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
      className="text-slate-400 hover:text-slate-700"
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

export function ChainValue({ value }: { value: string }) {
  const { me, L } = useControl();
  const base = me?.explorer || "https://testnet.bscscan.com";
  const href = TX.test(value) ? `${base}/tx/${value}` : ADDR.test(value) ? `${base}/address/${value}` : null;
  return (
    <span className="inline-flex items-center gap-1.5 font-mono text-[12px]" dir="ltr">
      <span title={value}>{shortHash(value, 8)}</span>
      <CopyBtn text={value} />
      {href && (
        <a
          href={href}
          target="_blank"
          rel="noreferrer"
          onClick={(e) => e.stopPropagation()}
          title={L("Open in the block explorer", "فتح في مستكشف البلوكتشين")}
          className="text-sky-600 hover:text-sky-800"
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
    if (col.masked) return <span className="text-slate-400" title={L("Hidden by your role", "محجوب حسب صلاحيتك")}>•••</span>;
    return <Minus className="h-3 w-3 text-slate-300" />;
  }
  const link = row?._links?.[col.key];
  let content: React.ReactNode;
  const s = String(value);
  switch (col.type) {
    case "money":
    case "credit":
    case "debit":
      content = <span className="tabular-nums" dir="ltr">{fmtMoney(value)}</span>;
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
        <Check className="h-4 w-4 text-emerald-600" />
      ) : (
        <Minus className="h-3 w-3 text-slate-300" />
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
      content = col.masked ? <span className="font-mono text-xs">{s}</span> : <ChainValue value={s} />;
      break;
    case "ref":
      content = <span className="whitespace-nowrap font-mono text-[12px] font-medium">{s}</span>;
      break;
    case "email":
      content = <span dir="ltr">{s}</span>;
      break;
    case "country":
      content = col.masked ? s : fmtCountry(s);
      break;
    default: {
      const ch = col.choices?.[s];
      content = ch ? (lang === "ar" ? ch[1] : ch[0]) : Array.isArray(value) ? value.join(", ") : typeof value === "object" ? JSON.stringify(value) : s;
    }
  }
  if (link) {
    return (
      <Link
        to={recordPath(link.entity, link.id)}
        onClick={(e) => e.stopPropagation()}
        className="text-[#1d4f91] underline-offset-2 hover:text-[#b8860b] hover:underline"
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
