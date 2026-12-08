import { useMemo } from "react";
import { CalendarRange } from "lucide-react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useControl } from "../ControlContext";
import { isoDate, rangeArrow } from "../format";
import type { Period } from "../types";

export type Preset = "mtd" | "last_month" | "qtd" | "last_quarter" | "ytd" | "last_year" | "12m" | "all" | "custom";

export function presetPeriod(p: Preset, today = new Date()): Period {
  // Periods are UTC calendar days, as the server counts them.
  const y = today.getUTCFullYear();
  const m = today.getUTCMonth();
  const D = (yy: number, mm: number, dd: number) => new Date(Date.UTC(yy, mm, dd));
  const q0 = Math.floor(m / 3) * 3;
  switch (p) {
    case "mtd":
      return { from: isoDate(D(y, m, 1)), to: isoDate(today) };
    case "last_month":
      return { from: isoDate(D(y, m - 1, 1)), to: isoDate(D(y, m, 0)) };
    case "qtd":
      return { from: isoDate(D(y, q0, 1)), to: isoDate(today) };
    case "last_quarter":
      return { from: isoDate(D(y, q0 - 3, 1)), to: isoDate(D(y, q0, 0)) };
    case "ytd":
      return { from: isoDate(D(y, 0, 1)), to: isoDate(today) };
    case "last_year":
      return { from: isoDate(D(y - 1, 0, 1)), to: isoDate(D(y - 1, 11, 31)) };
    case "12m":
      return { from: isoDate(D(y, m - 11, 1)), to: isoDate(today) };
    case "all":
      return { from: "2020-01-01", to: isoDate(today) };
    default:
      return { from: isoDate(D(y, m, 1)), to: isoDate(today) };
  }
}

export function sameLastYear(p: Period): Period {
  const shift = (s?: string) => (s ? `${Number(s.slice(0, 4)) - 1}${s.slice(4)}` : undefined);
  return { from: shift(p.from), to: shift(p.to) };
}

export function PeriodPicker({
  preset,
  period,
  onChange,
}: {
  preset: Preset;
  period: Period;
  onChange: (preset: Preset, period: Period) => void;
}) {
  const { L } = useControl();
  const opts: [Preset, string][] = useMemo(
    () => [
      ["mtd", L("This month", "هذا الشهر")],
      ["last_month", L("Last month", "الشهر الماضي")],
      ["qtd", L("This quarter", "هذا الربع")],
      ["last_quarter", L("Last quarter", "الربع الماضي")],
      ["ytd", L("Year to date", "منذ بداية العام")],
      ["last_year", L("Last year", "العام الماضي")],
      ["12m", L("Last 12 months", "آخر 12 شهراً")],
      ["all", L("Since launch", "منذ الإطلاق")],
      ["custom", L("Custom dates", "تواريخ مخصصة")],
    ],
    [L],
  );
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select value={preset} onValueChange={(v) => onChange(v as Preset, v === "custom" ? period : presetPeriod(v as Preset))}>
        <SelectTrigger className="h-10 w-48 gap-2 rounded-xl border-cc-mist-200 bg-white text-[13px] font-semibold text-cc-ink-900 shadow-[0_1px_2px_rgba(10,41,40,0.04)] focus:ring-cc-green-500/30">
          <CalendarRange className="h-4 w-4 text-cc-green-600" />
          <SelectValue />
        </SelectTrigger>
        <SelectContent className="rounded-xl">
          {opts.map(([k, t]) => (
            <SelectItem key={k} value={k}>
              {t}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <div className="flex h-10 items-center gap-1 rounded-xl border border-cc-mist-200 bg-white px-1.5 text-xs text-cc-mist-400 shadow-[0_1px_2px_rgba(10,41,40,0.04)]">
        <input
          type="date"
          aria-label={L("From", "من")}
          className="cc-num h-8 w-[8.4rem] rounded-lg bg-transparent px-2 text-[12.5px] font-semibold text-cc-ink-900 outline-none focus:bg-cc-mist-50"
          value={period.from ?? ""}
          onChange={(e) => onChange("custom", { ...period, from: e.target.value })}
        />
        <span className="text-cc-mist-300">{rangeArrow()}</span>
        <input
          type="date"
          aria-label={L("To", "إلى")}
          className="cc-num h-8 w-[8.4rem] rounded-lg bg-transparent px-2 text-[12.5px] font-semibold text-cc-ink-900 outline-none focus:bg-cc-mist-50"
          value={period.to ?? ""}
          onChange={(e) => onChange("custom", { ...period, to: e.target.value })}
        />
      </div>
    </div>
  );
}
