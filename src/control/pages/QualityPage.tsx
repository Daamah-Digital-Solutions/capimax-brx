import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowUpRight, BookOpen, CheckCircle2, CircleSlash, RefreshCw, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { bi, drillPath } from "../drill";
import { AR_RECORDS, countLabel, fmtDateTime, fmtNumber, fmtPct } from "../format";
import { Empty, ErrorBox, Loading, PageHeader } from "../components/Page";
import type { Drill } from "../types";

export interface QualityCheck {
  code: string;
  group: string;
  group_en: string;
  group_ar: string;
  en: string;
  ar: string;
  severity: "high" | "medium" | "low" | string;
  fix_en: string;
  fix_ar: string;
  dataset: string;
  dataset_en: string;
  dataset_ar: string;
  module: string;
  records: number | null;
  failing: number;
  available: boolean;
  pct: number | string | null;
  drill: Drill | null;
}

interface QualityRes {
  groups: { key: string; en: string; ar: string }[];
  checks: QualityCheck[];
  summary: { checks: number; passing: number; failing: number; unavailable: number; records_to_fix: number };
  computed_at: string;
}

const SEVERITY: Record<string, { en: string; ar: string; cls: string; rank: number }> = {
  high: { en: "High", ar: "عالية", cls: "border-cc-red-600/25 bg-cc-red-100 text-cc-red-600", rank: 0 },
  medium: { en: "Medium", ar: "متوسطة", cls: "border-cc-amber-600/25 bg-cc-amber-100 text-cc-amber-600", rank: 1 },
  low: { en: "Low", ar: "منخفضة", cls: "border-cc-mist-200 bg-cc-mist-50 text-cc-mist-600", rank: 2 },
};

type Show = "all" | "failing" | "passing" | "unavailable";

/** M14-S1: data-quality checks — missing data, duplicates and unlinked records, each with the records to fix. */
export default function QualityPage() {
  const { L, pick } = useControl();
  const [includeTest, setIncludeTest] = useState(false);
  const [show, setShow] = useState<Show>("failing");
  const q = useQuery({
    queryKey: ["control", "quality", includeTest],
    queryFn: async () => {
      const r = await capi<QualityRes>(`/quality/${includeTest ? "?include_test=1" : ""}`);
      // A check with no records has failing = null (unavailable, not zero).
      return { ...r, checks: r.checks.map((c) => ({ ...c, failing: c.failing ?? 0 })) };
    },
  });
  const d = q.data;

  const score = useMemo(() => {
    if (!d) return null;
    const avail = d.summary.passing + d.summary.failing;
    return avail ? Math.round((d.summary.passing / avail) * 100) : null;
  }, [d]);

  const visible = (c: QualityCheck) =>
    show === "all" ||
    (show === "failing" && c.available && c.failing > 0) ||
    (show === "passing" && c.available && !c.failing) ||
    (show === "unavailable" && !c.available);

  return (
    <div>
      <PageHeader
        code="M14"
        title={L("Data quality", "جودة البيانات")}
        intro={L(
          "Automatic checks for missing data, duplicates and records that are not linked where they should be. Every count opens the exact records to fix, which you can export from the list.",
          "فحوص تلقائية للبيانات الناقصة والمكررة والسجلات غير المربوطة كما يجب. كل رقم يفتح السجلات المطلوب تصحيحها بالضبط، ويمكنك تصديرها من القائمة.",
        )}
        actions={
          <>
            <label className="inline-flex items-center gap-2 rounded-lg border border-cc-mist-200 bg-white px-3 py-1.5 text-xs text-cc-mist-600">
              <Switch checked={includeTest} onCheckedChange={setIncludeTest} />
              {L("Include test records", "تضمين سجلات الاختبار")}
            </label>
            <Button size="sm" variant="outline" className="gap-1.5" asChild>
              <Link to="/control/dictionary">
                <BookOpen className="h-4 w-4" />
                {L("Data dictionary", "قاموس البيانات")}
              </Link>
            </Button>
            <Button size="sm" variant="outline" className="gap-1.5" onClick={() => q.refetch()} disabled={q.isFetching}>
              <RefreshCw className={cn("h-4 w-4", q.isFetching && "animate-spin")} />
              {L("Re-run checks", "إعادة الفحص")}
            </Button>
          </>
        }
      />

      {q.isLoading && <Loading label={L("Running the checks…", "جارٍ تشغيل الفحوص…")} />}
      {q.error && <ErrorBox error={q.error} />}
      {d && (
        <>
          <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-cc-ink-900 to-cc-ink-700 p-4 text-white shadow-sm xl:col-span-1">
              <div className="text-[12px] text-white/60">{L("Quality score", "مؤشر الجودة")}</div>
              <div className="mt-2 flex items-end gap-1 text-3xl font-semibold tabular-nums" dir="ltr">
                {score === null ? "—" : `${score}%`}
              </div>
              <div className="mt-1 text-[11px] text-white/50">
                {L("Share of available checks that pass", "نسبة الفحوص المتاحة الناجحة")}
              </div>
              <ShieldCheck className="absolute -bottom-3 -end-3 h-20 w-20 text-cc-green-500/20" />
            </div>
            <Stat label={L("Checks", "الفحوص")} value={d.summary.checks} active={show === "all"} onClick={() => setShow("all")} />
            <Stat
              label={L("Need attention", "تحتاج معالجة")}
              value={d.summary.failing}
              sub={L(`${fmtNumber(d.summary.records_to_fix)} records to fix`, `${countLabel(d.summary.records_to_fix, ["", ""], AR_RECORDS)} للتصحيح`)}
              tone="bad"
              active={show === "failing"}
              onClick={() => setShow("failing")}
            />
            <Stat label={L("Passing", "ناجحة")} value={d.summary.passing} tone="good" active={show === "passing"} onClick={() => setShow("passing")} />
            <Stat
              label={L("Not measurable yet", "غير قابلة للقياس بعد")}
              value={d.summary.unavailable}
              sub={L("No data to check — not a pass", "لا توجد بيانات للفحص — وليست ناجحة")}
              tone="muted"
              active={show === "unavailable"}
              onClick={() => setShow("unavailable")}
            />
          </div>

          <div className="mb-3 text-[11px] text-cc-mist-400">
            {L("Computed", "حُسب في")} <span>{fmtDateTime(d.computed_at)}</span>
            {" · "}
            {includeTest ? L("test records included", "مع سجلات الاختبار") : L("live records only", "السجلات الفعلية فقط")}
          </div>

          <div className="space-y-6">
            {d.groups.map((g) => {
              const rows = d.checks
                .filter((c) => c.group === g.key && visible(c))
                .sort((a, b) => (SEVERITY[a.severity]?.rank ?? 9) - (SEVERITY[b.severity]?.rank ?? 9) || b.failing - a.failing);
              const all = d.checks.filter((c) => c.group === g.key);
              const bad = all.filter((c) => c.available && c.failing > 0).length;
              return (
                <section key={g.key}>
                  <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-cc-green-700">
                    {pick(g)}
                    <span className="rounded-full bg-cc-mist-100 px-2 py-0.5 text-[10px] font-medium normal-case tracking-normal text-cc-mist-500">
                      {bad ? L(`${bad} of ${all.length} need attention`, `${bad} من ${all.length} تحتاج معالجة`) : L(`${all.length} checks`, `${all.length} فحص`)}
                    </span>
                  </h2>
                  {rows.length === 0 ? (
                    <Empty>{L("Nothing in this view.", "لا شيء في هذا العرض.")}</Empty>
                  ) : (
                    <div className="grid gap-3 lg:grid-cols-2">
                      {rows.map((c) => (
                        <CheckCard key={c.code} c={c} />
                      ))}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}

function Stat({
  label,
  value,
  sub,
  tone,
  active,
  onClick,
}: {
  label: string;
  value: number;
  sub?: string;
  tone?: "good" | "bad" | "muted";
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "rounded-2xl border bg-white p-4 text-start shadow-sm transition hover:-translate-y-0.5 hover:shadow-md",
        active ? "border-cc-green-500 ring-2 ring-cc-green-500/20" : "border-cc-mist-200",
      )}
    >
      <div className="text-[12px] text-cc-mist-500">{label}</div>
      <div
        className={cn(
          "mt-2 text-2xl font-semibold tabular-nums",
          tone === "good" ? "text-cc-green-700" : tone === "bad" ? (value ? "text-cc-red-600" : "text-cc-green-700") : tone === "muted" ? "text-cc-mist-500" : "text-cc-ink-900",
        )}
        dir="ltr"
        style={{ textAlign: "start" }}
      >
        {fmtNumber(value)}
      </div>
      {sub && <div className="mt-1 text-[11px] text-cc-mist-400">{sub}</div>}
    </button>
  );
}

function CheckCard({ c }: { c: QualityCheck }) {
  const { L, pick, lang } = useControl();
  const sev = SEVERITY[c.severity] ?? SEVERITY.medium;
  const to = c.available && c.failing > 0 ? drillPath(c.drill, bi(c)) : null;
  const state = !c.available ? "unavailable" : c.failing > 0 ? "failing" : "passing";
  const pct = c.records ? Math.min(100, (c.failing / c.records) * 100) : 0;
  return (
    <div
      className={cn(
        "flex flex-col rounded-2xl border bg-white p-4 shadow-sm",
        state === "failing" ? "border-cc-red-600/25" : state === "passing" ? "border-cc-green-100" : "border-cc-mist-200",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2.5">
          {state === "failing" ? (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-cc-red-600" />
          ) : state === "passing" ? (
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-cc-green-500" />
          ) : (
            <CircleSlash className="mt-0.5 h-4 w-4 shrink-0 text-cc-mist-300" />
          )}
          <div className="min-w-0">
            <div className="text-sm font-medium leading-snug text-cc-ink-900">{pick(c)}</div>
            <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-cc-mist-400">
              <span className="rounded-md bg-cc-mist-100 px-1.5 py-px font-mono text-[11px] text-cc-mist-600" dir="ltr">{c.code}</span>
              <span>·</span>
              <span>{L(c.dataset_en, c.dataset_ar)}</span>
              {c.module && (
                <>
                  <span>·</span>
                  <span className="rounded-md bg-cc-mist-100 px-1.5 py-px font-mono text-[11px] text-cc-mist-600" dir="ltr">{c.module}</span>
                </>
              )}
            </div>
          </div>
        </div>
        <span className={cn("shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-medium", sev.cls)}>
          {L(`${sev.en} severity`, `أولوية ${sev.ar}`)}
        </span>
      </div>

      <div className="mt-3 flex items-end justify-between gap-3">
        {state === "unavailable" ? (
          <div className="text-sm text-cc-mist-400">{L("No records to check yet — this is not a pass.", "لا توجد سجلات للفحص بعد — وهذا ليس نجاحاً.")}</div>
        ) : (
          <div>
            <div className={cn("text-2xl font-semibold tabular-nums", state === "failing" ? "text-cc-red-600" : "text-cc-green-700")} dir="ltr" style={{ textAlign: lang === "ar" ? "right" : "left" }}>
              {fmtNumber(c.failing)}
              <span className="ms-1 text-xs font-normal text-cc-mist-400">/ {fmtNumber(c.records)}</span>
            </div>
            <div className="text-[11px] text-cc-mist-400">
              {state === "failing"
                ? L(`${fmtPct(c.pct ?? pct)} of records affected`, `${fmtPct(c.pct ?? pct)} من السجلات متأثرة`)
                : L("All records pass", "كل السجلات سليمة")}
            </div>
          </div>
        )}
        {to && (
          <Button size="sm" className="gap-1 bg-cc-ink-900 hover:bg-cc-ink-800" asChild>
            <Link to={to}>
              {L("Open records to fix", "فتح السجلات للتصحيح")}
              <ArrowUpRight className="h-3.5 w-3.5 rtl:-scale-x-100" />
            </Link>
          </Button>
        )}
      </div>

      {state !== "unavailable" && (
        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-cc-green-100">
          <div className="h-full rounded-full bg-cc-red-600" style={{ width: `${pct}%` }} />
        </div>
      )}

      {state === "failing" && (c.fix_en || c.fix_ar) && (
        <div className="mt-3 rounded-lg bg-cc-green-50 px-3 py-2 text-xs text-[#6b5410]">
          <span className="font-semibold">{L("How to fix: ", "طريقة التصحيح: ")}</span>
          {L(c.fix_en, c.fix_ar)}
        </div>
      )}
    </div>
  );
}
