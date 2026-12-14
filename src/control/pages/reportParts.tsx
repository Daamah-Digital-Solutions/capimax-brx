// Shared pieces of the reports centre (M13): the library hook, a report's result view (tables,
// grouped tables, KPI grids) and the export / save / approve action bar.
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BadgeCheck, ChevronLeft, ChevronRight, FileSpreadsheet, FileText, Loader2, Save, Sheet } from "lucide-react";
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
import { FiltersPopover, useDatasetMeta } from "../components/DataTable";
import { KpiCard, useKpiDefs } from "../components/Kpi";
import { AR_RECORDS, countLabel, fmtBucket, fmtCountry, fmtMoneyIn, fmtNumber, fmtUnit, humanize, rangeArrow } from "../format";
import { useStartJob } from "../useJob";
import { bi, dataPath } from "../drill";
import type { Kpi, Period, QueryParams, Row } from "../types";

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
  sections: { dataset: string; en: string; ar: string; grouped: boolean; scope?: Partial<Record<"property" | "country" | "party" | "residence", boolean>>; filters?: string[] }[];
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
  /** The section's number in the report (sections can be left out of a run). */
  index?: number;
  /** The section also searches for something this role may not see: applied on the server, never sent back. */
  q_masked?: boolean;
  /** Scopes this section's list cannot take — it is then shown unscoped, and says so. */
  scope_not_applied?: string[];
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
  /** D7: a statement's balances for the period, from the account's own ledger. */
  balances?: { opening: string; money_in: string; money_out: string; closing: string; balance_now: string; ledger_matches_balance: boolean; source_en: string; source_ar: string; whole_account?: boolean; currency?: string; available_now?: string; reserved_now?: string; reserved_opening?: string; reserved_closing?: string };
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
/** A report run's per-section controls: each section filters and pages on its own (E1, E16). */
export interface SectionControls {
  filters: Record<string, Record<string, unknown>>;
  onFilters: (index: number, v: Record<string, unknown>) => void;
  /** Filter keys each section offers (by section number) — the library's list. */
  allowed: (string[] | undefined)[];
  onPage: (index: number, p: number) => void;
}

export function ReportResult({ data, page, onPage, controls }: { data: RunResult; page?: number; onPage?: (p: number) => void; controls?: SectionControls }) {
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
    return <div className="rounded-xl border border-dashed p-8 text-center text-sm text-cc-mist-400">{L("Nothing to show.", "لا يوجد ما يُعرض.")}</div>;
  }
  return (
    <div className="space-y-5">
      {data.sections.map((s, i) =>
        s.grouped ? (
          <GroupedSection key={s.index ?? i} s={s} controls={controls} />
        ) : (
          <TableSection key={s.index ?? i} s={s} page={page} onPage={controls ? (p) => controls.onPage(s.index ?? i, p) : onPage} controls={controls} />
        ),
      )}
    </div>
  );
}

const SCOPE_NAMES: Record<string, [string, string]> = {
  property: ["property", "العقار"],
  country: ["property country", "دولة العقار"],
  party: ["investor", "المستثمر"],
  residence: ["residence country", "دولة الإقامة"],
};

function SectionShell({ s, title, sub, controls, children }: { s: RunSection; title: string; sub?: React.ReactNode; controls?: SectionControls; children: React.ReactNode }) {
  const { L, lang } = useControl();
  const meta = useDatasetMeta(s.dataset);
  const idx = s.index ?? 0;
  const allowed = controls?.allowed[idx];
  const values = controls?.filters[String(idx)] ?? {};
  const fmeta = meta.data && allowed ? { ...meta.data, filters: meta.data.filters.filter((f) => allowed.includes(f.key)) } : undefined;
  const missing = (s.scope_not_applied ?? []).map((k) => SCOPE_NAMES[k]?.[lang === "ar" ? 1 : 0] ?? k);
  return (
    <section className="overflow-hidden cc-card">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cc-mist-100 bg-gradient-to-r from-cc-mist-50 to-white px-4 py-3">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-cc-ink-900">
          <span className="h-1.5 w-1.5 rounded-full bg-cc-green-500" />
          {title}
        </h3>
        <div className="flex flex-wrap items-center gap-3">
          {sub && <div className="text-[11px] text-cc-mist-500">{sub}</div>}
          {controls && fmeta && fmeta.filters.length > 0 && (
            <FiltersPopover meta={fmeta} values={values} count={Object.keys(values).length} onChange={(v) => controls.onFilters(idx, v)} />
          )}
        </div>
      </div>
      {missing.length > 0 && (
        <div className="border-b border-cc-amber-600/15 bg-cc-amber-100/60 px-4 py-2 text-[12px] text-cc-amber-600">
          {L(`This section cannot be narrowed by ${missing.join(", ")} — it is shown in full.`, `لا يمكن تضييق هذا القسم حسب ${missing.join("، ")} — يُعرض كاملاً.`)}
        </div>
      )}
      {children}
    </section>
  );
}

function TableSection({ s, page, onPage, controls }: { s: RunSection; page?: number; onPage?: (p: number) => void; controls?: SectionControls }) {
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
      s={s}
      controls={controls}
      title={pick(s)}
      sub={
        <span>
          {countLabel(total, ["record", "records"], AR_RECORDS)}
          {total > rows.length && ` · ${L("export the report for all of them", "صدّر التقرير للحصول عليها كلها")}`}
          {/* M13-C4: the same records as a list, where rows and columns can be picked and exported —
              offered only when the list can carry everything that narrows this section */}
          {total > 0 && !s.params.scope && !s.q_masked && (
            <>
              {" · "}
              <Link to={dataPath(s.dataset, s.params as QueryParams, bi(s))} className="font-medium text-cc-green-700 hover:underline">
                {L("Pick rows or columns", "اختر صفوفاً أو أعمدة")}
              </Link>
            </>
          )}
        </span>
      }
    >
      {!meta.data ? (
        <div className="flex justify-center py-8 text-cc-mist-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-cc-mist-100 bg-cc-mist-50/70 text-[11px] uppercase tracking-wide text-cc-mist-500">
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
                  <td colSpan={cols.length || 1} className="px-3 py-10 text-center text-sm text-cc-mist-400">
                    {L("No records match.", "لا توجد سجلات مطابقة.")}
                  </td>
                </tr>
              )}
              {rows.map((r) => (
                <tr key={r._id} className="border-b border-cc-mist-50 hover:bg-cc-green-50">
                  {cols.map((c) => (
                    <td
                      key={c.key}
                      className={cn(
                        "px-3 py-2 align-middle text-cc-mist-700",
                        isNumericType(c.type) && "whitespace-nowrap text-end",
                        // the same widths as the lists: free text keeps a readable width, short values stay on one line
                        (c.type === "text" || c.type === "") && "min-w-[9rem] max-w-[22rem]",
                        ["email", "country", "status", "date", "datetime", "ref"].includes(c.type) && "whitespace-nowrap",
                      )}
                    >
                      <CellValue col={c} value={r[c.key]} row={r} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
            {rows.length > 0 && s.totals && Object.keys(s.totals).length > 0 && (
              <tfoot>
                <tr className="border-t-2 border-cc-mist-200 bg-cc-mist-50 text-xs font-semibold text-cc-mist-700">
                  {cols.map((c, i) => (
                    <td key={c.key} className={cn("px-3 py-2", isNumericType(c.type) && "text-end")}>
                      {c.key in (s.totals ?? {}) ? (
                        <span dir="ltr" className="tabular-nums">
                          {["money", "credit", "debit"].includes(c.type)
                            ? fmtMoneyIn(s.totals?.[c.key], (s.totals?._ccy as Record<string, string> | undefined)?.[c.key])
                            : fmtUnit(s.totals?.[c.key], c.type === "percent" ? "percent" : "count")}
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
        <div className="flex items-center justify-end gap-1 px-3 py-2 text-xs text-cc-mist-500">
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

function GroupedSection({ s, controls }: { s: RunSection; controls?: SectionControls }) {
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
    <SectionShell s={s} controls={controls} title={pick(s)} sub={`${fmtNumber(s.groups?.length ?? 0)} ${L("groups", "مجموعة")}`}>
      {by.length === 0 ? (
        <div className="p-6 text-center text-sm text-cc-mist-400">{L("Grouping is restricted for your role.", "التجميع مقيد حسب صلاحيتك.")}</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-cc-mist-100 bg-cc-mist-50/70 text-[11px] uppercase tracking-wide text-cc-mist-500">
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
                  <tr key={i} className="border-b border-cc-mist-50 hover:bg-cc-green-50">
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
                          <div className="h-1.5 w-20 overflow-hidden rounded-full bg-cc-mist-100">
                            <div className="h-full rounded-full bg-cc-green-500" style={{ width: `${Math.min(100, share)}%` }} />
                          </div>
                          <span className="w-10 text-end text-[11px] tabular-nums text-cc-mist-500">{share.toFixed(1)}</span>
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-cc-mist-200 bg-cc-mist-50 text-xs font-semibold text-cc-mist-700">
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
    <div className="inline-flex overflow-hidden rounded-lg border border-cc-mist-200 bg-white">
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
            "inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-cc-mist-700 transition hover:bg-cc-green-50 disabled:opacity-40",
            i > 0 && "border-s border-cc-mist-200",
          )}
          title={L(`Download as ${t}`, `تنزيل بصيغة ${t}`)}
        >
          {busy === f ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Icon className="h-3.5 w-3.5 text-cc-green-700" />}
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
            <div className="mb-1 text-xs font-medium text-cc-mist-600">{L("Name", "الاسم")}</div>
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-cc-mist-600">{L("Description", "الوصف")}</div>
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
          <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" disabled={busy || !name.trim()} onClick={save}>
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
/** True when the period has not ended yet (UTC): its figures still move with the remaining days. */
export function periodStillOpen(p?: { to?: string | null } | null) {
  return !!p?.to && p.to >= new Date().toISOString().slice(0, 10);
}

/** M14-C5: approving a period that has not ended keeps an interim copy — said before approving. */
export function InterimNotice() {
  const { L } = useControl();
  return (
    <div className="flex items-start gap-2 rounded-lg border border-cc-amber-600/25 bg-cc-amber-100/60 px-3 py-2 text-xs text-cc-amber-600">
      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
      <span>
        {L(
          "This period has not ended yet: its figures will still move with the activity of its remaining days, so the copy is kept as an interim approval. Approve after the period ends for a final copy.",
          "هذه الفترة لم تنتهِ بعد: ستظل أرقامها تتحرك بنشاط أيامها المتبقية، فتُحفظ النسخة كاعتماد مرحلي. اعتمد بعد انتهاء الفترة للحصول على نسخة نهائية.",
        )}
      </span>
    </div>
  );
}

export function ApproveButton({
  body,
  disabled,
  trigger,
}: {
  body: Record<string, unknown>;
  disabled?: boolean;
  /** a screen's own button style; opens the same dialog */
  trigger?: (open: () => void) => ReactNode;
}) {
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
  const interim = periodStillOpen(body.period as { to?: string } | undefined);
  return (
    <>
      {trigger ? (
        trigger(() => setOpen(true))
      ) : (
        <Button size="sm" className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" disabled={disabled} onClick={() => setOpen(true)}>
          <BadgeCheck className="h-4 w-4" />
          {L("Approve & archive", "اعتماد وأرشفة")}
        </Button>
      )}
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
          {interim && <InterimNotice />}
          <Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder={L("Note (optional) — e.g. board meeting of …", "ملاحظة (اختياري) — مثل: اجتماع مجلس الإدارة بتاريخ …")} />
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              {L("Cancel", "إلغاء")}
            </Button>
            <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" disabled={busy} onClick={go}>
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
