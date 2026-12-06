import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Info, Lock } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell as RCell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { drillPath } from "../drill";
import { fmtDateTime, fmtUnit, toNum } from "../format";
import type { Chart, Kpi, KpiDefinition } from "../types";

export function useKpiDefs() {
  return useQuery({
    queryKey: ["control", "kpi-defs"],
    queryFn: () => capi<{ groups: { key: string; en: string; ar: string }[]; kpis: KpiDefinition[] }>("/kpis/"),
    staleTime: 10 * 60_000,
  });
}

const UNIT_SUFFIX: Record<string, [string, string]> = { days: ["days", "يوم"], hours: ["hours", "ساعة"] };

/** One KPI: value, comparison, definition / source / method / last update, and its records (G-04). */
export function KpiCard({ k, def, size = "md" }: { k: Kpi; def?: KpiDefinition; size?: "md" | "lg" }) {
  const { L, pick, lang } = useControl();
  const navigate = useNavigate();
  const to = drillPath(k.drill, pick(k));
  const unavailable = !k.restricted && (k.value === null || k.value === undefined);
  const ch = toNum(k.compare?.change_pct);
  const suffix = UNIT_SUFFIX[k.unit];
  return (
    <div
      className={cn(
        "group relative flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition",
        to && "cursor-pointer hover:-translate-y-0.5 hover:border-[#c9a227]/60 hover:shadow-md",
      )}
      onClick={() => to && navigate(to)}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="text-[12.5px] font-medium leading-snug text-slate-500">{pick(k)}</div>
        <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
          <span className="font-mono text-[10px] text-slate-300">{k.code}</span>
          {def && (
            <Popover>
              <PopoverTrigger asChild>
                <button className="rounded p-0.5 text-slate-300 hover:bg-slate-100 hover:text-slate-600" title={L("Definition", "التعريف")}>
                  <Info className="h-3.5 w-3.5" />
                </button>
              </PopoverTrigger>
              <PopoverContent className="w-80 text-xs" align="end">
                <div className="mb-2 text-sm font-semibold text-slate-800">
                  {pick(def)} <span className="font-mono text-[10px] text-slate-400">{def.code}</span>
                </div>
                <dl className="space-y-2">
                  <div>
                    <dt className="font-semibold text-slate-500">{L("Definition", "التعريف")}</dt>
                    <dd className="text-slate-700">{lang === "ar" ? def.definition_ar : def.definition_en}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-500">{L("Source", "المصدر")}</dt>
                    <dd className="text-slate-700">{lang === "ar" ? def.source_ar : def.source_en}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-500">{L("Calculation", "طريقة الحساب")}</dt>
                    <dd className="text-slate-700">{lang === "ar" ? def.method_ar : def.method_en}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-500">{L("Update", "التحديث")}</dt>
                    <dd className="text-slate-700">{lang === "ar" ? def.refresh_ar : def.refresh_en}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold text-slate-500">{L("Last computed", "آخر حساب")}</dt>
                    <dd className="text-slate-700">{fmtDateTime(k.computed_at)}</dd>
                  </div>
                </dl>
              </PopoverContent>
            </Popover>
          )}
        </div>
      </div>
      <div className="mt-3">
        {k.restricted ? (
          <div className="flex items-center gap-1.5 text-sm text-slate-400">
            <Lock className="h-4 w-4" />
            {L("Restricted for your role", "مقيد حسب صلاحيتك")}
          </div>
        ) : unavailable ? (
          <div className="text-sm font-medium text-slate-400" title={L("No data to compute this figure — this is not zero.", "لا توجد بيانات لحساب هذا الرقم — وهذا ليس صفراً.")}>
            {L("Unavailable", "غير متاح")}
          </div>
        ) : (
          <div className={cn("font-semibold tracking-tight text-[#0b1f3a] tabular-nums", size === "lg" ? "text-3xl" : "text-2xl")} dir="ltr" style={{ textAlign: lang === "ar" ? "right" : "left" }}>
            {fmtUnit(k.value, k.unit, true)}
            {suffix && <span className="ms-1 text-sm font-normal text-slate-400">{lang === "ar" ? suffix[1] : suffix[0]}</span>}
          </div>
        )}
        <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-slate-400">
          {k.compare && !k.restricted ? (
            <span className="inline-flex items-center gap-1">
              {ch !== null && ch !== 0 && (
                <span className={cn("inline-flex items-center font-semibold", ch > 0 ? "text-emerald-600" : "text-rose-600")}>
                  {ch > 0 ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}
                  {Math.abs(ch).toFixed(1)}%
                </span>
              )}
              <span>
                {L("vs", "مقابل")} {fmtUnit(k.compare.value, k.unit, true)}
              </span>
            </span>
          ) : (
            <span />
          )}
          {to && <span className="opacity-0 transition group-hover:opacity-100">{L("Open records →", "فتح السجلات ←")}</span>}
        </div>
      </div>
    </div>
  );
}

const PALETTE = ["#0f2744", "#c9a227", "#2f6db5", "#4fa38a", "#d9822b", "#8e6cc2", "#c0504d", "#5b8db8", "#9bbb59", "#7f7f7f"];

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
function WrapTick({ x = 0, y = 0, payload }: { x?: number; y?: number; payload?: { value: unknown } }) {
  const words = String(payload?.value ?? "").split(" ");
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    if (cur && (cur + " " + w).length > 16) {
      lines.push(cur);
      cur = w;
    } else cur = cur ? `${cur} ${w}` : w;
  }
  if (cur) lines.push(cur);
  const shown = lines.length > 2 ? [lines[0], clip(lines.slice(1).join(" "), 18)] : lines;
  return (
    <text x={x} y={y + 10} textAnchor="middle" fontSize={9} fill="#64748b">
      {shown.map((l, i) => (
        <tspan key={i} x={x} dy={i === 0 ? 0 : 12}>
          {l}
        </tspan>
      ))}
    </text>
  );
}

/** A dashboard chart: every bar / slice / point opens the records behind it (P-01). */
export function ChartCard({ c, height = 260 }: { c: Chart; height?: number }) {
  const { L, pick, lang } = useControl();
  const navigate = useNavigate();
  const main = c.series[0];
  const data = c.rows.map((r) => {
    const o: Record<string, unknown> = { name: rowLabel(r, lang, c.by), _drill: r.drill, share: r.share_pct };
    c.series.forEach((s) => (o[s.key] = toNum(r.values[s.key]) ?? 0));
    return o;
  });
  const go = (d: { _drill?: unknown; payload?: { _drill?: unknown } }) => {
    const dr = (d?._drill ?? d?.payload?._drill) as Parameters<typeof drillPath>[0];
    const to = drillPath(dr, pick(c));
    if (to) navigate(to);
  };
  const totalTo = drillPath(c.drill ?? null, pick(c));
  const fmt = (v: number, unit = main?.unit ?? "count") => fmtUnit(v, unit, true);
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-800">{pick(c)}</h3>
          {(c.note_en || c.note_ar) && <p className="mt-0.5 text-[11px] text-slate-400">{lang === "ar" ? c.note_ar : c.note_en}</p>}
        </div>
        {totalTo && (
          <button onClick={() => navigate(totalTo)} className="shrink-0 text-[11px] text-[#1d4f91] hover:underline">
            {L("All records", "كل السجلات")}
          </button>
        )}
      </div>
      {c.restricted ? (
        <div className="flex h-40 items-center justify-center gap-1.5 text-sm text-slate-400">
          <Lock className="h-4 w-4" /> {L("Restricted for your role", "مقيد حسب صلاحيتك")}
        </div>
      ) : data.length === 0 ? (
        <div className="flex h-40 items-center justify-center text-sm text-slate-400">{L("No records in this period.", "لا توجد سجلات في هذه الفترة.")}</div>
      ) : c.kind === "donut" ? (
        <div className="flex items-center gap-4" style={{ height }}>
          <div className="h-full flex-1" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data} dataKey={main.key} nameKey="name" innerRadius="55%" outerRadius="85%" paddingAngle={2} onClick={go} cursor="pointer">
                  {data.map((_, i) => (
                    <RCell key={i} fill={PALETTE[i % PALETTE.length]} />
                  ))}
                </Pie>
                <RTooltip formatter={(v: number) => fmt(v)} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <ul className="w-1/2 space-y-1 text-xs">
            {data.slice(0, 8).map((d, i) => (
              <li key={i} className="flex cursor-pointer items-center gap-2 rounded px-1 py-0.5 hover:bg-slate-50" onClick={() => go(d as { _drill?: unknown })}>
                <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: PALETTE[i % PALETTE.length] }} />
                <span className="flex-1 truncate text-slate-600">{String(d.name)}</span>
                <span className="tabular-nums text-slate-800">{fmt(d[main.key] as number)}</span>
                {d.share ? <span className="w-10 text-end tabular-nums text-slate-400">{String(d.share)}%</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <div style={{ height }} dir="ltr">
          <ResponsiveContainer width="100%" height="100%">
            {c.kind === "line" ? (
              <LineChart data={data} margin={{ top: 6, right: 8, left: 4, bottom: 4 }} onClick={(e) => e?.activePayload?.[0] && go(e.activePayload[0])}>
                <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} tickFormatter={(v) => fmt(v)} width={60} />
                <RTooltip formatter={(v: number, n: string) => fmt(v, c.series.find((s) => pick(s) === n || s.key === n)?.unit)} />
                {c.series.slice(0, 1).map((s, i) => (
                  <Line key={s.key} type="monotone" dataKey={s.key} name={pick(s)} stroke={PALETTE[i]} strokeWidth={2.5} dot={{ r: 3 }} activeDot={{ r: 6, cursor: "pointer" }} />
                ))}
              </LineChart>
            ) : (
              <BarChart data={data} margin={{ top: 6, right: 8, left: 4, bottom: data.length > 6 ? 36 : 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" vertical={false} />
                {data.length > 6 ? (
                  <XAxis dataKey="name" tick={{ fontSize: 10 }} tickFormatter={(v: string) => clip(String(v), 18)} interval={0} angle={-25} textAnchor="end" height={50} />
                ) : (
                  <XAxis dataKey="name" tick={<WrapTick />} interval={0} height={30} />
                )}
                <YAxis tick={{ fontSize: 10 }} tickFormatter={(v) => fmt(v)} width={60} />
                <RTooltip formatter={(v: number, n: string) => fmt(v, c.series.find((s) => pick(s) === n)?.unit)} />
                {c.series.filter((s) => s.unit === main.unit).slice(0, 2).map((s, i) => (
                  <Bar key={s.key} dataKey={s.key} name={pick(s)} fill={PALETTE[i === 0 ? 1 : 0]} radius={[5, 5, 0, 0]} cursor="pointer" onClick={go} />
                ))}
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
