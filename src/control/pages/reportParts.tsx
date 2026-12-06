// Shared pieces of the reports centre (M13): the library hook, a report's result view (tables,
// grouped tables, KPI grids) and the export / save / approve action bar.
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, ChevronLeft, ChevronRight, FileSpreadsheet, FileText, Loader2, Save, Sheet } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { CellValue, isNumericType } from "../components/Cell";
import { useDatasetMeta } from "../components/DataTable";
import { KpiCard, useKpiDefs } from "../components/Kpi";
import { AR_RECORDS, countLabel, fmtBucket, fmtCountry, fmtNumber, fmtUnit, humanize, rangeArrow } from "../format";
import { useStartJob } from "../useJob";
import type { Kpi, Period, Row } from "../types";

export interface LibraryReport {
  code: string;
  category: string;
  category_en: string;
  category_ar: string;
  en: string;
  ar: string;
  description_en: string;
  description_ar: string;
  kind: "table" | "kpis" | "pack" | string;
  subject: string | null;
  subject_en: string | null;
  subject_ar: string | null;
  subject_dataset: string | null;
  sections: { dataset: string; en: string; ar: string; grouped: boolean }[];
  kpis: string[];
  uses_period: boolean;
}

export interface Library {
  categories: { key: string; en: string; ar: string }[];
  subjects: { key: string; dataset: string; en: string; ar: string }[];
  reports: LibraryReport[];
  frequencies: { key: string; label: string }[];
  formats: string[];
}

export function useLibrary() {
  return useQuery({ queryKey: ["control", "report-library"], queryFn: () => capi<Library>("/reports/"), staleTime: 10 * 60_000 });
}

export interface TemplateRow {
  id: string;
  name: string;
  description: string;
  config: Record<string, unknown>;
  library_code: string;
  library: LibraryReport | null;
  dataset: string | null;
  dataset_en: string | null;
  dataset_ar: string | null;
  is_shared: boolean;
  owner: string | null;
  mine: boolean;
  created_at: string;
  updated_at: string;
  schedules: number;
}


export interface SeriesDef {
  key: string;
  fn: string;
  column: string | null;
  unit: string;
  en: string;
  ar: string;
}

export interface RunSection {
  dataset: string;
  en: string;
  ar: string;
  grouped: boolean;
  params: Record<string, unknown>;
  // table
  total?: number;
  page?: number;
  page_size?: number;
  rows?: Row[];
  totals?: Record<string, unknown>;
  columns?: string[];
  // grouped
  by?: string[];
  groups?: Record<string, unknown>[];
  series?: SeriesDef[];
  labels?: Record<string, Record<string, [string, string]>>;
}

export interface RunResult {
  report: Partial<LibraryReport> & { code: string; en: string; ar: string; kind: string };
  period: Period | null;
  subject: { id: string; label: string } | null;
  sections?: RunSection[];
  kpis?: Kpi[];
  template?: { id: string; name: string };
}

export function useTemplates() {
  return useQuery({ queryKey: ["control", "report-templates"], queryFn: () => capi<TemplateRow[]>("/reports/templates/") });
}

export function jobStatus(s: string, L: (en: string, ar: string) => string) {
  return (
    { queued: L("Queued", "في الانتظار"), running: L("Preparing", "قيد التجهيز"), done: L("Ready", "جاهز"), failed: L("Failed", "فشل") } as Record<string, string>
  )[s] ?? s;
}

// --------------------------------------------------------------------------- //
// Result view
// --------------------------------------------------------------------------- //
export function ReportResult({ data, page, onPage }: { data: RunResult; page?: number; onPage?: (p: number) => void }) {
  const { L } = useControl();
  const defs = useKpiDefs();
  const defBy = Object.fromEntries((defs.data?.kpis ?? []).map((d) => [d.code, d]));
  if (data.kpis) {
    return (
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5">
        {data.kpis.map((k) => (
          <KpiCard key={k.code} k={k} def={defBy[k.code]} />
        ))}
      </div>
    );
  }
  if (!data.sections?.length) {
    return <div className="rounded-xl border border-dashed p-8 text-center text-sm text-slate-400">{L("Nothing to show.", "لا يوجد ما يُعرض.")}</div>;
  }
  return (
    <div className="space-y-5">
      {data.sections.map((s, i) => (s.grouped ? <GroupedSection key={i} s={s} /> : <TableSection key={i} s={s} page={page} onPage={onPage} />))}
    </div>
  );
}

function SectionShell({ title, sub, children }: { title: string; sub?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-gradient-to-r from-slate-50 to-white px-4 py-3">
        <h3 className="text-sm font-semibold text-[#0b1f3a]">{title}</h3>
        {sub && <div className="text-[11px] text-slate-500">{sub}</div>}
      </div>
      {children}
    </section>
  );
}

function TableSection({ s, page, onPage }: { s: RunSection; page?: number; onPage?: (p: number) => void }) {
  const { L, pick } = useControl();
  const meta = useDatasetMeta(s.dataset);
  const cols = (s.columns ?? []).map((k) => meta.data?.columns.find((c) => c.key === k)).filter(Boolean) as NonNullable<typeof meta.data>["columns"];
  const rows = s.rows ?? [];
  const total = s.total ?? 0;
  const size = s.page_size ?? 50;
  const pages = Math.max(1, Math.ceil(total / size));
  const cur = s.page ?? page ?? 1;
  return (
    <SectionShell
      title={pick(s)}
      sub={
        <span>
          {countLabel(total, ["record", "records"], AR_RECORDS)}
          {total > rows.length && ` · ${L("export the report for all of them", "صدّر التقرير للحصول عليها كلها")}`}
        </span>
      }
    >
      {!meta.data ? (
        <div className="flex justify-center py-8 text-slate-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] uppercase tracking-wide text-slate-500">
                {cols.map((c) => (
                  <th key={c.key} className={cn("whitespace-nowrap px-3 py-2 text-start font-semibold", isNumericType(c.type) && "text-end")}>
                    {pick(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr>
                  <td colSpan={cols.length || 1} className="px-3 py-10 text-center text-sm text-slate-400">
                    {L("No records match.", "لا توجد سجلات مطابقة.")}
                  </td>
                </tr>
              )}
              {rows.map((r) => (
                <tr key={r._id} className="border-b border-slate-50 hover:bg-[#fbf7ea]">
                  {cols.map((c) => (
                    <td key={c.key} className={cn("px-3 py-2", isNumericType(c.type) && "text-end")}>
                      <CellValue col={c} value={r[c.key]} row={r} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
            {rows.length > 0 && s.totals && Object.keys(s.totals).length > 0 && (
              <tfoot>
                <tr className="border-t-2 border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700">
                  {cols.map((c, i) => (
                    <td key={c.key} className={cn("px-3 py-2", isNumericType(c.type) && "text-end")}>
                      {c.key in (s.totals ?? {}) ? (
                        <span dir="ltr" className="tabular-nums">
                          {fmtUnit(s.totals?.[c.key], ["money", "credit", "debit"].includes(c.type) ? "money" : c.type === "percent" ? "percent" : "count")}
                        </span>
                      ) : i === 0 ? (
                        L("Total (all matching)", "الإجمالي (كل المطابق)")
                      ) : null}
                    </td>
                  ))}
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
      {onPage && pages > 1 && (
        <div className="flex items-center justify-end gap-1 px-3 py-2 text-xs text-slate-500">
          <Button variant="ghost" size="icon" className="h-8 w-8" disabled={cur <= 1} onClick={() => onPage(cur - 1)}>
            <ChevronLeft className="h-4 w-4 rtl:rotate-180" />
          </Button>
          <span className="tabular-nums">
            {cur} / {pages}
          </span>
          <Button variant="ghost" size="icon" className="h-8 w-8" disabled={cur >= pages} onClick={() => onPage(cur + 1)}>
            <ChevronRight className="h-4 w-4 rtl:rotate-180" />
          </Button>
        </div>
      )}
    </SectionShell>
  );
}

function GroupedSection({ s }: { s: RunSection }) {
  const { L, pick, lang, valueLabel } = useControl();
  const meta = useDatasetMeta(s.dataset);
  const by = s.by ?? [];
  const series = s.series ?? [];
  const label = (b: string, v: unknown) => {
    if (v === null || v === undefined || v === "") return L("(none)", "(غير محدد)");
    const ch = s.labels?.[b]?.[String(v)];
    if (ch) return lang === "ar" ? ch[1] : ch[0];
    if (b.startsWith("period:")) return fmtBucket(b, v);
    const t = meta.data?.columns.find((x) => x.key === b)?.type;
    if (t === "country") return fmtCountry(v);
    return t === "status" ? valueLabel(String(v)) ?? humanize(String(v)) : String(v);
  };
  const byName = (b: string) => {
    if (b.startsWith("period:")) return L("Period", "الفترة");
    const c = meta.data?.columns.find((x) => x.key === b);
    return c ? pick(c) : b;
  };
  const first = series[0]?.key;
  const totalFirst = Number(s.totals?.[first ?? ""] ?? 0);
  return (
    <SectionShell title={pick(s)} sub={`${fmtNumber(s.groups?.length ?? 0)} ${L("groups", "مجموعة")}`}>
      {by.length === 0 ? (
        <div className="p-6 text-center text-sm text-slate-400">{L("Grouping is restricted for your role.", "التجميع مقيد حسب صلاحيتك.")}</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] uppercase tracking-wide text-slate-500">
                {by.map((b) => (
                  <th key={b} className="px-3 py-2 text-start font-semibold">
                    {byName(b)}
                  </th>
                ))}
                {series.map((m) => (
                  <th key={m.key} className="px-3 py-2 text-end font-semibold">
                    {pick(m)}
                  </th>
                ))}
                {first && <th className="w-40 px-3 py-2 text-end font-semibold">%</th>}
              </tr>
            </thead>
            <tbody>
              {(s.groups ?? []).map((g, i) => {
                const share = totalFirst ? (100 * Number(g[first ?? ""] ?? 0)) / totalFirst : 0;
                return (
                  <tr key={i} className="border-b border-slate-50 hover:bg-[#fbf7ea]">
                    {by.map((b) => (
                      <td key={b} className="px-3 py-2">
                        {label(b, g[b])}
                      </td>
                    ))}
                    {series.map((m) => (
                      <td key={m.key} className="px-3 py-2 text-end tabular-nums" dir="ltr">
                        {fmtUnit(g[m.key], m.unit)}
                      </td>
                    ))}
                    {first && (
                      <td className="px-3 py-2">
                        <div className="flex items-center justify-end gap-2">
                          <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-100">
                            <div className="h-full rounded-full bg-[#c9a227]" style={{ width: `${Math.min(100, share)}%` }} />
                          </div>
                          <span className="w-10 text-end text-[11px] tabular-nums text-slate-500">{share.toFixed(1)}</span>
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700">
                <td className="px-3 py-2" colSpan={by.length}>
                  {L("Total", "الإجمالي")}
                </td>
                {series.map((m) => (
                  <td key={m.key} className="px-3 py-2 text-end tabular-nums" dir="ltr">
                    {fmtUnit(s.totals?.[m.key], m.unit)}
                  </td>
                ))}
                {first && <td />}
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </SectionShell>
  );
}

// --------------------------------------------------------------------------- //
// Export buttons
// --------------------------------------------------------------------------- //
export function ExportButtons({ path, body, disabled }: { path: string; body: Record<string, unknown>; disabled?: boolean }) {
  const { L, can } = useControl();
  const startJob = useStartJob();
  const [busy, setBusy] = useState("");
  if (!can("export", "masked")) return null;
  const items: [string, string, React.ElementType][] = [
    ["xlsx", "Excel", FileSpreadsheet],
    ["csv", "CSV", Sheet],
    ["pdf", "PDF", FileText],
  ];
  return (
    <div className="inline-flex overflow-hidden rounded-lg border border-slate-200 bg-white">
      {items.map(([f, t, Icon], i) => (
        <button
          key={f}
          disabled={disabled || !!busy}
          onClick={async () => {
            setBusy(f);
            await startJob(path, { ...body, format: f });
            setBusy("");
          }}
          className={cn(
            "inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-[#fdf8e6] disabled:opacity-40",
            i > 0 && "border-s border-slate-200",
          )}
          title={L(`Download as ${t}`, `تنزيل بصيغة ${t}`)}
        >
          {busy === f ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Icon className="h-3.5 w-3.5 text-[#9a7a12]" />}
          {t}
        </button>
      ))}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Save as template
// --------------------------------------------------------------------------- //
export function SaveTemplateDialog({
  open,
  onOpenChange,
  defaultName,
  defaultDescription = "",
  defaultShared = true,
  payload,
  templateId,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  defaultName: string;
  defaultDescription?: string;
  defaultShared?: boolean;
  /** library_code + config, or config of a custom report. */
  payload: Record<string, unknown>;
  /** When set, the existing template is updated instead of a new one created. */
  templateId?: string;
  onSaved?: (t: { id: string; name: string }) => void;
}) {
  const { L } = useControl();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [name, setName] = useState(defaultName);
  const [description, setDescription] = useState(defaultDescription);
  const [shared, setShared] = useState(defaultShared);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const body = { ...payload, name, description, is_shared: shared };
      const t = templateId
        ? await capi<{ id: string; name: string }>(`/reports/templates/${templateId}/`, { method: "PATCH", body })
        : await capi<{ id: string; name: string }>("/reports/templates/", { body });
      qc.invalidateQueries({ queryKey: ["control", "report-templates"] });
      onSaved?.(t);
      toast.success(L("Template saved.", "تم حفظ القالب."), {
        action: { label: L("Open templates", "فتح القوالب"), onClick: () => navigate("/control/reports/templates") },
      });
      onOpenChange(false);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{templateId ? L("Update template", "تحديث القالب") : L("Save as template", "حفظ كقالب")}</DialogTitle>
          <DialogDescription>
            {L("A template keeps the report and its settings so it can be run, exported or scheduled again.", "يحفظ القالب التقرير وإعداداته لتشغيله أو تصديره أو جدولته مرة أخرى.")}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div>
            <div className="mb-1 text-xs font-medium text-slate-600">{L("Name", "الاسم")}</div>
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-slate-600">{L("Description", "الوصف")}</div>
            <Textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <label className="flex items-center justify-between rounded-lg border px-3 py-2 text-sm">
            {L("Shared with other staff", "مشترك مع باقي الموظفين")}
            <Switch checked={shared} onCheckedChange={setShared} />
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button className="bg-[#0f2744] hover:bg-[#163a63]" disabled={busy || !name.trim()} onClick={save}>
            {busy ? <Loader2 className="me-1.5 h-4 w-4 animate-spin" /> : <Save className="me-1.5 h-4 w-4" />}
            {L("Save", "حفظ")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --------------------------------------------------------------------------- //
// Approve & archive (M14-C5)
// --------------------------------------------------------------------------- //
export function ApproveButton({ body, disabled }: { body: Record<string, unknown>; disabled?: boolean }) {
  const { L, can } = useControl();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  if (!can("approve", "full")) return null;
  const go = async () => {
    setBusy(true);
    try {
      await capi("/history/approved/", { body: { ...body, note } });
      toast.success(L("Approved and archived with its figures and file.", "اعتُمد وأُرشف بأرقامه وملفه."), {
        action: { label: L("Open archive", "فتح الأرشيف"), onClick: () => navigate("/control/history/approved") },
      });
      setOpen(false);
      setNote("");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button size="sm" className="gap-1.5 bg-[#0f2744] hover:bg-[#163a63]" disabled={disabled} onClick={() => setOpen(true)}>
        <BadgeCheck className="h-4 w-4" />
        {L("Approve & archive", "اعتماد وأرشفة")}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{L("Approve & archive this report", "اعتماد هذا التقرير وأرشفته")}</DialogTitle>
            <DialogDescription>
              {L(
                "The figures are frozen as they are now, with a PDF copy and a fingerprint. Later corrections are recorded against this approved copy.",
                "تُجمَّد الأرقام كما هي الآن مع نسخة PDF وبصمة. أي تصحيحات لاحقة تُسجَّل مقابل هذه النسخة المعتمدة.",
              )}
            </DialogDescription>
          </DialogHeader>
          <Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder={L("Note (optional) — e.g. board meeting of …", "ملاحظة (اختياري) — مثل: اجتماع مجلس الإدارة بتاريخ …")} />
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              {L("Cancel", "إلغاء")}
            </Button>
            <Button className="bg-[#0f2744] hover:bg-[#163a63]" disabled={busy} onClick={go}>
              {busy && <Loader2 className="me-1.5 h-4 w-4 animate-spin" />}
              {L("Approve", "اعتماد")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

export const KIND_LABEL: Record<string, [string, string]> = {
  table: ["Report", "تقرير"],
  statement: ["Statement", "كشف"],
  kpis: ["Indicators", "مؤشرات"],
  pack: ["Funding pack", "حزمة تمويل"],
};
