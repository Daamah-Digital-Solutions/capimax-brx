import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, BadgeCheck, ChevronDown, FileDown, FileSpreadsheet, FileText, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { bi, drillPath } from "../drill";
import { fmtDate, fmtDateTime, fmtNumber, fmtPct } from "../format";
import { ChartCard, KpiCard, useKpiDefs } from "../components/Kpi";
import { Btn, BtnLink, ErrorBox, Loading, PageHeader, SectionTitle } from "../components/Page";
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
  secondary: ["Offers and completed trades between investors: value, units, completed deals, the fees earned, unique sellers and buyers, and the time from offer to execution.", "العروض والصفقات المكتملة بين المستثمرين: القيمة والوحدات والصفقات المكتملة والرسوم المحققة والبائعون والمشترون دون تكرار، والمدة من العرض حتى التنفيذ."],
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

/** The headline figures of a screen, shown large in the brand band. */
const HERO: Record<string, string[]> = {
  summary: ["K-07", "K-13", "K-25", "K-27"],
};

const SAVE_KEY = "cc.dashboard.period";

function readSaved(): { preset: Preset; period: Period; cmp: "previous" | "last_year" | "none" } | null {
  try {
    const v = JSON.parse(sessionStorage.getItem(SAVE_KEY) || "null");
    return v && v.preset && v.period ? v : null;
  } catch {
    return null;
  }
}

export default function DashboardPage({ screen: fixed }: { screen?: string } = {}) {
  const params = useParams();
  const screen = fixed ?? params.screen ?? "summary";
  const isExecutive = !MARKET_LINKS[screen];
  const { L, pick, can, lang } = useControl();
  const navigate = useNavigate();
  const defs = useKpiDefs();
  const startJob = useStartJob();
  // The period and comparison follow the user from one dashboard to the next (this browser tab only).
  const saved = readSaved();
  const [preset, setPresetRaw] = useState<Preset>(saved?.preset ?? "mtd");
  const [period, setPeriodRaw] = useState<Period>(saved ? (saved.preset === "custom" ? saved.period : presetPeriod(saved.preset)) : presetPeriod("mtd"));
  const [cmpMode, setCmpModeRaw] = useState<"previous" | "last_year" | "none">(saved?.cmp ?? "previous");
  const persist = (p: Preset, per: Period, c: typeof cmpMode) => {
    try {
      sessionStorage.setItem(SAVE_KEY, JSON.stringify({ preset: p, period: per, cmp: c }));
    } catch {
      /* private mode: just not remembered */
    }
  };
  const choose = (p: Preset, per: Period) => {
    setPresetRaw(p);
    setPeriodRaw(per);
    persist(p, per, cmpMode);
  };
  const setCmpMode = (c: typeof cmpMode) => {
    setCmpModeRaw(c);
    persist(preset, period, c);
  };
  const [approving, setApproving] = useState(false);

  const compare = cmpMode === "none" ? undefined : cmpMode === "previous" ? "previous" : sameLastYear(period);
  const q = useQuery({
    queryKey: ["control", "dashboard", screen, period, compare],
    queryFn: () => capi<DashboardData>(`/dashboard/${screen}/`, { body: { period, compare } }),
  });
  const d = q.data;
  const defBy = Object.fromEntries((defs.data?.kpis ?? []).map((x) => [x.code, x]));
  const groupName = Object.fromEntries((defs.data?.groups ?? []).map((g) => [g.key, g]));

  const heroCodes = HERO[screen] ?? (d?.kpis ?? []).slice(0, Math.min(4, (d?.kpis.length ?? 0) > 4 ? 4 : 2)).map((k) => k.code);
  const hero = (d?.kpis ?? []).filter((k) => heroCodes.includes(k.code)).sort((a, b) => heroCodes.indexOf(a.code) - heroCodes.indexOf(b.code));
  const rest = (d?.kpis ?? []).filter((k) => !heroCodes.includes(k.code));
  const groups: { key: string; kpis: Kpi[] }[] = [];
  for (const k of rest) {
    const g = groups.find((x) => x.key === k.group);
    if (g) g.kpis.push(k);
    else groups.push({ key: k.group, kpis: [k] });
  }

  const approve = async () => {
    setApproving(true);
    try {
      const body =
        screen === "summary"
          ? { report: "R-48", period, title: L(`Monthly executive report ${period.from} → ${period.to}`, `التقرير التنفيذي الشهري من ${fmtDate(period.from)} إلى ${fmtDate(period.to)}`) }
          : { dashboard: screen, period };
      await capi("/history/approved/", { body });
      toast.success(L("Approved and archived with its figures and PDF.", "اعتُمد وأُرشف بأرقامه وملف PDF."), {
        action: { label: L("Open archive", "فتح الأرشيف"), onClick: () => navigate("/control/history/approved") },
      });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setApproving(false);
    }
  };
  const exportScreen = (file_format: "pdf" | "xlsx" | "csv") => startJob(`/dashboard/${screen}/export/`, { file_format, period, lang });

  return (
    <div>
      <PageHeader
        code={d?.code ?? "M01"}
        title={d ? pick(d) : L("Executive dashboard", "لوحة الإدارة التنفيذية")}
        intro={INTRO[screen] ? L(INTRO[screen][0], INTRO[screen][1]) : undefined}
        actions={
          <>
            {can("export", "masked") && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Btn variant="secondary">
                    <FileDown className="h-4 w-4" />
                    {L("Export", "تصدير")}
                    <ChevronDown className="h-3.5 w-3.5 opacity-60" />
                  </Btn>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-60 rounded-xl">
                  <DropdownMenuLabel className="text-[11px] font-semibold uppercase tracking-wide text-cc-mist-400 rtl:tracking-normal">{L("This screen", "هذه الشاشة")}</DropdownMenuLabel>
                  <DropdownMenuItem onClick={() => exportScreen("pdf")} className="gap-2">
                    <FileText className="h-4 w-4 text-cc-green-600" /> PDF
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => exportScreen("xlsx")} className="gap-2">
                    <FileSpreadsheet className="h-4 w-4 text-cc-green-600" /> Excel
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => exportScreen("csv")} className="gap-2">
                    <FileSpreadsheet className="h-4 w-4 text-cc-mist-400" /> CSV
                  </DropdownMenuItem>
                  {screen === "summary" && (
                    <>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem onClick={() => startJob("/reports/R-48/export/", { format: "pdf", period })} className="gap-2">
                        <FileText className="h-4 w-4 text-cc-ink-900" /> {L("Monthly executive report (R-48)", "التقرير التنفيذي الشهري (R-48)")}
                      </DropdownMenuItem>
                    </>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
            {isExecutive && can("approve", "full") && can("numbers", "view") && (
              <Btn variant="primary" disabled={approving} onClick={approve}>
                {approving ? <Loader2 className="h-4 w-4 animate-spin" /> : <BadgeCheck className="h-4 w-4" />}
                {L("Approve & archive", "اعتماد وأرشفة")}
              </Btn>
            )}
          </>
        }
      />

      {/* filters */}
      <div className="cc-rise mb-6 flex flex-wrap items-center gap-3">
        <PeriodPicker
          preset={preset}
          period={period}
          onChange={choose}
        />
        <Select value={cmpMode} onValueChange={(v) => setCmpMode(v as typeof cmpMode)}>
          <SelectTrigger className="h-10 w-auto min-w-[13rem] gap-2 rounded-xl border-cc-mist-200 bg-white text-[13px] font-semibold text-cc-ink-900 shadow-[0_1px_2px_rgba(10,41,40,0.04)]">
            <span className="font-medium text-cc-mist-400">{L("Compare", "مقارنة")}</span>
            <SelectValue />
          </SelectTrigger>
          <SelectContent className="rounded-xl">
            <SelectItem value="previous">{L("Previous period", "الفترة السابقة")}</SelectItem>
            <SelectItem value="last_year">{L("Same period last year", "نفس الفترة من العام الماضي")}</SelectItem>
            <SelectItem value="none">{L("No comparison", "بلا مقارنة")}</SelectItem>
          </SelectContent>
        </Select>
        {!isExecutive &&
          MARKET_LINKS[screen].map((x) => (
            <BtnLink key={x.to} to={x.to} variant="ghost" size="sm">
              {L(x.en, x.ar)}
              <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
            </BtnLink>
          ))}
        {d && (
          <div className="ms-auto inline-flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-[11.5px] font-medium text-cc-mist-500 shadow-[0_1px_2px_rgba(10,41,40,0.04)]">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-cc-green-400 opacity-60" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-cc-green-500" />
            </span>
            {L("Live", "مباشر")} · <span className="cc-num">{fmtDateTime(d.kpis[0]?.computed_at)}</span>
          </div>
        )}
      </div>

      {q.isLoading && <Loading />}
      {q.error && <ErrorBox error={q.error} />}
      {d && (
        <div className="space-y-8">
          {/* brand band: the headline figures + the platform at a glance */}
          {(hero.length > 0 || d.counts) && (
            <section className="cc-hero cc-rise relative overflow-hidden rounded-[26px] p-5 md:p-7">
              <div className="cc-grid-texture pointer-events-none absolute inset-0" />
              <div className="relative">
                <div className="mb-4 flex items-center justify-between gap-3">
                  <div className="text-[12px] font-semibold uppercase tracking-[0.16em] text-cc-green-300 rtl:tracking-normal">{L("Headline figures", "الأرقام الرئيسية")}</div>
                  <div className="cc-num text-[12px] text-white/45">
                    {L(`${fmtDate(d.period.from)} — ${fmtDate(d.period.to)}`, `من ${fmtDate(d.period.from)} إلى ${fmtDate(d.period.to)}`)}
                  </div>
                </div>
                {hero.length > 0 && (
                  <div className={cn("grid gap-3", hero.length >= 4 ? "sm:grid-cols-2 xl:grid-cols-4" : "sm:grid-cols-2")}>
                    {hero.map((k) => (
                      <KpiCard key={k.code} k={k} def={defBy[k.code]} variant="hero" />
                    ))}
                  </div>
                )}
                {d.counts && <Counts counts={d.counts} />}
              </div>
            </section>
          )}

          {rest.length > 0 &&
            (groups.length > 1 && groups.every((g) => g.kpis.length >= 3) ? (
              groups.map((g) => (
                <section key={g.key} className="cc-rise">
                  <SectionTitle>{groupName[g.key] ? pick(groupName[g.key]) : g.key}</SectionTitle>
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
                    {g.kpis.map((k) => (
                      <KpiCard key={k.code} k={k} def={defBy[k.code]} />
                    ))}
                  </div>
                </section>
              ))
            ) : (
              <section className="cc-rise">
                <SectionTitle>{hero.length ? L("More indicators", "مؤشرات أخرى") : L("Indicators", "المؤشرات")}</SectionTitle>
                <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
                  {rest.map((k) => (
                    <KpiCard key={k.code} k={k} def={defBy[k.code]} eyebrow={groups.length > 1 && groupName[k.group] ? pick(groupName[k.group]) : undefined} />
                  ))}
                </div>
              </section>
            ))}

          {d.funnel && d.funnel.length > 0 && <Funnel steps={d.funnel} />}

          {d.charts.length > 0 && (
            <section className="cc-rise">
              <SectionTitle>{L("Trends & breakdowns", "الاتجاهات والتوزيعات")}</SectionTitle>
              <div className="grid gap-4 lg:grid-cols-2">
                {d.charts.map((c, i) => (
                  <ChartCard key={c.key} c={c} className={cn(d.charts.length % 2 === 1 && i === 0 && "lg:col-span-2")} height={d.charts.length % 2 === 1 && i === 0 ? 300 : 260} />
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}

function Counts({ counts }: { counts: NonNullable<DashboardData["counts"]> }) {
  const { L, pick } = useControl();
  const navigate = useNavigate();
  return (
    <div className="mt-5 border-t border-white/10 pt-5">
      <div className="mb-3 text-[12px] font-semibold uppercase tracking-[0.16em] text-white/40 rtl:tracking-normal">{L("Platform at a glance", "المنصة في لمحة")}</div>
      <div className="grid grid-cols-2 gap-x-4 gap-y-4 sm:grid-cols-3 lg:grid-cols-5 2xl:grid-cols-9">
        {counts.map((c, i) => {
          const to = drillPath(c.drill, bi(c));
          return (
            <button key={i} onClick={() => to && navigate(to)} className="group min-w-0 text-start">
              <div className="cc-num text-[22px] font-extrabold leading-none text-white transition group-hover:text-cc-green-300">{c.value === null ? "—" : fmtNumber(c.value)}</div>
              <div className="mt-1.5 truncate text-[11.5px] text-white/50 group-hover:text-white/80">{pick(c)}</div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Funnel({ steps }: { steps: NonNullable<DashboardData["funnel"]> }) {
  const { L, pick } = useControl();
  const navigate = useNavigate();
  const max = Math.max(1, ...steps.map((s) => Number(s.value) || 0));
  return (
    <section className="cc-card cc-rise p-6">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h3 className="text-[15px] font-bold text-cc-ink-900">{L("Investor journey", "رحلة المستثمر")}</h3>
          <p className="mt-0.5 text-[12px] text-cc-mist-400">
            {L(
              "Investors registered in the period; each stage counts only those who also passed every earlier stage.",
              "المستثمرون المسجلون في الفترة؛ كل مرحلة تحسب فقط من اجتازوا كل المراحل السابقة.",
            )}
          </p>
        </div>
      </div>
      <div className="grid gap-3 md:grid-cols-5">
        {steps.map((s, i) => {
          const h = Math.max(6, ((Number(s.value) || 0) / max) * 100);
          const to = drillPath(s.drill, bi(s));
          return (
            <button key={s.key} onClick={() => to && navigate(to)} className="group flex flex-col rounded-2xl border border-cc-mist-200 p-4 text-start transition hover:border-cc-green-300">
              <div className="flex items-center gap-2 text-[12px] font-semibold text-cc-mist-500">
                <span className="cc-num flex h-5 w-5 items-center justify-center rounded-full bg-cc-mist-100 text-[10px] font-bold text-cc-ink-900">{i + 1}</span>
                <span className="truncate">{pick(s)}</span>
              </div>
              <div className="cc-num mt-3 text-[26px] font-extrabold leading-none text-cc-ink-900">{fmtNumber(s.value)}</div>
              <div className="mt-4 h-2 overflow-hidden rounded-full bg-cc-mist-100">
                <div className="h-full rounded-full bg-gradient-to-r from-cc-green-500 to-cc-green-300 transition-all group-hover:from-cc-ink-900 group-hover:to-cc-green-500" style={{ width: `${h}%` }} />
              </div>
              <div className="mt-2 min-h-[16px] text-[11.5px] text-cc-mist-400">
                {i > 0 && (
                  <>
                    <span className="cc-num font-bold text-cc-green-700">{s.conversion_pct === null ? "—" : fmtPct(s.conversion_pct)}</span> {L("of previous step", "من المرحلة السابقة")}
                  </>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
