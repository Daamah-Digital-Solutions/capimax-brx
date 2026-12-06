import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { KpiCard, useKpiDefs } from "../components/Kpi";
import { ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import type { Kpi, Period } from "../types";

/** The 36 approved KPIs (§06), grouped, each with definition, source, method, update and records. */
export default function KpisPage() {
  const { L, pick } = useControl();
  const defs = useKpiDefs();
  const [preset, setPreset] = useState<Preset>("mtd");
  const [period, setPeriod] = useState<Period>(presetPeriod("mtd"));
  const vals = useQuery({
    queryKey: ["control", "kpis-all", period],
    queryFn: () => capi<Kpi[]>("/kpis/compute/", { body: { period, compare: "previous" } }),
  });
  const by = Object.fromEntries((vals.data ?? []).map((k) => [k.code, k]));
  return (
    <div>
      <PageHeader
        code="M01"
        title={L("All 36 KPIs & definitions", "المؤشرات الـ36 وتعريفاتها")}
        intro={L(
          "Every approved indicator with its definition, source, calculation and update time. Click a value to open the records behind it.",
          "كل مؤشر معتمد بتعريفه ومصدره وطريقة حسابه ووقت تحديثه. اضغط على القيمة لفتح السجلات المكوّنة لها.",
        )}
      />
      <div className="mb-5 rounded-2xl border border-slate-200 bg-white/70 p-3">
        <PeriodPicker preset={preset} period={period} onChange={(a, b) => { setPreset(a); setPeriod(b); }} />
      </div>
      {(defs.isLoading || vals.isLoading) && <Loading />}
      {(defs.error || vals.error) && <ErrorBox error={defs.error || vals.error} />}
      {defs.data && vals.data && (
        <div className="space-y-6">
          {defs.data.groups.map((g) => (
            <section key={g.key}>
              <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[#9a7a12]">{pick(g)}</h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
                {defs.data.kpis
                  .filter((d) => d.group === g.key)
                  .map((d) => (by[d.code] ? <KpiCard key={d.code} k={by[d.code]} def={d} /> : null))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
