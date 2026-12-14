import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpRight,
  BadgeCheck,
  BookOpen,
  Briefcase,
  CheckCircle2,
  Eye,
  FileDown,
  FileSpreadsheet,
  Loader2,
  Lock,
  Pencil,
  Plus,
  RefreshCw,
  Scale,
  ShieldCheck,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { capi, cdownload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { bi, drillPath } from "../drill";
import { fmtDate, fmtDateTime, fmtNumber, fmtPct, rangeArrow } from "../format";
import { KpiCard, useKpiDefs } from "../components/Kpi";
import { Card, Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import { StatusBadge } from "../components/StatusBadge";
import type { Drill, Job, Kpi, KpiDefinition, Period } from "../types";

type Which = "internal" | "external" | "tables" | "external_tables";

interface Pack {
  id: string;
  title: string;
  period: { from: string; to: string };
  status: "draft" | "approved" | string;
  prepared_by: string | null;
  /** M15-C5: you prepared it — a different staff member approves it */
  prepared_by_me?: boolean;
  prepared_at: string;
  approved_by: string | null;
  approved_at: string | null;
  data_completion_notes: string;
  files: Record<Which, boolean>;
  job: Job | null;
  internal_allowed: boolean;
}

type PackKpi = Pick<Kpi, "code" | "en" | "ar" | "unit" | "value" | "compare" | "drill" | "restricted" | "numerator" | "denominator">;

interface PackDetail extends Pack {
  version: "internal" | "external";
  sections: { key: string; en: string; ar: string; kpis: string[] }[];
  figures: {
    period?: Period;
    kpis?: Record<string, PackKpi>;
    /** each KPI's definition and source as they were when the figures were computed */
    definitions?: Record<string, Partial<KpiDefinition>>;
    funnel?: { key: string; en: string; ar: string; value: number | null; conversion_pct: number | string | null; of_registered_pct: number | string | null; drill: Drill | null }[];
    counts?: { en: string; ar: string; value: number | string | null; drill: Drill | null }[];
    reconciliation?: {
      kind: string;
      label: string;
      label_ar: string;
      available: boolean;
      last_run: string | null;
      checked: number | null;
      matched: number | null;
      exceptions: number | null;
      open: number;
    }[];
    computed_at?: string;
  };
  completion: {
    open_checks: { code: string; en: string; ar: string; failing: number | null; records: number | null; available: boolean }[];
    dictionary_total: number;
    dictionary_approved: number;
  } | null;
  document_index: {
    archived_documents?: { document_type: string; archive_status: string; n: number; type_en?: string; type_ar?: string; status_en?: string; status_ar?: string }[];
    /** the external version: the total only, without the breakdown */
    archived_total?: number;
    supporting_tables?: { key: string; en: string; ar: string; external: boolean }[];
    reports?: { code: string; en: string; ar: string }[];
  } | null;
}

const busyJob = (j: Job | null | undefined) => !!j && (j.status === "queued" || j.status === "running");

function useDownload() {
  const { L } = useControl();
  return (p: Pack, which: Which) =>
    cdownload(`/packs/${p.id}/file/${which}/`, `capimax-brx-pack-${which.replace("_", "-")}.${which.endsWith("tables") ? "xlsx" : "pdf"}`).catch((e) =>
      toast.error(errorMessage(e) || L("Download failed", "تعذّر التنزيل")),
    );
}

function StatusChip({ p }: { p: Pack }) {
  const { L } = useControl();
  if (busyJob(p.job)) return <StatusBadge value="running" label={L("Preparing…", "قيد التجهيز…")} />;
  if (p.job?.status === "failed") return <StatusBadge value="failed" label={L("Preparation failed", "فشل التجهيز")} />;
  return p.status === "approved" ? <StatusBadge value="approved" label={L("Approved", "معتمدة")} /> : <StatusBadge value="draft" label={L("Draft", "مسودة")} />;
}

/** M16: funding & acquisition packs — internal (detailed) and external (aggregated, identities hidden). */
export function PacksPage() {
  const { L, can } = useControl();
  const [sp, setSp] = useSearchParams();
  const navigate = useNavigate();
  const download = useDownload();
  const view = sp.get("view") === "internal" ? "internal" : sp.get("view") === "external" ? "external" : null;
  const status = sp.get("status") === "approved" ? "approved" : sp.get("status") === "draft" ? "draft" : null;
  const list = useQuery({
    queryKey: ["control", "packs"],
    queryFn: () => capi<Pack[]>("/packs/"),
    refetchInterval: (q) => ((q.state.data as Pack[] | undefined)?.some((p) => busyJob(p.job)) ? 3000 : false),
  });
  const canPrepare = can("numbers", "full") && can("export", "view");
  const packs = (list.data ?? []).filter((p) => !status || p.status === status);

  const setParam = (k: string, v: string | null) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    setSp(n, { replace: true });
  };

  const title =
    view === "internal"
      ? L("Internal funding packs", "حزم التمويل الداخلية")
      : view === "external"
        ? L("External funding packs", "حزم التمويل الخارجية")
        : status === "approved"
          ? L("Approved funding packs", "حزم التمويل المعتمدة")
          : L("Funding & acquisition packs", "حزم التمويل والاستحواذ");

  return (
    <div>
      <PageHeader
        code="M16"
        title={title}
        intro={L(
          "One pack per period for funders, investors and acquirers: the 36 KPIs with comparisons, the investor funnel, reconciliation results, data-completion status and the document index — as a detailed internal version and an aggregated external version with identities hidden.",
          "حزمة لكل فترة للممولين والمستثمرين والمستحوذين: المؤشرات الـ36 مع المقارنات، ومسار المستثمرين، ونتائج المطابقة، وحالة اكتمال البيانات، وفهرس المستندات — بنسخة داخلية تفصيلية ونسخة خارجية مجمّعة بهويات محجوبة.",
        )}
        actions={
          canPrepare && (
            <Button size="sm" className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" asChild>
              <Link to="/control/packs/new">
                <Plus className="h-4 w-4" />
                {L("Prepare a new pack", "تجهيز حزمة جديدة")}
              </Link>
            </Button>
          )
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Seg
          options={[
            [null, L("Both versions", "النسختان")],
            ["internal", L("Internal (detailed)", "الداخلية (تفصيلية)")],
            ["external", L("External (aggregated)", "الخارجية (مجمّعة)")],
          ]}
          value={view}
          onChange={(v) => setParam("view", v)}
        />
        <Seg
          options={[
            [null, L("All", "الكل")],
            ["draft", L("Drafts", "المسودات")],
            ["approved", L("Approved", "المعتمدة")],
          ]}
          value={status}
          onChange={(v) => setParam("status", v)}
        />
      </div>

      {view === "internal" && list.data && list.data.length > 0 && !list.data[0].internal_allowed && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-cc-amber-600/25 bg-cc-amber-100 px-4 py-2.5 text-xs text-cc-amber-600">
          <Lock className="h-4 w-4" />
          {L(
            "Your role does not see figures and identities in full, so the internal version is not available to you — use the external version.",
            "صلاحيتك لا تتيح رؤية الأرقام والهويات كاملة، لذا النسخة الداخلية غير متاحة لك — استخدم النسخة الخارجية.",
          )}
        </div>
      )}

      {list.isLoading && <Loading />}
      {list.error && <ErrorBox error={list.error} />}
      {list.data && packs.length === 0 && (
        <Empty>
          <Briefcase className="mx-auto mb-2 h-6 w-6 text-cc-mist-300" />
          {status === "approved"
            ? L("No pack has been approved yet.", "لم تُعتمد أي حزمة بعد.")
            : L("No pack has been prepared yet.", "لم تُجهَّز أي حزمة بعد.")}
          {canPrepare && (
            <div className="mt-3">
              <Button size="sm" variant="outline" asChild>
                <Link to="/control/packs/new">{L("Prepare the first pack", "تجهيز أول حزمة")}</Link>
              </Button>
            </div>
          )}
        </Empty>
      )}
      {packs.length > 0 && (
        <div className="grid gap-3 lg:grid-cols-2">
          {packs.map((p) => (
            <div
              key={p.id}
              className="group cursor-pointer cc-card p-4 shadow-sm transition hover:-translate-y-0.5 hover:border-cc-green-500/60 hover:shadow-md"
              onClick={() => navigate(`/control/packs/${p.id}`)}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="truncate text-base font-semibold text-cc-ink-900">{p.title}</div>
                  <div className="mt-0.5 text-xs text-cc-mist-500" style={{ textAlign: "start" }}>
                    {fmtDate(p.period.from)} {rangeArrow()} {fmtDate(p.period.to)}
                  </div>
                </div>
                <StatusChip p={p} />
              </div>
              {busyJob(p.job) && (
                <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-cc-mist-100">
                  <div className="h-full rounded-full bg-cc-green-500 transition-all" style={{ width: `${Math.max(5, p.job?.progress ?? 0)}%` }} />
                </div>
              )}
              <div className="mt-3 text-[11px] text-cc-mist-400">
                {L("Prepared", "أُعدّت")} <span>{fmtDateTime(p.prepared_at)}</span> · {p.prepared_by ?? "—"}
                {p.approved_at && (
                  <>
                    {" "}
                    · {L("approved", "اعتُمدت")} <span>{fmtDateTime(p.approved_at)}</span> · {p.approved_by ?? "—"}
                  </>
                )}
              </div>
              <div className="mt-3 flex flex-wrap gap-2" onClick={(e) => e.stopPropagation()}>
                {view !== "internal" && (
                  <>
                    <Button size="sm" variant="outline" className="h-8 gap-1.5 text-xs" disabled={!p.files.external} onClick={() => download(p, "external")}>
                      <FileDown className="h-3.5 w-3.5" />
                      {L("External PDF", "PDF الخارجية")}
                    </Button>
                    <Button size="sm" variant="outline" className="h-8 gap-1.5 text-xs" disabled={!p.files.external_tables} onClick={() => download(p, "external_tables")}>
                      <FileSpreadsheet className="h-3.5 w-3.5" />
                      {L("External tables", "الجداول الخارجية")}
                    </Button>
                  </>
                )}
                {view !== "external" && p.internal_allowed && (
                  <>
                    <Button size="sm" variant="outline" className="h-8 gap-1.5 text-xs" disabled={!p.files.internal} onClick={() => download(p, "internal")}>
                      <FileDown className="h-3.5 w-3.5" />
                      {L("Internal PDF", "PDF الداخلية")}
                    </Button>
                    <Button size="sm" variant="outline" className="h-8 gap-1.5 text-xs" disabled={!p.files.tables} onClick={() => download(p, "tables")}>
                      <FileSpreadsheet className="h-3.5 w-3.5" />
                      {L("Internal tables", "الجداول الداخلية")}
                    </Button>
                  </>
                )}
                <span className="ms-auto inline-flex items-center gap-1 self-center text-xs text-cc-green-700 opacity-0 transition group-hover:opacity-100">
                  {L("Open pack", "فتح الحزمة")} <ArrowUpRight className="h-3 w-3 rtl:-scale-x-100" />
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function Seg<T extends string | null>({ options, value, onChange }: { options: [T, string][]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-xl border border-cc-mist-200 bg-white p-0.5">
      {options.map(([v, label]) => (
        <button
          key={String(v)}
          type="button"
          onClick={() => onChange(v)}
          className={cn("rounded-lg px-3 py-1.5 text-xs transition", value === v ? "bg-cc-ink-900 font-medium text-white shadow-sm" : "text-cc-mist-600 hover:bg-cc-mist-50")}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/** M16: prepare a pack for a period — the figures are computed and its four files built in the background. */
export function PackNewPage() {
  const { L, lang, can } = useControl();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [preset, setPreset] = useState<Preset>("last_quarter");
  const [period, setPeriod] = useState<Period>(presetPeriod("last_quarter"));
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const canPrepare = can("numbers", "full") && can("export", "view");

  const suggested = useMemo(() => {
    if (!period.from || !period.to) return "";
    const f = new Date(`${period.from}T00:00:00`);
    const t = new Date(`${period.to}T00:00:00`);
    const q = Math.floor(f.getMonth() / 3) + 1;
    const isQuarter = f.getDate() === 1 && f.getMonth() % 3 === 0 && t.getMonth() === f.getMonth() + 2 && f.getFullYear() === t.getFullYear();
    if (isQuarter) return L(`Q${q} ${f.getFullYear()} funding pack`, `حزمة التمويل للربع ${q} ${f.getFullYear()}`);
    return L(`Funding pack ${period.from} – ${period.to}`, `حزمة التمويل ${period.from} – ${period.to}`);
  }, [period, L]);

  const submit = async () => {
    if (!period.from || !period.to) {
      toast.error(L("Choose the pack period.", "اختر فترة الحزمة."));
      return;
    }
    setBusy(true);
    try {
      const p = await capi<Pack>("/packs/", {
        body: { title: (title.trim() || suggested).slice(0, 200), period: { from: period.from, to: period.to }, data_completion_notes: notes.trim(), lang },
      });
      qc.invalidateQueries({ queryKey: ["control", "packs"] });
      qc.invalidateQueries({ queryKey: ["control", "jobs"] });
      toast.success(L("The pack is being prepared", "جارٍ تجهيز الحزمة"), {
        description: L("Figures are computed and the files built in the background.", "تُحسب الأرقام وتُبنى الملفات في الخلفية."),
      });
      navigate(`/control/packs/${p.id}`);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <PageHeader
        code="M16"
        title={L("Prepare a funding pack", "تجهيز حزمة تمويل")}
        crumbs={[{ label: L("Funding packs", "حزم التمويل"), to: "/control/packs" }, { label: L("New", "جديدة") }]}
        intro={L(
          "Choose the period. The system computes every figure from the live data, then builds the internal and external PDFs and the internal and external supporting-tables workbooks (Excel).",
          "اختر الفترة. يحسب النظام كل رقم من البيانات الفعلية، ثم يبني ملفَي PDF الداخلي والخارجي ومصنفَي الجداول الداعمة الداخلي والخارجي (Excel).",
        )}
      />
      {!canPrepare ? (
        <div className="rounded-xl border border-cc-amber-600/25 bg-cc-amber-100 p-4 text-sm text-cc-amber-600">
          {L("Preparing a pack needs full access to the figures and permission to export.", "تجهيز الحزمة يتطلب صلاحية كاملة على الأرقام وصلاحية التصدير.")}
        </div>
      ) : (
        <div className="grid gap-5 lg:grid-cols-3">
          <Card className="lg:col-span-2" title={L("Pack details", "تفاصيل الحزمة")}>
            <div className="space-y-4">
              <div>
                <span className="mb-1 block text-xs font-medium text-cc-mist-600">{L("Period", "الفترة")}</span>
                <PeriodPicker preset={preset} period={period} onChange={(a, b) => { setPreset(a); setPeriod(b); }} />
              </div>
              <Field label={L("Title", "العنوان")} hint={suggested ? L(`Leave empty to use “${suggested}”.`, `اتركه فارغاً لاستخدام «${suggested}».`) : undefined}>
                <Input value={title} maxLength={200} placeholder={suggested} onChange={(e) => setTitle(e.target.value)} />
              </Field>
              <Field
                label={L("Data-completion notes (optional)", "ملاحظات اكتمال البيانات (اختيارية)")}
                hint={L("What is still being completed or verified — shown in the pack next to the open quality checks.", "ما زال قيد الاستكمال أو التحقق — يظهر في الحزمة بجانب فحوص الجودة المفتوحة.")}
              >
                <Textarea rows={4} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} />
              </Field>
              <div className="flex justify-end gap-2">
                <Button variant="outline" asChild>
                  <Link to="/control/packs">{L("Cancel", "إلغاء")}</Link>
                </Button>
                <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={submit} disabled={busy || !period.from || !period.to}>
                  {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Briefcase className="h-4 w-4" />}
                  {L("Prepare pack", "تجهيز الحزمة")}
                </Button>
              </div>
            </div>
          </Card>
          <Card title={L("What the pack contains", "محتوى الحزمة")}>
            <ul className="space-y-2.5 text-sm text-cc-mist-600">
              {[
                [L("The 36 KPIs in six sections, each with the previous-period comparison", "المؤشرات الـ36 في ستة أقسام، كل منها مع مقارنة الفترة السابقة")],
                [L("Investor funnel: registration → verification → funding → purchase → repeat", "مسار المستثمرين: التسجيل ← التحقق ← التمويل ← الشراء ← التكرار")],
                [L("Platform counts: properties, investors, partners", "أعداد المنصة: العقارات والمستثمرون والشركاء")],
                [L("Latest reconciliation results and open exceptions", "أحدث نتائج المطابقة والاستثناءات المفتوحة")],
                [L("Data-completion status and dictionary approval", "حالة اكتمال البيانات واعتماد القاموس")],
                [L("Index of supporting documents and tables", "فهرس المستندات والجداول الداعمة")],
              ].map(([t], i) => (
                <li key={i} className="flex gap-2">
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-cc-green-500" />
                  {t}
                </li>
              ))}
            </ul>
            <div className="mt-4 rounded-lg bg-cc-mist-50 px-3 py-2 text-[11px] text-cc-mist-500">
              {L(
                "The external version is aggregated with identities hidden, so it can be shared outside the company. The internal version is for staff who see figures and identities in full.",
                "النسخة الخارجية مجمّعة بهويات محجوبة لتُشارك خارج الشركة. النسخة الداخلية لمن يرى الأرقام والهويات كاملة.",
              )}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

/** M16: one pack — figures, funnel, reconciliation, completion, document index; download, rebuild, approve. */
export function PackDetailPage() {
  const { id = "" } = useParams();
  const { L, pick, lang, can, valueLabel } = useControl();
  const qc = useQueryClient();
  const download = useDownload();
  const defs = useKpiDefs();
  const [edit, setEdit] = useState(false);
  const [confirmApprove, setConfirmApprove] = useState(false);
  const [busy, setBusy] = useState(false);
  const q = useQuery({
    queryKey: ["control", "pack", id],
    queryFn: () => capi<PackDetail>(`/packs/${encodeURIComponent(id)}/`),
    refetchInterval: (s) => (busyJob((s.state.data as PackDetail | undefined)?.job) ? 2500 : false),
  });
  const p = q.data;
  const running = busyJob(p?.job);
  // Tell the user when a build they were watching finishes (or fails).
  const prevRunning = useRef(running);
  useEffect(() => {
    if (prevRunning.current && !running && p) {
      if (p.job?.status === "failed") toast.error(L("The pack could not be prepared", "تعذّر تجهيز الحزمة"), { description: p.job.error || undefined });
      else toast.success(L("The pack is ready", "الحزمة جاهزة"));
      qc.invalidateQueries({ queryKey: ["control", "packs"] });
      qc.invalidateQueries({ queryKey: ["control", "jobs"] });
    }
    prevRunning.current = running;
  }, [running, p, L, qc]);

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  if (!p) return null;

  const draft = p.status !== "approved";
  const canBuild = can("numbers", "full") && can("export", "view");
  const canApprove = can("approve", "full");
  const ready = p.files.internal && p.files.external && !running;
  const defBy = Object.fromEntries((defs.data?.kpis ?? []).map((d) => [d.code, d]));
  const figs = p.figures ?? {};
  const hasFigures = !!figs.kpis && Object.keys(figs.kpis).length > 0;
  const period: Period = figs.period ?? p.period;

  const rebuild = async () => {
    setBusy(true);
    try {
      await capi<Job>(`/packs/${p.id}/rebuild/`, { body: { lang } });
      toast.success(L("Rebuilding the pack with today's data", "جارٍ إعادة بناء الحزمة ببيانات اليوم"));
      qc.invalidateQueries({ queryKey: ["control", "jobs"] });
      await q.refetch();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const approve = async () => {
    setBusy(true);
    try {
      await capi<PackDetail>(`/packs/${p.id}/approve/`, { body: {} });
      toast.success(L("Pack approved — it is now frozen", "تم اعتماد الحزمة — أصبحت مجمّدة"));
      setConfirmApprove(false);
      qc.invalidateQueries({ queryKey: ["control", "packs"] });
      await q.refetch();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const toKpi = (k: PackKpi): Kpi => ({
    ...k,
    group: "",
    period,
    mode: p.version,
    computed_at: figs.computed_at ?? p.prepared_at,
  });

  const completion = p.completion;
  const dictPct = completion && completion.dictionary_total ? Math.round((completion.dictionary_approved / completion.dictionary_total) * 100) : null;
  const funnelMax = Math.max(1, ...(figs.funnel ?? []).map((s) => Number(s.value) || 0));
  const archivedTotal = p.document_index?.archived_total ?? (p.document_index?.archived_documents ?? []).reduce((a, x) => a + x.n, 0);

  return (
    <div>
      <PageHeader
        code="M16"
        title={p.title}
        crumbs={[{ label: L("Funding packs", "حزم التمويل"), to: "/control/packs" }, { label: `${fmtDate(p.period.from)} ${rangeArrow()} ${fmtDate(p.period.to)}` }]}
        actions={
          <>
            <StatusChip p={p} />
            <Button size="sm" variant="outline" className="gap-1.5" disabled={!p.files.external || running} onClick={() => download(p, "external")}>
              <FileDown className="h-4 w-4" />
              {L("External PDF", "PDF الخارجية")}
            </Button>
            <Button size="sm" variant="outline" className="gap-1.5" disabled={!p.files.external_tables || running} onClick={() => download(p, "external_tables")}>
              <FileSpreadsheet className="h-4 w-4" />
              {L("External tables (Excel)", "الجداول الخارجية (Excel)")}
            </Button>
            {p.internal_allowed && (
              <>
                <Button size="sm" variant="outline" className="gap-1.5" disabled={!p.files.internal || running} onClick={() => download(p, "internal")}>
                  <FileDown className="h-4 w-4" />
                  {L("Internal PDF", "PDF الداخلية")}
                </Button>
                <Button size="sm" variant="outline" className="gap-1.5" disabled={!p.files.tables || running} onClick={() => download(p, "tables")}>
                  <FileSpreadsheet className="h-4 w-4" />
                  {L("Internal tables (Excel)", "الجداول الداخلية (Excel)")}
                </Button>
              </>
            )}
            {draft && canBuild && (
              <Button size="sm" variant="outline" className="gap-1.5" disabled={running || busy} onClick={rebuild}>
                <RefreshCw className={cn("h-4 w-4", running && "animate-spin")} />
                {L("Rebuild", "إعادة البناء")}
              </Button>
            )}
            {draft && canApprove && p.prepared_by_me && (
              <span className="self-center text-xs text-cc-mist-500">
                {L("You prepared this pack — a different staff member approves it.", "أنت من أعدّ هذه الحزمة — يعتمدها موظف آخر.")}
              </span>
            )}
            {draft && canApprove && !p.prepared_by_me && (
              <Button size="sm" className="gap-1.5 bg-cc-green-700 hover:bg-cc-green-700" disabled={!ready || busy} onClick={() => setConfirmApprove(true)}>
                <BadgeCheck className="h-4 w-4" />
                {L("Approve pack", "اعتماد الحزمة")}
              </Button>
            )}
          </>
        }
      />

      {running && (
        <div className="mb-4 rounded-xl border border-cc-green-500/40 bg-cc-green-50 px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-medium text-cc-green-700">
            <Loader2 className="h-4 w-4 animate-spin" />
            {L("Preparing the pack — computing figures and building the files…", "جارٍ تجهيز الحزمة — حساب الأرقام وبناء الملفات…")}
            <span className="ms-auto tabular-nums" dir="ltr">{p.job?.progress ?? 0}%</span>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white">
            <div className="h-full rounded-full bg-cc-green-500 transition-all" style={{ width: `${Math.max(5, p.job?.progress ?? 0)}%` }} />
          </div>
        </div>
      )}
      {p.job?.status === "failed" && !running && (
        <div className="mb-4 flex items-start gap-2 rounded-xl border border-cc-red-600/25 bg-cc-red-100 px-4 py-3 text-sm text-cc-red-600">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            {L("The last preparation failed.", "فشل آخر تجهيز.")} {p.job.error}
            {draft && canBuild && <span className="ms-1">{L("Use Rebuild to try again.", "استخدم إعادة البناء للمحاولة مجدداً.")}</span>}
          </div>
        </div>
      )}

      <div className="mb-5 grid gap-3 md:grid-cols-4">
        <MetaBox label={L("Period", "الفترة")}>
          <span>
            {fmtDate(p.period.from)} {rangeArrow()} {fmtDate(p.period.to)}
          </span>
        </MetaBox>
        <MetaBox label={L("Prepared", "الإعداد")} sub={p.prepared_by ?? undefined}>
          <span>{fmtDateTime(p.prepared_at)}</span>
        </MetaBox>
        <MetaBox label={L("Approved", "الاعتماد")} sub={p.approved_by ?? undefined}>
          {p.approved_at ? <span>{fmtDateTime(p.approved_at)}</span> : <span className="text-cc-mist-400">{L("Not yet", "لم تُعتمد بعد")}</span>}
        </MetaBox>
        <MetaBox label={L("You are viewing", "أنت تشاهد")}>
          <span className={cn("inline-flex items-center gap-1.5", p.version === "internal" ? "text-cc-ink-900" : "text-cc-ink-700")}>
            {p.version === "internal" ? <Eye className="h-4 w-4" /> : <Lock className="h-4 w-4" />}
            {p.version === "internal" ? L("Internal version (detailed)", "النسخة الداخلية (تفصيلية)") : L("External version (aggregated)", "النسخة الخارجية (مجمّعة)")}
          </span>
        </MetaBox>
      </div>

      {(p.data_completion_notes || (draft && canBuild)) && (
        <Card
          className="mb-5"
          title={L("Data-completion notes", "ملاحظات اكتمال البيانات")}
          actions={
            draft && canBuild ? (
              <Button size="sm" variant="ghost" className="h-7 gap-1 px-2 text-xs text-cc-green-700" onClick={() => setEdit(true)}>
                <Pencil className="h-3 w-3" />
                {L("Edit", "تعديل")}
              </Button>
            ) : undefined
          }
        >
          <p className="whitespace-pre-line text-sm text-cc-mist-600">{p.data_completion_notes || <span className="text-cc-mist-400">{L("No notes.", "لا توجد ملاحظات.")}</span>}</p>
        </Card>
      )}

      {!hasFigures ? (
        running ? null : <Empty>{L("The pack's figures are not available yet.", "أرقام الحزمة غير متاحة بعد.")}</Empty>
      ) : (
        <div className="space-y-6">
          {figs.computed_at && (
            <div className="text-[11px] text-cc-mist-400">
              {L("Figures computed", "حُسبت الأرقام في")} <span>{fmtDateTime(figs.computed_at)}</span>
              {draft && <span> · {L("a draft is recomputed on every rebuild; an approved pack is frozen", "المسودة يُعاد حسابها مع كل إعادة بناء؛ والحزمة المعتمدة مجمّدة")}</span>}
            </div>
          )}
          {p.sections.map((s) => (
            <section key={s.key}>
              <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-cc-green-700">{pick(s)}</h2>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
                {s.kpis.map((code) => {
                  const k = figs.kpis?.[code];
                  // the definition the pack was built with (an approved pack keeps its meaning), else today's
                  const kept = figs.definitions?.[code];
                  const def = kept && k
                    ? ({ code, group: "", group_en: "", group_ar: "", en: k.en, ar: k.ar, unit: k.unit, dataset: "", definition_en: "",
                         definition_ar: "", source_en: "", source_ar: "", method_en: "", method_ar: "", refresh_en: "", refresh_ar: "",
                         ...defBy[code], ...kept } as KpiDefinition)
                    : defBy[code];
                  return k ? <KpiCard key={code} k={toKpi(k)} def={def} /> : null;
                })}
              </div>
            </section>
          ))}

          <div className="grid gap-5 xl:grid-cols-2">
            {figs.funnel && figs.funnel.length > 0 && (
              <Card title={L("Investor funnel — investors registered in the period", "مسار المستثمرين — المسجلون في الفترة")}>
                <div className="space-y-2.5">
                  {figs.funnel.map((s, i) => {
                    const to = drillPath(s.drill, bi(s));
                    const w = ((Number(s.value) || 0) / funnelMax) * 100;
                    const row = (
                      <>
                        <div className="mb-1 flex items-center justify-between gap-2 text-xs">
                          <span className="font-medium text-cc-mist-700">{pick(s)}</span>
                          <span className="tabular-nums text-cc-mist-500" dir="ltr">
                            <b className="text-cc-ink-900">{fmtNumber(s.value)}</b>
                            {i > 0 && s.conversion_pct !== null && s.conversion_pct !== undefined && <span className="ms-2 text-[11px]">{fmtPct(s.conversion_pct)} ↓</span>}
                          </span>
                        </div>
                        <div className="h-6 overflow-hidden rounded-md bg-cc-mist-100">
                          <div className="h-full rounded-md bg-gradient-to-r from-cc-ink-900 to-[#2f6db5]" style={{ width: `${Math.max(w, s.value ? 2 : 0)}%`, opacity: 1 - i * 0.12 }} />
                        </div>
                      </>
                    );
                    return to ? (
                      <Link key={s.key} to={to} className="block rounded-lg p-1 transition hover:bg-cc-green-50">
                        {row}
                      </Link>
                    ) : (
                      <div key={s.key} className="p-1">
                        {row}
                      </div>
                    );
                  })}
                </div>
                <div className="mt-3 text-[11px] text-cc-mist-400">{L("Percentages are the conversion from the previous step.", "النسب هي التحويل من الخطوة السابقة.")}</div>
              </Card>
            )}

            {figs.counts && figs.counts.length > 0 && (
              <Card title={L("Platform at a glance", "المنصة في لمحة")}>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {figs.counts.map((c, i) => {
                    const to = drillPath(c.drill, bi(c));
                    const inner = (
                      <>
                        <div className="text-[11px] text-cc-mist-500">{pick(c)}</div>
                        <div className="mt-1 text-xl font-semibold tabular-nums text-cc-ink-900" dir="ltr" style={{ textAlign: "start" }}>
                          {fmtNumber(c.value)}
                        </div>
                      </>
                    );
                    return to ? (
                      <Link key={i} to={to} className="rounded-xl border border-cc-mist-100 bg-cc-mist-50/60 p-3 transition hover:border-cc-green-500/60 hover:bg-cc-green-50">
                        {inner}
                      </Link>
                    ) : (
                      <div key={i} className="rounded-xl border border-cc-mist-100 bg-cc-mist-50/60 p-3">
                        {inner}
                      </div>
                    );
                  })}
                </div>
              </Card>
            )}
          </div>

          {figs.reconciliation && figs.reconciliation.length > 0 && (
            <Card
              title={
                <span className="inline-flex items-center gap-2">
                  <Scale className="h-4 w-4 text-cc-green-500" />
                  {L("Reconciliation results", "نتائج المطابقة")}
                </span>
              }
              bodyClass="p-0"
            >
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-cc-mist-50 text-[11px] uppercase tracking-wide text-cc-mist-500">
                    <tr>
                      <th className="px-4 py-2 text-start font-medium">{L("Reconciliation", "المطابقة")}</th>
                      <th className="px-4 py-2 text-start font-medium">{L("Last run", "آخر تشغيل")}</th>
                      <th className="px-4 py-2 text-end font-medium">{L("Checked", "تم فحصه")}</th>
                      <th className="px-4 py-2 text-end font-medium">{L("Matched", "متطابق")}</th>
                      <th className="px-4 py-2 text-end font-medium">{L("Exceptions", "استثناءات")}</th>
                      <th className="px-4 py-2 text-end font-medium">{L("Open now", "مفتوحة الآن")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-cc-mist-100">
                    {figs.reconciliation.map((r) => (
                      <tr key={r.kind}>
                        <td className="px-4 py-2.5 font-medium text-cc-mist-700">{L(r.label, r.label_ar)}</td>
                        <td className="whitespace-nowrap px-4 py-2.5 text-cc-mist-500">
                          {r.available ? <span>{fmtDateTime(r.last_run)}</span> : <span className="text-cc-mist-400">{L("Not run yet", "لم تُشغَّل بعد")}</span>}
                        </td>
                        <td className="px-4 py-2.5 text-end tabular-nums" dir="ltr">{r.available ? fmtNumber(r.checked) : "—"}</td>
                        <td className="px-4 py-2.5 text-end tabular-nums text-cc-green-700" dir="ltr">{r.available ? fmtNumber(r.matched) : "—"}</td>
                        <td className="px-4 py-2.5 text-end tabular-nums" dir="ltr">{r.available ? fmtNumber(r.exceptions) : "—"}</td>
                        <td className={cn("px-4 py-2.5 text-end tabular-nums", r.open ? "font-semibold text-cc-red-600" : "text-cc-mist-400")} dir="ltr">
                          {fmtNumber(r.open)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          <div className="grid gap-5 xl:grid-cols-2">
            {completion && (
              <Card
                title={
                  <span className="inline-flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-cc-green-500" />
                    {L("Data completion", "اكتمال البيانات")}
                  </span>
                }
                actions={
                  <Link to="/control/quality" className="text-xs text-cc-green-700 hover:underline">
                    {L("Data quality →", "جودة البيانات ←")}
                  </Link>
                }
              >
                <div className="mb-4">
                  <div className="mb-1 flex items-center justify-between text-xs">
                    <Link to="/control/dictionary" className="inline-flex items-center gap-1 font-medium text-cc-mist-700 hover:text-cc-green-700">
                      <BookOpen className="h-3.5 w-3.5" />
                      {L("Approved dictionary definitions", "تعريفات القاموس المعتمدة")}
                    </Link>
                    <span className="tabular-nums text-cc-mist-500" dir="ltr">
                      {fmtNumber(completion.dictionary_approved)} / {fmtNumber(completion.dictionary_total)}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-cc-mist-100">
                    <div className="h-full rounded-full bg-cc-green-500" style={{ width: `${dictPct ?? 0}%` }} />
                  </div>
                </div>
                {completion.open_checks.length === 0 ? (
                  <div className="flex items-center gap-2 text-sm text-cc-green-700">
                    <CheckCircle2 className="h-4 w-4" />
                    {L("Every data-quality check passed when the pack was prepared.", "كل فحوص جودة البيانات ناجحة عند تجهيز الحزمة.")}
                  </div>
                ) : (
                  <ul className="space-y-1.5">
                    {completion.open_checks.map((c) => (
                      <li key={c.code} className="flex items-center justify-between gap-2 text-sm">
                        <span className="min-w-0 truncate text-cc-mist-700">
                          <span className="me-1.5 font-mono text-[10px] text-cc-mist-400">{c.code}</span>
                          {pick(c)}
                        </span>
                        {c.available ? (
                          <span className="shrink-0 rounded-full bg-cc-red-100 px-2 py-0.5 text-[11px] font-medium tabular-nums text-cc-red-600" dir="ltr">
                            {fmtNumber(c.failing)} / {fmtNumber(c.records)}
                          </span>
                        ) : (
                          <span className="shrink-0 rounded-full bg-cc-mist-100 px-2 py-0.5 text-[11px] text-cc-mist-500">{L("Not measurable yet", "غير قابل للقياس بعد")}</span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            )}

            {p.document_index && (
              <Card title={L("Index of supporting documents", "فهرس المستندات الداعمة")}>
                <div className="space-y-4 text-sm">
                  {(p.document_index.supporting_tables ?? []).length > 0 && (
                    <div>
                      <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-cc-mist-400">{L("Supporting tables", "الجداول الداعمة")}</div>
                      <ul className="space-y-1">
                        {(p.document_index.supporting_tables ?? [])
                          .filter((t) => p.version === "internal" || t.external)
                          .map((t) => (
                            <li key={t.key} className="flex items-center justify-between gap-2">
                              <span className="text-cc-mist-700">{pick(t)}</span>
                              {t.external ? (
                                <span className="text-[10px] text-cc-mist-400">{L("both versions", "النسختان")}</span>
                              ) : (
                                <span className="inline-flex items-center gap-1 text-[10px] text-cc-amber-600">
                                  <Lock className="h-3 w-3" />
                                  {L("internal only", "داخلية فقط")}
                                </span>
                              )}
                            </li>
                          ))}
                      </ul>
                    </div>
                  )}
                  <div className="grid grid-cols-2 gap-2">
                    <div className="rounded-xl bg-cc-mist-50 p-3">
                      <div className="text-[11px] text-cc-mist-500">{L("Archived operating documents", "المستندات التشغيلية المؤرشفة")}</div>
                      <div className="mt-1 text-lg font-semibold tabular-nums text-cc-ink-900" dir="ltr" style={{ textAlign: "start" }}>
                        {fmtNumber(archivedTotal)}
                      </div>
                    </div>
                    <div className="rounded-xl bg-cc-mist-50 p-3">
                      <div className="text-[11px] text-cc-mist-500">{L("Reports available on request", "تقارير متاحة عند الطلب")}</div>
                      <div className="mt-1 text-lg font-semibold tabular-nums text-cc-ink-900" dir="ltr" style={{ textAlign: "start" }}>
                        {fmtNumber((p.document_index.reports ?? []).length)}
                      </div>
                    </div>
                  </div>
                  {p.version === "internal" && (p.document_index.archived_documents ?? []).length > 0 && (
                    <ul className="space-y-1 text-xs">
                      {(p.document_index.archived_documents ?? []).map((x, i) => (
                        <li key={i} className="flex items-center justify-between gap-2">
                          <span className="text-cc-mist-600">
                            {x.type_en ? L(x.type_en, x.type_ar ?? x.type_en) : (valueLabel(x.document_type) ?? x.document_type.replace(/_/g, " "))}
                          </span>
                          <span className="flex items-center gap-2">
                            <StatusBadge value={x.archive_status} label={x.status_en ? L(x.status_en, x.status_ar ?? x.status_en) : x.archive_status.replace(/_/g, " ")} />
                            <span className="w-8 text-end tabular-nums text-cc-mist-700" dir="ltr">{fmtNumber(x.n)}</span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="text-[11px] text-cc-mist-400">
                    {L("Index only — the documents themselves are never included in a pack.", "فهرس فقط — المستندات نفسها لا تُضمَّن في أي حزمة.")}
                  </div>
                </div>
              </Card>
            )}
          </div>
        </div>
      )}

      {edit && <EditPackDialog p={p} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); q.refetch(); qc.invalidateQueries({ queryKey: ["control", "packs"] }); }} />}

      {confirmApprove && (
        <Dialog open onOpenChange={(v) => !v && setConfirmApprove(false)}>
          <DialogContent className="max-w-md">
            <DialogHeader>
              <DialogTitle>{L("Approve this pack?", "اعتماد هذه الحزمة؟")}</DialogTitle>
            </DialogHeader>
            <p className="text-sm text-cc-mist-600">
              {L(
                "Approving freezes the figures and tables as they are now; its files (both PDFs and both Excel tables) are marked approved with the date — and your name in the internal version — nothing is recomputed. The pack can no longer be edited or rebuilt — for newer figures, prepare a new pack.",
                "الاعتماد يجمّد الأرقام والجداول كما هي الآن، وتُعلَّم ملفاتها (ملفا PDF وجدولا Excel) بأنها معتمدة مع التاريخ — واسمك في النسخة الداخلية — دون إعادة حساب أي رقم. لا يمكن بعدها تعديل الحزمة أو إعادة بنائها — للأرقام الأحدث جهّز حزمة جديدة.",
              )}
            </p>
            <DialogFooter>
              <Button variant="outline" onClick={() => setConfirmApprove(false)} disabled={busy}>
                {L("Cancel", "إلغاء")}
              </Button>
              <Button className="gap-1.5 bg-cc-green-700 hover:bg-cc-green-700" onClick={approve} disabled={busy}>
                <BadgeCheck className="h-4 w-4" />
                {L("Approve and freeze", "اعتماد وتجميد")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}

function MetaBox({ label, sub, children }: { label: string; sub?: string; children: React.ReactNode }) {
  return (
    <div className="cc-card p-3.5 shadow-sm">
      <div className="text-[11px] text-cc-mist-400">{label}</div>
      <div className="mt-1 text-sm font-medium text-cc-ink-900">{children}</div>
      {sub && <div className="mt-0.5 text-[11px] text-cc-mist-400">{sub}</div>}
    </div>
  );
}

function EditPackDialog({ p, onClose, onSaved }: { p: Pack; onClose: () => void; onSaved: () => void }) {
  const { L } = useControl();
  const [title, setTitle] = useState(p.title);
  const [notes, setNotes] = useState(p.data_completion_notes);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await capi(`/packs/${p.id}/`, { method: "PATCH", body: { title: title.trim(), data_completion_notes: notes.trim() } });
      toast.success(L("Saved — rebuild the pack to refresh its files", "تم الحفظ — أعد بناء الحزمة لتحديث ملفاتها"));
      onSaved();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{L("Edit pack", "تعديل الحزمة")}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <Field label={L("Title", "العنوان")}>
            <Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label={L("Data-completion notes", "ملاحظات اكتمال البيانات")}>
            <Textarea rows={5} maxLength={4000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" onClick={save} disabled={busy || !title.trim()}>
            {L("Save", "حفظ")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default PacksPage;
