import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  CircleSlash,
  FileDown,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { capi, cdownload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { bi, drillPath } from "../drill";
import { AR_RECORDS, countLabel, fmtDate, fmtDateTime, fmtNumber, fmtPct } from "../format";
import { screenByCode } from "../nav";
import { Empty, ErrorBox, Loading, PageHeader, Tabs } from "../components/Page";
import { DataTable } from "../components/DataTable";
import type { Drill } from "../types";

/** A report, KPI or screen whose figures change when the records of a check are corrected (M14-C2). */
export interface Affect {
  code: string;
  kind: "report" | "kpi" | "screen" | string;
  en: string;
  ar: string;
}

interface RunRef {
  id: string;
  at: string;
  kind: "daily" | "manual" | string;
  summary?: { records_to_fix?: number; failing?: number };
}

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
  fields?: string[];
  affects?: Affect[];
  /** the same check at the last recorded run (daily, or re-run by staff) — what corrections have changed */
  previous?: { at: string; failing: number | null; records: number | null } | null;
}

interface QualityRes {
  groups: { key: string; en: string; ar: string }[];
  checks: QualityCheck[];
  summary: { checks: number; passing: number; failing: number; unavailable: number; records_to_fix: number; score: number | null };
  computed_at: string;
  /** set when this result was just recorded (re-run by staff) */
  recorded?: RunRef | null;
  /** the recorded run this result is compared with */
  previous_run?: RunRef | null;
}

const SEVERITY: Record<string, { en: string; ar: string; cls: string; rank: number }> = {
  high: { en: "High", ar: "عالية", cls: "border-cc-red-600/25 bg-cc-red-100 text-cc-red-600", rank: 0 },
  medium: { en: "Medium", ar: "متوسطة", cls: "border-cc-amber-600/25 bg-cc-amber-100 text-cc-amber-600", rank: 1 },
  low: { en: "Low", ar: "منخفضة", cls: "border-cc-mist-200 bg-cc-mist-50 text-cc-mist-600", rank: 2 },
};

type Show = "all" | "failing" | "passing" | "unavailable";
type View = "checks" | "history";

// A check with no records has failing = null (unavailable, not zero).
const normalize = (r: QualityRes): QualityRes => ({ ...r, checks: r.checks.map((c) => ({ ...c, failing: c.failing ?? 0 })) });

/** M14-S2: data-quality checks — missing data, duplicates and unlinked records, each with the records to fix,
 *  the reports and KPIs a fix changes, and the history of every recorded run (M14-C2). */
export default function QualityPage() {
  const { L, pick, can } = useControl();
  const qc = useQueryClient();
  const [includeTest, setIncludeTest] = useState(false);
  const [show, setShow] = useState<Show>("failing");
  const [view, setView] = useState<View>("checks");
  const [recording, setRecording] = useState(false);
  const key = ["control", "quality", includeTest];
  const q = useQuery({
    queryKey: key,
    queryFn: async () => normalize(await capi<QualityRes>(`/quality/${includeTest ? "?include_test=1" : ""}`)),
  });
  const d = q.data;
  const score = d?.summary.score ?? null;
  const canRecord = can("edit", "full");

  // Re-running keeps the result as a dated run, so the improvement after a correction stays in the history.
  const rerun = async () => {
    if (!canRecord) {
      q.refetch();
      return;
    }
    setRecording(true);
    try {
      const r = normalize(await capi<QualityRes>("/quality/record/", { body: { include_test: includeTest } }));
      qc.setQueryData(key, r);
      qc.invalidateQueries({ queryKey: ["control", "data", "quality_results"] });
      toast.success(L("Checks re-run and recorded in the history.", "أُعيد الفحص وسُجّل في السجل التاريخي."));
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setRecording(false);
    }
  };

  const download = (fmt: "xlsx" | "csv" | "pdf") =>
    cdownload(`/quality/export/?file_format=${fmt}${includeTest ? "&include_test=1" : ""}`, `capimax-brx-data-quality.${fmt}`).catch((e) =>
      toast.error(errorMessage(e)),
    );

  const visible = (c: QualityCheck) =>
    show === "all" ||
    (show === "failing" && c.available && c.failing > 0) ||
    (show === "passing" && c.available && !c.failing) ||
    (show === "unavailable" && !c.available);

  return (
    <div>
      <PageHeader
        code="M14-S2"
        title={L("Data quality dashboard", "لوحة جودة البيانات")}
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
            {can("export", "masked") && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button size="sm" variant="outline" className="gap-1.5">
                    <FileDown className="h-4 w-4" />
                    {L("Download", "تنزيل")}
                    <ChevronDown className="h-3.5 w-3.5 opacity-60" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-64 rounded-xl">
                  <DropdownMenuLabel className="text-[11px] font-semibold uppercase tracking-wide text-cc-mist-400 rtl:tracking-normal">
                    {L("Data quality report", "تقرير جودة البيانات")}
                  </DropdownMenuLabel>
                  <DropdownMenuItem onClick={() => download("xlsx")} className="gap-2">
                    <FileSpreadsheet className="h-4 w-4 text-cc-green-600" /> Excel
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => download("pdf")} className="gap-2">
                    <FileText className="h-4 w-4 text-cc-green-600" /> PDF
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => download("csv")} className="gap-2">
                    <FileSpreadsheet className="h-4 w-4 text-cc-mist-400" /> CSV
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
            <Button size="sm" variant="outline" className="gap-1.5" onClick={rerun} disabled={q.isFetching || recording}>
              <RefreshCw className={cn("h-4 w-4", (q.isFetching || recording) && "animate-spin")} />
              {canRecord ? L("Re-run & record", "إعادة الفحص وتسجيله") : L("Re-run checks", "إعادة الفحص")}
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

          <div className="mb-3 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[11px] text-cc-mist-400">
            <span>
              {d.recorded ? L("Recorded", "سُجّل في") : L("Computed", "حُسب في")} <span>{fmtDateTime(d.computed_at)}</span>
            </span>
            <span>·</span>
            <span>{includeTest ? L("test records included", "مع سجلات الاختبار") : L("live records only", "السجلات الفعلية فقط")}</span>
            <span>·</span>
            <SinceLastRun d={d} />
          </div>

          <Tabs<View>
            value={view}
            onChange={setView}
            items={[
              { key: "checks", label: L("Checks", "الفحوص"), count: d.summary.checks },
              { key: "history", label: L("History of recorded runs", "سجل التشغيلات المسجّلة") },
            ]}
          />

          {view === "history" ? (
            <div>
              <p className="mb-3 max-w-3xl text-xs leading-relaxed text-cc-mist-500">
                {L(
                  "The checks are recorded every day after 00:10 UTC, and whenever staff re-run them after correcting records. Each row is one check at one run: filter by check to see how corrections brought its count down.",
                  "تُسجَّل الفحوص يومياً بعد 00:10 بتوقيت UTC، وكلما أعاد الفريق تشغيلها بعد تصحيح السجلات. كل صف هو فحص واحد في تشغيل واحد: صفِّ حسب الفحص لترى كيف خفّضت التصحيحات عدده.",
                )}
              </p>
              <DataTable dataset="quality_results" title="" />
            </div>
          ) : (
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
          )}
        </>
      )}
    </div>
  );
}

/** "Since the run of 12 Dec: 4 fewer records to fix" — what corrections changed since the last recorded run. */
function SinceLastRun({ d }: { d: QualityRes }) {
  const { L } = useControl();
  const prev = d.previous_run;
  if (!prev) return <span>{L("No earlier recorded run to compare with yet", "لا يوجد تشغيل مسجّل سابق للمقارنة بعد")}</span>;
  const before = prev.summary?.records_to_fix;
  const diff = before == null ? null : d.summary.records_to_fix - before;
  const when = fmtDateTime(prev.at);
  const kind = prev.kind === "daily" ? L("daily run", "التشغيل اليومي") : L("run by staff", "تشغيل الفريق");
  return (
    <span>
      {L(`Compared with the ${kind} of ${when}: `, `مقارنةً بـ${kind} في ${when}: `)}
      {diff === null ? (
        "—"
      ) : diff === 0 ? (
        L("no change in records to fix", "لا تغيير في السجلات المطلوب تصحيحها")
      ) : (
        <b className={diff < 0 ? "text-cc-green-700" : "text-cc-red-600"}>
          {diff < 0
            ? L(`${fmtNumber(-diff)} fewer ${-diff === 1 ? "record" : "records"} to fix`, `${countLabel(-diff, ["", ""], AR_RECORDS)} أقل للتصحيح`)
            : L(`${fmtNumber(diff)} more ${diff === 1 ? "record" : "records"} to fix`, `${countLabel(diff, ["", ""], AR_RECORDS)} أكثر للتصحيح`)}
        </b>
      )}
    </span>
  );
}

function affectPath(a: Affect): string | null {
  if (a.kind === "report") return `/control/reports/run/${a.code}`;
  if (a.kind === "kpi") return `/control/kpis#${a.code}`;
  return screenByCode(a.code)?.to ?? null;
}

/** The reports, KPIs and screens a correction of this check changes (M14-C2). */
function Affects({ items }: { items: Affect[] }) {
  const { L, pick } = useControl();
  if (!items.length) return null;
  return (
    <div className="mt-3 border-t border-cc-mist-100 pt-2.5">
      <div className="mb-1.5 text-[11px] font-medium text-cc-mist-500">{L("Correcting these records changes:", "تصحيح هذه السجلات يغيّر:")}</div>
      <div className="flex flex-wrap gap-1.5">
        {items.map((a) => {
          const to = affectPath(a);
          const label = (
            <>
              <span className="font-mono text-[10px] text-cc-mist-500" dir="ltr">
                {a.code}
              </span>
              <span className="max-w-[16rem] truncate">{pick(a)}</span>
            </>
          );
          const cls = "inline-flex items-center gap-1 rounded-md border border-cc-mist-200 bg-cc-mist-50 px-1.5 py-0.5 text-[11px] text-cc-ink-800";
          return to ? (
            <Link key={a.code} to={to} title={pick(a)} className={cn(cls, "hover:border-cc-green-500 hover:bg-cc-green-50")}>
              {label}
            </Link>
          ) : (
            <span key={a.code} title={pick(a)} className={cls}>
              {label}
            </span>
          );
        })}
      </div>
    </div>
  );
}

/** ▼ 3 since 12 Dec — the change in failing records since the last recorded run. */
function Delta({ c }: { c: QualityCheck }) {
  const { L } = useControl();
  const p = c.previous;
  if (!p || p.failing == null || !c.available) return null;
  const diff = c.failing - p.failing;
  const since = fmtDate(p.at);
  const title = L(`Compared with the run recorded at ${fmtDateTime(p.at)}`, `مقارنةً بالتشغيل المسجّل في ${fmtDateTime(p.at)}`);
  if (diff === 0)
    return (
      <div className="text-[11px] text-cc-mist-400" title={title}>
        {L(`Unchanged since ${since}`, `بلا تغيير منذ ${since}`)}
      </div>
    );
  return (
    <div title={title} className={cn("inline-flex items-center gap-0.5 text-[11px] font-medium", diff < 0 ? "text-cc-green-700" : "text-cc-red-600")}>
      {diff < 0 ? <ArrowDownRight className="h-3.5 w-3.5" /> : <ArrowUpRight className="h-3.5 w-3.5" />}
      <span dir="ltr">{diff > 0 ? `+${fmtNumber(diff)}` : `−${fmtNumber(-diff)}`}</span>
      <span>{L(`since ${since}`, `منذ ${since}`)}</span>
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
                ? L(`${fmtPct(c.pct ?? pct)} of the ${fmtNumber(c.records)} records checked`, `${fmtPct(c.pct ?? pct)} من ${countLabel(c.records ?? 0, ["", ""], AR_RECORDS)} مفحوصة`)
                : c.records === 1
                  ? L("The 1 record checked passes", "السجل الوحيد المفحوص سليم")
                  : L(`All ${fmtNumber(c.records)} records checked pass`, `كل السجلات المفحوصة سليمة (${fmtNumber(c.records)})`)}
            </div>
            <Delta c={c} />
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

      <Affects items={c.affects ?? []} />
    </div>
  );
}
