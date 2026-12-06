import { useMemo } from "react";
import { CalendarRange } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useControl } from "../ControlContext";
import { isoDate, rangeArrow } from "../format";
import type { Period } from "../types";

export type Preset = "mtd" | "last_month" | "qtd" | "last_quarter" | "ytd" | "last_year" | "12m" | "all" | "custom";

export function presetPeriod(p: Preset, today = new Date()): Period {
  const y = today.getFullYear();
  const m = today.getMonth();
  const q0 = Math.floor(m / 3) * 3;
  switch (p) {
    case "mtd":
      return { from: isoDate(new Date(y, m, 1)), to: isoDate(today) };
    case "last_month":
      return { from: isoDate(new Date(y, m - 1, 1)), to: isoDate(new Date(y, m, 0)) };
    case "qtd":
      return { from: isoDate(new Date(y, q0, 1)), to: isoDate(today) };
    case "last_quarter":
      return { from: isoDate(new Date(y, q0 - 3, 1)), to: isoDate(new Date(y, q0, 0)) };
    case "ytd":
      return { from: isoDate(new Date(y, 0, 1)), to: isoDate(today) };
    case "last_year":
      return { from: isoDate(new Date(y - 1, 0, 1)), to: isoDate(new Date(y - 1, 11, 31)) };
    case "12m":
      return { from: isoDate(new Date(y, m - 11, 1)), to: isoDate(today) };
    case "all":
      return { from: "2020-01-01", to: isoDate(today) };
    default:
      return { from: isoDate(new Date(y, m, 1)), to: isoDate(today) };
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
        <SelectTrigger className="h-9 w-44 gap-1.5 bg-white text-sm">
          <CalendarRange className="h-4 w-4 text-[#c9a227]" />
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {opts.map(([k, t]) => (
            <SelectItem key={k} value={k}>
              {t}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <div className="flex items-center gap-1 text-xs text-slate-500">
        <Input type="date" className="h-9 w-[8.5rem] bg-white text-xs" value={period.from ?? ""} onChange={(e) => onChange("custom", { ...period, from: e.target.value })} />
        <span>{rangeArrow()}</span>
        <Input type="date" className="h-9 w-[8.5rem] bg-white text-xs" value={period.to ?? ""} onChange={(e) => onChange("custom", { ...period, to: e.target.value })} />
      </div>
    </div>
  );
}
