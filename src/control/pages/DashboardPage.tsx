import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, FileDown, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { drillPath } from "../drill";
import { fmtDate, fmtDateTime, fmtNumber, fmtPct } from "../format";
import { ChartCard, KpiCard, useKpiDefs } from "../components/Kpi";
import { ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, sameLastYear, type Preset } from "../components/PeriodPicker";
import { useStartJob } from "../useJob";
import type { Chart, Drill, Kpi, Period } from "../types";

interface DashboardData {
  screen: string;
  code: string;
  en: string;
  ar: string;
  period: Period;
  kpis: Kpi[];
  charts: Chart[];
  counts?: { en: string; ar: string; value: number | null; drill: Drill }[];
  funnel?: { key: string; en: string; ar: string; value: number; conversion_pct: string | null; of_registered_pct: string | null; drill: Drill }[];
}

const INTRO: Record<string, [string, string]> = {
  summary: ["All the platform's numbers in one place. Every figure shows its definition and opens the records it counts.", "كل أرقام المنصة في مكان واحد. لكل رقم تعريفه ويفتح السجلات التي يحسبها."],
  sales: ["Primary sales, units, offering completion and collection — by property, channel and month.", "المبيعات الأولية والوحدات واكتمال الطرح والتحصيل — حسب العقار والقناة والشهر."],
  installments: ["Outstanding and overdue installments, default rate, ageing and expected collection.", "الأقساط المتبقية والمتأخرة ونسبة التعثر وأعمار الديون والتحصيل المتوقع."],
  liquidity: ["Secondary trading and the liquidity market: value, units, execution and settlement times.", "التداول الثانوي وسوق السيولة: القيمة والوحدات وأزمنة التنفيذ والتسوية."],
  revenue: ["Platform revenue and fees by source, separated from client money and payables.", "إيرادات المنصة والرسوم حسب المصدر، منفصلة عن أموال العملاء والمستحقات."],
  journey: ["Registration → verification → first deposit → first purchase → repeat purchase, with the conversion at each step.", "التسجيل ← التحقق ← أول إيداع ← أول شراء ← تكرار الشراء، مع نسبة التحويل في كل مرحلة."],
  geography: ["Sales and properties by property country, and investors by residence country — two separate views.", "المبيعات والعقارات حسب دولة العقار، والمستثمرون حسب دولة الإقامة — عرضان منفصلان."],
  concentration: ["How concentrated sales and holdings are in specific properties, developers or owners.", "مدى تركز المبيعات والحيازات في عقارات أو مطورين أو ملاك بعينهم."],
  secondary: ["Offers and completed trades between investors: value, units, execution and settlement times, and the fees earned.", "العروض والصفقات المكتملة بين المستثمرين: القيمة والوحدات وأزمنة التنفيذ والتسوية والرسوم المحققة."],
  secondary_analytics: ["How the secondary market behaves: execution time, traded prices and volume per property, installment positions.", "سلوك السوق الثانوي: زمن التنفيذ والأسعار المتداولة والحجم لكل عقار ومراكز التقسيط."],
  lp_market: ["Liquidity providers: what they bought, what they still hold, and the liquidity available to buy more.", "مزودو السيولة: ما اشتروه وما يحتفظون به والسيولة المتاحة لشراء المزيد."],
};

/** Market screens (M07 / M08) reuse this page; the executive summary actions stay on M01. */
const MARKET_LINKS: Record<string, { en: string; ar: string; to: string }[]> = {
  secondary: [
    { en: "Offers register", ar: "سجل العروض", to: "/control/s/M07-S2" },
    { en: "Trading analytics", ar: "تحليلات التداول", to: "/control/markets/secondary/analytics" },
    { en: "Secondary deals report (R-21)", ar: "تقرير صفقات السوق الثانوي (R-21)", to: "/control/reports/run/R-21" },
  ],
  secondary_analytics: [
    { en: "Offers register", ar: "سجل العروض", to: "/control/s/M07-S2" },
    { en: "Secondary market dashboard", ar: "لوحة السوق الثانوي", to: "/control/markets/secondary" },
  ],
  lp_market: [
    { en: "Providers register", ar: "سجل المزودين", to: "/control/s/M08-S2" },
    { en: "Incoming, executed & pending requests", ar: "الطلبات الواردة والمنفذة والمعلقة", to: "/control/s/M08-S5" },
    { en: "Provider account statement", ar: "كشف حساب المزود", to: "/control/reports/run/R-25" },
  ],
};

export default function DashboardPage({ screen: fixed }: { screen?: string } = {}) {
  const params = useParams();
  const screen = fixed ?? params.screen ?? "summary";
  const isExecutive = !MARKET_LINKS[screen];
  const { L, pick, can } = useControl();
  const navigate = useNavigate();
  const defs = useKpiDefs();
  const startJob = useStartJob();
  const [preset, setPreset] = useState<Preset>("mtd");
  const [period, setPeriod] = useState<Period>(presetPeriod("mtd"));
  const [cmpMode, setCmpMode] = useState<"previous" | "last_year" | "none">("previous");
  const [approving, setApproving] = useState(false);

  const compare = cmpMode === "none" ? undefined : cmpMode === "previous" ? "previous" : sameLastYear(period);
  const q = useQuery({
    queryKey: ["control", "dashboard", screen, period, compare],
    queryFn: () => capi<DashboardData>(`/dashboard/${screen}/`, { body: { period, compare } }),
  });
  const d = q.data;
  const defBy = Object.fromEntries((defs.data?.kpis ?? []).map((x) => [x.code, x]));

  const approve = async () => {
    setApproving(true);
    try {
      await capi("/history/approved/", { body: { report: "R-48", period, title: L(`Monthly executive report ${period.from} → ${period.to}`, `التقرير التنفيذي الشهري من ${fmtDate(period.from)} إلى ${fmtDate(period.to)}`) } });
      toast.success(L("Summary approved and archived with its figures and PDF.", "اعتُمد الملخص وأُرشف بأرقامه وملف PDF."), {
        action: { label: L("Open archive", "فتح الأرشيف"), onClick: () => navigate("/control/history/approved") },
      });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setApproving(false);
    }
  };

  return (
    <div>
      <PageHeader
        code={d?.code ?? "M01"}
        title={d ? pick(d) : L("Executive dashboard", "لوحة الإدارة التنفيذية")}
        intro={INTRO[screen] ? L(INTRO[screen][0], INTRO[screen][1]) : undefined}
        actions={
          <>
            {!isExecutive &&
              MARKET_LINKS[screen].map((x) => (
                <Button key={x.to} asChild variant="outline" size="sm" className="bg-white">
                  <Link to={x.to}>{L(x.en, x.ar)}</Link>
                </Button>
              ))}
            {isExecutive && can("export", "masked") && (
              <Button variant="outline" size="sm" className="gap-1.5 bg-white" onClick={() => startJob("/reports/R-48/export/", { format: "pdf", period })}>
                <FileDown className="h-4 w-4" />
                {L("PDF summary", "ملخص PDF")}
              </Button>
            )}
            {isExecutive && can("approve", "full") && can("numbers", "view") && (
              <Button size="sm" className="gap-1.5 bg-[#0f2744] hover:bg-[#163a63]" disabled={approving} onClick={approve}>
                {approving ? <Loader2 className="h-4 w-4 animate-spin" /> : <BadgeCheck className="h-4 w-4" />}
                {L("Approve summary", "اعتماد الملخص")}
              </Button>
            )}
          </>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200 bg-white/70 p-3">
        <PeriodPicker
          preset={preset}
          period={period}
          onChange={(p, per) => {
            setPreset(p);
            setPeriod(per);
          }}
        />
        <div className="flex items-center gap-2 text-xs text-slate-500">
          {L("Compare with", "المقارنة مع")}
          <Select value={cmpMode} onValueChange={(v) => setCmpMode(v as typeof cmpMode)}>
            <SelectTrigger className="h-9 w-48 bg-white text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="previous">{L("Previous period", "الفترة السابقة")}</SelectItem>
              <SelectItem value="last_year">{L("Same period last year", "نفس الفترة من العام الماضي")}</SelectItem>
              <SelectItem value="none">{L("No comparison", "بلا مقارنة")}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        {d && (
          <div className="ms-auto text-[11px] text-slate-400">
            {L("Computed live", "محسوبة مباشرة")} · {fmtDateTime(d.kpis[0]?.computed_at)}
          </div>
        )}
      </div>

      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} />}
      {d && (
        <div className="space-y-5">
          {d.counts && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-9">
              {d.counts.map((c, i) => {
                const to = drillPath(c.drill, pick(c));
                return (
                  <button
                    key={i}
                    onClick={() => to && navigate(to)}
                    className="rounded-xl border border-slate-200 bg-gradient-to-br from-white to-slate-50 p-3 text-start transition hover:border-[#c9a227]/60 hover:shadow-sm"
                  >
                    <div className="text-[11px] text-slate-500">{pick(c)}</div>
                    <div className="mt-1 text-xl font-semibold tabular-nums text-[#0b1f3a]">{c.value === null ? "—" : fmtNumber(c.value)}</div>
                  </button>
                );
              })}
            </div>
          )}

          <div className={cn("grid gap-3", d.kpis.length > 8 ? "sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6" : "sm:grid-cols-2 lg:grid-cols-4")}>
            {d.kpis.map((k) => (
              <KpiCard key={k.code} k={k} def={defBy[k.code]} />
            ))}
          </div>

          {d.funnel && d.funnel.length > 0 && <Funnel steps={d.funnel} />}

          {d.charts.length > 0 && (
            <div className="grid gap-4 lg:grid-cols-2">
              {d.charts.map((c) => (
                <ChartCard key={c.key} c={c} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Funnel({ steps }: { steps: NonNullable<DashboardData["funnel"]> }) {
  const { L, pick } = useControl();
  const navigate = useNavigate();
  const max = Math.max(1, ...steps.map((s) => Number(s.value) || 0));
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <h3 className="mb-1 text-sm font-semibold text-slate-800">{L("Investor journey funnel", "قمع رحلة المستثمر")}</h3>
      <p className="mb-4 text-[11px] text-slate-400">
        {L(
          "Investors registered in the period; each stage counts only those who also passed every earlier stage.",
          "المستثمرون المسجلون في الفترة؛ كل مرحلة تحسب فقط من اجتازوا كل المراحل السابقة.",
        )}
      </p>
      <div className="space-y-2">
        {steps.map((s, i) => {
          const w = Math.max(4, ((Number(s.value) || 0) / max) * 100);
          const to = drillPath(s.drill, pick(s));
          return (
            <div key={s.key} className="flex items-center gap-3">
              <div className="w-40 shrink-0 text-xs text-slate-600">{pick(s)}</div>
              <button className="group relative h-9 flex-1 rounded-lg bg-slate-50 text-start" onClick={() => to && navigate(to)}>
                <div
                  className="flex h-full items-center rounded-lg px-3 text-sm font-semibold text-white transition group-hover:brightness-110"
                  style={{ width: `${w}%`, background: `linear-gradient(90deg, #0f2744, ${i % 2 ? "#2f6db5" : "#1d4f91"})` }}
                >
                  {fmtNumber(s.value)}
                </div>
              </button>
              <div className="w-28 shrink-0 text-end text-[11px] text-slate-500">
                {i > 0 && (
                  <>
                    <div className="font-semibold text-[#9a7a12]">{s.conversion_pct === null ? "—" : fmtPct(s.conversion_pct)}</div>
                    <div>{L("of previous step", "من المرحلة السابقة")}</div>
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
