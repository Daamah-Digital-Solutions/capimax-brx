import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Info, Lock, Minus } from "lucide-react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell as RCell, Pie, PieChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { bi, drillPath } from "../drill";
import { fmtDateTime, fmtUnit, toNum } from "../format";
import type { Chart, ChartRow, Kpi, KpiDefinition } from "../types";

export function useKpiDefs() {
  return useQuery({
    queryKey: ["control", "kpi-defs"],
    queryFn: () => capi<{ groups: { key: string; en: string; ar: string }[]; kpis: KpiDefinition[] }>("/kpis/"),
    staleTime: 10 * 60_000,
  });
}

const UNIT_SUFFIX: Record<string, [string, string]> = { days: ["days", "يوم"], hours: ["hours", "ساعة"] };
const EXTRA_UNIT: Record<string, [string, string]> = { count: ["records", "سجل"] };

/** The definition popover of a KPI (G-04): definition, source, calculation, update, last computed. */
function Definition({ k, def, dark }: { k: Kpi; def: KpiDefinition; dark?: boolean }) {
  const { L, pick, lang } = useControl();
  const rows: [string, string][] = [
    [L("Definition", "التعريف"), lang === "ar" ? def.definition_ar : def.definition_en],
    [L("Source", "المصدر"), lang === "ar" ? def.source_ar : def.source_en],
    [L("Calculation", "طريقة الحساب"), lang === "ar" ? def.method_ar : def.method_en],
    [L("Update", "التحديث"), lang === "ar" ? def.refresh_ar : def.refresh_en],
    [L("Last computed", "آخر حساب"), fmtDateTime(k.computed_at)],
  ];
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          onClick={(e) => e.stopPropagation()}
          className={cn(
            "rounded-full p-1 transition",
            dark ? "text-white/40 hover:bg-white/10 hover:text-white" : "text-cc-mist-300 hover:bg-cc-mist-100 hover:text-cc-ink-900",
          )}
          title={L("Definition", "التعريف")}
        >
          <Info className="h-3.5 w-3.5" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-[22rem] rounded-2xl border-cc-mist-200 p-0 shadow-xl" align="end" onClick={(e) => e.stopPropagation()}>
        <div className="border-b border-cc-mist-100 px-4 py-3">
          <div className="text-[11px] font-semibold text-cc-green-600" dir="ltr">
            {def.code}
          </div>
          <div className="text-sm font-bold text-cc-ink-900">{pick(def)}</div>
        </div>
        <dl className="space-y-2.5 px-4 py-3 text-[12.5px]">
          {rows.map(([t, v]) => (
            <div key={t}>
              <dt className="text-[11px] font-semibold uppercase tracking-wide text-cc-mist-400 rtl:tracking-normal">{t}</dt>
              <dd className="mt-0.5 leading-relaxed text-cc-mist-700">{v}</dd>
            </div>
          ))}
        </dl>
      </PopoverContent>
    </Popover>
  );
}

function Delta({ ch, dark }: { ch: number | null; dark?: boolean }) {
  if (ch === null) return null;
  const up = ch > 0;
  const flat = ch === 0;
  const Icon = flat ? Minus : up ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={cn(
        "cc-num inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5 text-[11px] font-bold",
        flat
          ? dark
            ? "bg-white/10 text-white/70"
            : "bg-cc-mist-100 text-cc-mist-500"
          : up
            ? dark
              ? "bg-cc-green-500/20 text-cc-green-300"
              : "bg-cc-green-100 text-cc-green-700"
            : dark
              ? "bg-[#f87171]/15 text-[#fca5a5]"
              : "bg-cc-red-100 text-cc-red-600",
      )}
      dir="ltr"
    >
      <Icon className="h-3 w-3" />
      {Math.abs(ch).toFixed(1)}%
    </span>
  );
}

/** One KPI: value, comparison, definition / source / method / last update, and its records (G-04).
 *  `variant="hero"` is the large white-on-ink tile of the executive band. */
export function KpiCard({ k, def, size = "md", variant = "card", eyebrow }: { k: Kpi; def?: KpiDefinition; size?: "md" | "lg"; variant?: "card" | "hero"; eyebrow?: string }) {
  const { L, pick, lang } = useControl();
  const navigate = useNavigate();
  const to = drillPath(k.drill, bi(k));
  const unavailable = !k.restricted && (k.value === null || k.value === undefined);
  const ch = toNum(k.compare?.change_pct);
  const suffix = UNIT_SUFFIX[k.unit];
  const dark = variant === "hero";
  const extra = k.extra && k.extra.value !== null && k.extra.value !== undefined ? k.extra : null;
  return (
    <div
      className={cn(
        "group relative flex min-h-[132px] flex-col justify-between rounded-[18px] p-5",
        dark ? "border border-white/10 bg-white/[0.04] backdrop-blur transition hover:bg-white/[0.07]" : "cc-card",
        to && (dark ? "cursor-pointer" : "cc-lift cursor-pointer"),
      )}
      onClick={() => to && navigate(to)}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          {eyebrow && <div className="mb-1 text-[10.5px] font-bold uppercase tracking-[0.12em] text-cc-green-600 rtl:tracking-normal">{eyebrow}</div>}
          <div className={cn("text-[13px] font-semibold leading-snug", dark ? "text-white/70" : "text-cc-mist-600")}>{pick(k)}</div>
        </div>
        <div className="-me-1 -mt-1 flex shrink-0 items-center">
          {k.mode === "stock" && (
            <span
              className={cn(
                "me-1 rounded-full px-1.5 py-0.5 text-[10px] font-semibold",
                dark ? "bg-white/10 text-white/60" : "bg-cc-mist-100 text-cc-mist-500",
              )}
              title={L("Current position — the period does not apply.", "الموقف الحالي — لا تنطبق الفترة.")}
            >
              {L("Now", "الآن")}
            </span>
          )}
          {def && <Definition k={k} def={def} dark={dark} />}
        </div>
      </div>
      <div className="mt-4">
        {k.restricted ? (
          <div className={cn("flex items-center gap-1.5 text-sm", dark ? "text-white/50" : "text-cc-mist-400")}>
            <Lock className="h-4 w-4" />
            {L("Restricted for your role", "مقيد حسب صلاحيتك")}
          </div>
        ) : unavailable ? (
          <div
            className={cn("text-[15px] font-semibold", dark ? "text-white/45" : "text-cc-mist-400")}
            title={
              k.scope_not_applied?.length
                ? L("This figure cannot be broken down by the chosen scope.", "لا يمكن تقسيم هذا الرقم حسب النطاق المختار.")
                : k.unavailable_en
                  ? L(k.unavailable_en, k.unavailable_ar ?? k.unavailable_en)
                  : L("No data to compute this figure — this is not zero.", "لا توجد بيانات لحساب هذا الرقم — وهذا ليس صفراً.")
            }
          >
            {k.scope_not_applied?.length ? L("Not available in this scope", "غير متاح في هذا النطاق") : L("Unavailable", "غير متاح")}
            {k.unavailable_en && !k.scope_not_applied?.length && (
              <div className={cn("mt-1 text-[11px] font-normal leading-snug", dark ? "text-white/45" : "text-cc-mist-400")}>
                {L(k.unavailable_en, k.unavailable_ar ?? k.unavailable_en)}
              </div>
            )}
          </div>
        ) : (
          <div
            className={cn(
              "cc-num font-extrabold leading-none",
              dark ? "text-white" : "text-cc-ink-900",
              size === "lg" || dark ? "text-[34px]" : "text-[28px]",
            )}
            dir="ltr"
            style={{ textAlign: lang === "ar" ? "right" : "left" }}
          >
            {fmtUnit(k.value, k.unit, true)}
            {suffix && <span className={cn("ms-1.5 text-sm font-semibold", dark ? "text-white/50" : "text-cc-mist-400")}>{lang === "ar" ? suffix[1] : suffix[0]}</span>}
          </div>
        )}
        <div className={cn("mt-3 flex min-h-[20px] flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px]", dark ? "text-white/50" : "text-cc-mist-400")}>
          {k.compare && !k.restricted && !unavailable ? (
            <>
              <Delta ch={ch} dark={dark} />
              <span>
                {L("vs", "مقابل")} <span className="cc-num">{fmtUnit(k.compare.value, k.unit, true)}</span>
              </span>
            </>
          ) : null}
          {k.unit === "percent" && !k.restricted && !unavailable && k.numerator != null && k.denominator != null && (
            <span title={L("Numerator ÷ denominator behind this rate", "البسط ÷ المقام وراء هذه النسبة")}>
              <span className="cc-num">{fmtUnit(k.numerator, k.numerator_unit === "money" ? "money" : "number", true)}</span> {L("of", "من")}{" "}
              <span className="cc-num">{fmtUnit(k.denominator, k.denominator_unit === "money" ? "money" : "number", true)}</span>
            </span>
          )}
          {extra && !k.restricted && (
            <span>
              <span className="cc-num">{fmtUnit(extra.value, extra.unit, true)}</span> {extra.en ? (lang === "ar" ? extra.ar : extra.en) : EXTRA_UNIT[extra.unit] ? (lang === "ar" ? EXTRA_UNIT[extra.unit][1] : EXTRA_UNIT[extra.unit][0]) : ""}
            </span>
          )}
          {to && (
            <span className={cn("ms-auto font-semibold opacity-0 transition group-hover:opacity-100", dark ? "text-cc-green-300" : "text-cc-green-600")}>
              {L("Open records", "فتح السجلات")} <span className="rtl:hidden">→</span>
              <span className="ltr:hidden">←</span>
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

/** Chart colours: brand ink and green first, then their family, then quiet neutrals. */
export const PALETTE = ["#2FAD6F", "#0A2928", "#86D5AE", "#1F5A56", "#52C08A", "#9AA8A5", "#BDE9D2", "#3F8F86", "#CBD4D1", "#164643"];

function rowLabel(r: Chart["rows"][number], lang: string, by?: string) {
  const v = lang === "ar" ? r.label_ar : r.label_en;
  if (v === null || v === undefined || v === "") return lang === "ar" ? "(غير محدد)" : "(none)";
  const s = String(v);
  if (by?.startsWith("period:month") && /^\d{4}-\d{2}-\d{2}T/.test(s)) {
    // The bucket's own calendar month (read from the text, in UTC) — never shifted by the
    // viewer's time zone (1 Nov 00:00 UTC is still 31 Oct west of Greenwich).
    const d = new Date(Date.UTC(Number(s.slice(0, 4)), Number(s.slice(5, 7)) - 1, 1));
    return d.toLocaleDateString(lang === "ar" ? "ar-EG-u-nu-latn" : "en-GB", { month: "short", year: "2-digit", timeZone: "UTC" });
  }
  return s;
}

function clip(s: string, n: number) {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

/** An axis label that wraps onto two lines ("الإمارات العربية / المتحدة") instead of running into its neighbour. */
function WrapTick({ x = 0, y = 0, payload, width, visibleTicksCount }: { x?: number; y?: number; payload?: { value: unknown }; width?: number; visibleTicksCount?: number }) {
  // each label gets its bar's slot: wrapped to fit it, or tilted when the slot is too narrow
  // (a narrow card) — never run into the next label
  const slot = width && visibleTicksCount ? width / visibleTicksCount : 120;
  const text = String(payload?.value ?? "");
  if (slot < 64) {
    return (
      <text x={x} y={y + 10} textAnchor="end" fontSize={10.5} fill="#6B7B78" transform={`rotate(-35, ${x}, ${y + 10})`}>
        {clip(text, 16)}
      </text>
    );
  }
  const max = Math.max(6, Math.min(16, Math.floor(slot / 6.6)));
  const words = text.split(" ");
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    if (cur && (cur + " " + w).length > max) {
      lines.push(cur);
      cur = w;
    } else cur = cur ? `${cur} ${w}` : w;
  }
  if (cur) lines.push(cur);
  const shown = (lines.length > 2 ? [lines[0], lines.slice(1).join(" ")] : lines).map((l) => clip(l, max + 1));
  return (
    <text x={x} y={y + 12} textAnchor="middle" fontSize={11} fill="#6B7B78">
      {shown.map((l, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : 13}>
          {l}
        </tspan>
      ))}
    </text>
  );
}

function TooltipCard({ active, payload, label, fmt }: { active?: boolean; payload?: { name: string; value: number; color?: string; payload?: Record<string, unknown> }[]; label?: string; fmt: (v: number, name?: string) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-cc-mist-200 bg-white px-3 py-2 text-[12px] shadow-xl">
      <div className="mb-1 font-semibold text-cc-ink-900">{label ?? String(payload[0]?.payload?.name ?? "")}</div>
      {payload.map((p, i) => (
        <div key={i} className="flex items-center gap-2 text-cc-mist-600">
          <span className="h-2 w-2 rounded-full" style={{ background: p.color ?? PALETTE[i] }} />
          <span className="flex-1">{p.name}</span>
          <span className="cc-num font-bold text-cc-ink-900">{fmt(p.value, p.name)}</span>
        </div>
      ))}
    </div>
  );
}

const AXIS = { fontSize: 11, fill: "#9AA8A5" };

/** A dashboard chart: every bar / slice / point opens the records behind it (P-01). */
export function ChartCard({ c, height = 260, className }: { c: Chart; height?: number; className?: string }) {
  const { L, pick, lang } = useControl();
  const navigate = useNavigate();
  const main = c.series[0];
  const allRows = c.rows.map((r) => {
    const o: Record<string, unknown> = { name: rowLabel(r, lang, c.by), _drill: r.drill, _sd: r.series_drill, share: r.share_pct };
    // an average over no records is empty, not 0: left as a gap so the line never reads "0 hours" for a
    // month with no deals; a sum or count of nothing is 0
    c.series.forEach((s) => (o[s.key] = toNum(r.values[s.key]) ?? (s.fn === "avg" ? null : 0)));
    return o;
  });
  // A time series starts at its first month with activity (a long "since launch" range would
  // otherwise draw years of empty months), and one with no activity at all shows the empty state.
  // Display only — totals and the records behind each point are unchanged.
  const isTime = !!c.by?.startsWith("period:");
  // An average is empty (null) in a month with no records, so a month whose average is 0 still had
  // activity (e.g. deals executed within minutes); a sum or count of 0 had none.
  const active = (r: ChartRow) =>
    c.series.some((s) => {
      const v = r.values[s.key];
      return v !== null && v !== undefined && (s.fn === "avg" || Number(v) !== 0);
    });
  const first = isTime ? c.rows.findIndex(active) : 0;
  const data = isTime ? (first < 0 ? [] : allRows.slice(Math.max(0, first - 1))) : allRows;
  // never more than ~12 labels on a time axis, so they cannot run into each other
  const tickEvery = isTime && data.length > 12 ? Math.ceil(data.length / 12) - 1 : 0;
  const go = (d: { _drill?: unknown; _sd?: Record<string, unknown>; payload?: { _drill?: unknown; _sd?: Record<string, unknown> } }, series?: string) => {
    const sd = d?._sd ?? d?.payload?._sd;
    const dr = ((series && sd?.[series]) ?? d?._drill ?? d?.payload?._drill) as Parameters<typeof drillPath>[0];
    const to = drillPath(dr, bi(c));
    if (to) navigate(to);
  };
  const totalTo = drillPath(c.drill ?? c.series_drill?.[main?.key ?? ""] ?? null, bi(c));
  const fmt = (v: number, unit = main?.unit ?? "count") => fmtUnit(v, unit, true);
  // axis ticks: short ($1.8K, 12K) so they never clip
  const axis = (v: number) => {
    const unit = main?.unit ?? "count";
    if (unit === "percent") return `${v}%`;
    // small values keep two decimals so a tick never reads "0.8" for 0.75
    const s = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: Math.abs(v) < 10 ? 2 : 1 }).format(v);
    return unit === "money" ? `$${s}` : s;
  };
  const unitOf = (name?: string) => c.series.find((s) => pick(s) === name || s.key === name)?.unit;
  const gid = `g-${c.key}`;
  return (
    <section className={cn("cc-card flex flex-col p-5", className)}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[15px] font-bold text-cc-ink-900">{pick(c)}</h3>
          {(c.note_en || c.note_ar) && <p className="mt-0.5 text-[12px] text-cc-mist-400">{lang === "ar" ? c.note_ar : c.note_en}</p>}
        </div>
        {totalTo && (
          <button
            onClick={() => navigate(totalTo)}
            className="shrink-0 rounded-full border border-cc-mist-200 px-2.5 py-1 text-[11.5px] font-semibold text-cc-mist-600 transition hover:border-cc-green-300 hover:text-cc-green-700"
          >
            {L("All records", "كل السجلات")}
          </button>
        )}
      </div>
      {c.restricted ? (
        <div className="flex h-40 items-center justify-center gap-1.5 text-sm text-cc-mist-400">
          <Lock className="h-4 w-4" /> {L("Restricted for your role", "مقيد حسب صلاحيتك")}
        </div>
      ) : data.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 py-10 text-sm text-cc-mist-400">
          <div className="flex h-16 items-end gap-1.5 opacity-60">
            {[30, 55, 40, 70, 48].map((h, i) => (
              <span key={i} className="w-3 rounded-t bg-cc-mist-200" style={{ height: `${h}%` }} />
            ))}
          </div>
          {L("No records in this period.", "لا توجد سجلات في هذه الفترة.")}
        </div>
      ) : c.kind === "donut" ? (
        <div className="flex flex-col items-center gap-4 sm:flex-row" style={{ minHeight: height }}>
          <div className="relative h-[220px] w-full sm:w-1/2" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data} dataKey={main.key} nameKey="name" innerRadius="62%" outerRadius="92%" paddingAngle={2} stroke="none" onClick={(d) => go(d)} cursor="pointer">
                  {data.map((_, i) => (
                    <RCell key={i} fill={PALETTE[i % PALETTE.length]} />
                  ))}
                </Pie>
                <RTooltip content={<TooltipCard fmt={(v) => fmt(v)} />} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="w-full space-y-1 text-[12.5px] sm:w-1/2">
            {data.slice(0, 8).map((d, i) => (
              <li key={i} className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2 py-1.5 transition hover:bg-cc-mist-50" onClick={() => go(d as { _drill?: unknown })}>
                <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />
                <span className="flex-1 truncate text-cc-mist-600">{String(d.name)}</span>
                <span className="cc-num font-bold text-cc-ink-900">{fmt(d[main.key] as number)}</span>
                {d.share ? <span className="cc-num w-12 text-end text-cc-mist-400">{String(d.share)}%</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <div>
        <div style={{ height }} dir="ltr">
          <ResponsiveContainer width="100%" height="100%">
            {c.kind === "line" ? (
              <AreaChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 4 }} onClick={(e) => e?.activePayload?.[0] && go(e.activePayload[0])}>
                <defs>
                  <linearGradient id={gid} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#2FAD6F" stopOpacity={0.32} />
                    <stop offset="100%" stopColor="#2FAD6F" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#EEF2F1" vertical={false} />
                {/* in a narrow card, month labels that would run into each other are skipped */}
                <XAxis dataKey="name" tick={AXIS} axisLine={false} tickLine={false} interval={tickEvery || "preserveStartEnd"} minTickGap={14} />
                <YAxis tick={AXIS} axisLine={false} tickLine={false} tickFormatter={axis} width={52} />
                <RTooltip cursor={{ stroke: "#BDE9D2", strokeWidth: 2 }} content={<TooltipCard fmt={(v, n) => fmt(v, unitOf(n))} />} />
                {c.series.slice(0, 1).map((s) => (
                  <Area
                    key={s.key}
                    type="monotone"
                    dataKey={s.key}
                    name={pick(s)}
                    stroke="#2FAD6F"
                    strokeWidth={2.5}
                    fill={`url(#${gid})`}
                    dot={data.length <= 24 ? { r: 3, stroke: "#fff", strokeWidth: 1.5, fill: "#2FAD6F" } : false}
                    activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2, fill: "#0A2928", cursor: "pointer" }}
                  />
                ))}
              </AreaChart>
            ) : (
              <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: data.length > 6 && !isTime ? 36 : 8 }} barCategoryGap="28%">
                <CartesianGrid stroke="#EEF2F1" vertical={false} />
                {data.length > 6 && !isTime ? (
                  <XAxis dataKey="name" tick={AXIS} axisLine={false} tickLine={false} tickFormatter={(v: string) => clip(String(v), 18)} interval={0} angle={-25} textAnchor="end" height={50} />
                ) : (
                  <XAxis dataKey="name" tick={<WrapTick />} axisLine={false} tickLine={false} interval={tickEvery} height={data.length > 3 && !isTime ? 56 : 34} />
                )}
                <YAxis tick={AXIS} axisLine={false} tickLine={false} tickFormatter={axis} width={52} />
                <RTooltip cursor={{ fill: "#F1F4F3" }} content={<TooltipCard fmt={(v, n) => fmt(v, unitOf(n))} />} />
                {c.stacked
                  ? c.series.map((s, i) => (
                      <Bar key={s.key} dataKey={s.key} name={pick(s)} stackId="a" fill={PALETTE[i % PALETTE.length]} radius={i === c.series.length - 1 ? [6, 6, 0, 0] : [0, 0, 0, 0]} maxBarSize={44} cursor="pointer" onClick={(d) => go(d, s.key)} />
                    ))
                  : c.series
                      .filter((s) => s.unit === main.unit)
                      .slice(0, 2)
                      .map((s, i) => (
                        <Bar key={s.key} dataKey={s.key} name={pick(s)} fill={i === 0 ? "#2FAD6F" : "#0A2928"} radius={[6, 6, 0, 0]} maxBarSize={44} cursor="pointer" onClick={(d) => go(d, s.key)} />
                      ))}
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>
          {c.stacked && c.series.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-[11.5px] text-cc-mist-600">
              {c.series.map((s, i) => (
                <span key={s.key} className="inline-flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-sm" style={{ background: PALETTE[i % PALETTE.length] }} />
                  {pick(s)}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
