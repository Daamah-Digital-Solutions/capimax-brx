import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Database, Eye, Layers, ListChecks, Plus, Rows3, Save, Search, Sigma, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectGroup, SelectItem, SelectLabel, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { rangeArrow } from "../format";
import { capi } from "../api";
import { retryUnlessRefused } from "../components/DataTable";
import { useControl } from "../ControlContext";
import { ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import type { ColumnMeta, DatasetMeta, FilterMeta, GroupResult, Period, QueryParams, QueryResult } from "../types";
import { ApproveButton, ExportButtons, ReportResult, SaveTemplateDialog, type RunResult, type RunSection } from "./reportParts";

interface DatasetInfo {
  key: string;
  en: string;
  ar: string;
  module: string;
  entity: string;
  description_en: string;
  description_ar: string;
  has_period: boolean;
  columns: number;
}

interface Template {
  id: string;
  name: string;
  description: string;
  config: Record<string, unknown>;
  library_code: string;
  is_shared: boolean;
  mine: boolean;
  /** The template also searches for something this role may not see (personal data): it is applied
   *  on the server — the preview then runs the template itself, so the screen matches its files. */
  q_masked?: boolean;
}

type Measure = { fn: string; column: string | null };
type Mode = "list" | "summary";

const FNS: { key: string; en: string; ar: string; numeric?: boolean }[] = [
  { key: "count", en: "Number of records", ar: "عدد السجلات" },
  { key: "distinct", en: "Number of different", ar: "عدد القيم المختلفة" },
  { key: "sum", en: "Total", ar: "الإجمالي", numeric: true },
  { key: "avg", en: "Average", ar: "المتوسط", numeric: true },
  { key: "min", en: "Lowest", ar: "الأدنى" },
  { key: "max", en: "Highest", ar: "الأعلى" },
];
const UNITS: [string, string, string][] = [
  ["day", "Day", "اليوم"],
  ["week", "Week", "الأسبوع"],
  ["month", "Month", "الشهر"],
  ["quarter", "Quarter", "الربع"],
  ["year", "Year", "السنة"],
];
const NUMERIC = ["money", "number", "int", "percent"];
const DATE = ["date", "datetime"];

/** M13-S2 — custom report builder: one data source, its columns or a grouped summary, filters, preview, save. */
export default function ReportBuilderPage() {
  const { L, pick, lang } = useControl();
  const [sp, setSp] = useSearchParams();
  const templateId = sp.get("template") || "";

  const datasets = useQuery({ queryKey: ["control", "datasets"], queryFn: () => capi<DatasetInfo[]>("/datasets/"), staleTime: 10 * 60_000 });
  const tpl = useQuery({
    queryKey: ["control", "report-template", templateId],
    queryFn: () => capi<Template>(`/reports/templates/${templateId}/`),
    enabled: !!templateId,
  });

  const [dataset, setDataset] = useState("");
  const [mode, setMode] = useState<Mode>("list");
  const [columns, setColumns] = useState<string[]>([]);
  const [sort, setSort] = useState("");
  const [filters, setFilters] = useState<Record<string, unknown>>({});
  const [q, setQ] = useState("");
  const [includeTest, setIncludeTest] = useState(false);
  const [groupBy, setGroupBy] = useState<string[]>([]);
  const [measures, setMeasures] = useState<Measure[]>([{ fn: "count", column: null }]);
  const [preset, setPreset] = useState<Preset>("all");
  const [period, setPeriod] = useState<Period>(presetPeriod("all"));
  const [page, setPage] = useState(1);
  const [saveOpen, setSaveOpen] = useState(false);
  const [loadedFrom, setLoadedFrom] = useState("");

  // Same cache key as useDatasetMeta, but only asked for once a source is chosen.
  const meta = useQuery({
    queryKey: ["control", "meta", dataset],
    queryFn: () => capi<DatasetMeta>(`/datasets/${dataset}/`),
    enabled: !!dataset,
    staleTime: 5 * 60_000,
    retry: retryUnlessRefused,
  });
  const m = dataset ? meta.data : undefined;

  // Editing a saved template: load its settings once.
  useEffect(() => {
    const t = tpl.data;
    if (!t || t.library_code || loadedFrom === t.id) return;
    const c = t.config as QueryParams & { dataset?: string; measures?: Measure[] };
    setDataset(String(c.dataset || ""));
    setColumns(c.columns ?? []);
    setSort(c.sort ?? "");
    setFilters(c.filters ?? {});
    setQ(c.q ?? "");
    setIncludeTest(!!c.include_test);
    setGroupBy(c.group_by ?? []);
    setMeasures(c.measures?.length ? c.measures.map((x) => ({ fn: x.fn || "count", column: x.column ?? null })) : [{ fn: "count", column: null }]);
    setMode(c.group_by?.length ? "summary" : "list");
    setLoadedFrom(t.id);
  }, [tpl.data, loadedFrom]);

  const pickDataset = (k: string) => {
    setDataset(k);
    setColumns([]);
    setSort("");
    setFilters({});
    setQ("");
    setGroupBy([]);
    setMeasures([{ fn: "count", column: null }]);
    setPage(1);
  };

  const colBy = useMemo(() => Object.fromEntries((m?.columns ?? []).map((c) => [c.key, c])), [m]);
  const measureDefs = useMemo(
    () =>
      measures.map((x, i) => {
        const c = x.column ? colBy[x.column] : undefined;
        const f = FNS.find((f) => f.key === x.fn) ?? FNS[0];
        const unit = x.fn === "count" || x.fn === "distinct" ? "count" : c?.type === "money" ? "money" : c?.type === "percent" ? "percent" : "number";
        return {
          as: `m${i}`,
          fn: x.fn,
          column: x.fn === "count" ? null : x.column,
          unit,
          en: x.fn === "count" ? f.en : `${f.en} · ${c?.en ?? "?"}`,
          ar: x.fn === "count" ? f.ar : `${f.ar} · ${c?.ar ?? "?"}`,
        };
      }),
    [measures, colBy],
  );
  const measuresValid = measureDefs.every((d) => d.fn === "count" || (d.column && colBy[d.column]));

  // What is saved as the template.
  const config = useMemo(() => {
    const c: Record<string, unknown> = { dataset };
    const f = Object.fromEntries(Object.entries(filters).filter(([, v]) => !(v === undefined || v === "" || (Array.isArray(v) && !v.length))));
    if (Object.keys(f).length) c.filters = f;
    if (q.trim()) c.q = q.trim();
    if (includeTest) c.include_test = true;
    if (mode === "list") {
      if (columns.length) c.columns = columns;
      if (sort) c.sort = sort;
    } else {
      c.group_by = groupBy;
      c.measures = measureDefs;
    }
    return c;
  }, [dataset, filters, q, includeTest, mode, columns, sort, groupBy, measureDefs]);

  const usePeriod = !!m?.has_period;
  const ready = !!m && (mode === "list" || (groupBy.length > 0 && measuresValid));
  const runPeriod = usePeriod ? period : undefined;

  const dirty = !templateId || JSON.stringify(normalise(config)) !== JSON.stringify(normalise(tpl.data?.config ?? {}));
  const qMasked = !!tpl.data?.q_masked;
  const preview = useQuery({
    queryKey: ["control", "builder-preview", config, runPeriod, page, qMasked && !dirty],
    enabled: ready,
    placeholderData: keepPreviousData,
    queryFn: async (): Promise<RunResult> => {
      if (qMasked && !dirty) {
        return capi<RunResult>(`/reports/templates/${templateId}/run/`, { body: { period: runPeriod, page, page_size: 25 } });
      }
      const base: QueryParams = { filters: config.filters as QueryParams["filters"], q: config.q as string, include_test: includeTest, period: runPeriod };
      const head = { dataset, en: m!.en, ar: m!.ar, params: base as Record<string, unknown> };
      let section: RunSection;
      if (mode === "list") {
        const res = await capi<QueryResult>(`/datasets/${dataset}/query/`, { body: { ...base, columns: columns.length ? columns : undefined, sort: sort || undefined, page, page_size: 25 } });
        section = { ...head, grouped: false, ...res };
      } else {
        const res = await capi<GroupResult>(`/datasets/${dataset}/group/`, { body: { ...base, group_by: groupBy, measures: measureDefs } });
        const labels: RunSection["labels"] = { ...(res.labels ?? {}) };
        for (const b of res.by) if (colBy[b]?.choices && Object.keys(colBy[b].choices).length) labels[b] = colBy[b].choices;
        section = {
          ...head,
          grouped: true,
          by: res.by,
          groups: res.groups,
          totals: res.totals,
          series: measureDefs.map((d) => ({ key: d.as, fn: d.fn, column: d.column, unit: d.unit, en: d.en, ar: d.ar })),
          labels,
        };
      }
      return { report: { code: "", en: m!.en, ar: m!.ar, kind: "table" }, period: runPeriod ?? null, subject: null, sections: [section] };
    },
  });

  const savedConfig = tpl.data && !tpl.data.library_code ? JSON.stringify(tpl.data.config) : "";
  const title = templateId && tpl.data ? tpl.data.name : L("Custom report builder", "منشئ التقارير المخصصة");

  if (datasets.isLoading || (templateId && tpl.isLoading)) return <Loading />;
  if (datasets.error) return <ErrorBox error={datasets.error} />;
  if (tpl.error) return <ErrorBox error={tpl.error} />;
  if (tpl.data?.library_code) {
    return (
      <div>
        <PageHeader code="M13-S2" title={tpl.data.name} crumbs={[{ label: L("Saved templates", "القوالب المحفوظة"), to: "/control/reports/templates" }]} />
        <div className="rounded-xl border border-cc-mist-200 bg-cc-mist-100 p-4 text-sm text-cc-ink-700">
          {L("This template is a library report with its settings. Run it from the templates page or open the report: ", "هذا القالب تقرير من المكتبة بإعداداته. شغّله من صفحة القوالب أو افتح التقرير: ")}
          <Link className="font-semibold underline" to={`/control/reports/run/${tpl.data.library_code}${tpl.data.config.subject_id ? `?subject=${tpl.data.config.subject_id}` : ""}`}>
            {tpl.data.library_code}
          </Link>
        </div>
      </div>
    );
  }

  const modules = Array.from(new Set((datasets.data ?? []).map((d) => d.module)));
  const dsInfo = datasets.data?.find((d) => d.key === dataset);

  return (
    <div>
      <PageHeader
        code="M13-S2"
        title={title}
        intro={L(
          "Pick a data source, choose its columns or summarise it by up to two dimensions, filter it, preview it live, then save it as a template to run, export or schedule.",
          "اختر مصدر البيانات، ثم اختر أعمدته أو لخّصه حسب بُعدين كحد أقصى، وطبّق الفلاتر، وشاهد المعاينة مباشرة، ثم احفظه كقالب لتشغيله أو تصديره أو جدولته.",
        )}
        crumbs={[
          { label: L("Reports library", "مكتبة التقارير"), to: "/control/reports" },
          ...(templateId ? [{ label: L("Saved templates", "القوالب المحفوظة"), to: "/control/reports/templates" }] : []),
        ]}
        actions={
          <>
            {templateId && !dirty ? (
              <ExportButtons path={`/reports/templates/${templateId}/export/`} body={{ period: runPeriod }} />
            ) : mode === "list" && ready ? (
              <ExportButtons path={`/datasets/${dataset}/export/`} body={{ ...config, period: runPeriod, title: tpl.data?.name || pick(m!) }} />
            ) : null}
            {templateId && !dirty && <ApproveButton body={{ template: templateId, period: runPeriod, title }} />}
            {templateId && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  pickDataset("");
                  setMode("list");
                  setIncludeTest(false);
                  setLoadedFrom("");
                  setSp({});
                }}
              >
                <Plus className="me-1.5 h-4 w-4" />
                {L("New report", "تقرير جديد")}
              </Button>
            )}
            <Button size="sm" className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" disabled={!ready || (!!templateId && !dirty)} onClick={() => setSaveOpen(true)}>
              <Save className="h-4 w-4" />
              {templateId && tpl.data?.mine ? L("Save changes", "حفظ التعديلات") : L("Save as template", "حفظ كقالب")}
            </Button>
          </>
        }
      />
      {savedConfig && !dirty && (
        <div className="mb-4 rounded-xl border border-cc-green-200 bg-cc-green-50 px-4 py-2 text-xs text-cc-green-700">{L("Showing the saved template. Change anything to edit it.", "يُعرض القالب المحفوظ. غيّر أي شيء لتعديله.")}</div>
      )}

      <div className="grid gap-5 xl:grid-cols-[22rem_1fr]">
        {/* ------------------------------ settings ------------------------------ */}
        <div className="space-y-4">
          <Step n={1} icon={Database} title={L("Data source", "مصدر البيانات")}>
            <Select value={dataset} onValueChange={pickDataset}>
              <SelectTrigger>
                <SelectValue placeholder={L("Choose what the report is about…", "اختر موضوع التقرير…")} />
              </SelectTrigger>
              <SelectContent className="max-h-96">
                {modules.map((mod) => (
                  <SelectGroup key={mod}>
                    <SelectLabel className="text-[10px] uppercase tracking-wide text-cc-green-700">{mod}</SelectLabel>
                    {datasets.data!
                      .filter((d) => d.module === mod)
                      .map((d) => (
                        <SelectItem key={d.key} value={d.key}>
                          {pick(d)}
                        </SelectItem>
                      ))}
                  </SelectGroup>
                ))}
              </SelectContent>
            </Select>
            {dsInfo && <p className="mt-2 text-[11px] leading-relaxed text-cc-mist-500">{lang === "ar" ? dsInfo.description_ar : dsInfo.description_en}</p>}
          </Step>

          {dataset && meta.isLoading && <Loading />}
          {m && (
            <>
              <Step n={2} icon={Layers} title={L("Report type", "نوع التقرير")}>
                <div className="grid grid-cols-2 gap-1 rounded-xl bg-cc-mist-100 p-1">
                  {(
                    [
                      ["list", Rows3, L("List of records", "قائمة سجلات")],
                      ["summary", Sigma, L("Summary", "ملخص مجمّع")],
                    ] as [Mode, React.ElementType, string][]
                  ).map(([k, Icon, t]) => (
                    <button
                      key={k}
                      onClick={() => {
                        setMode(k);
                        setPage(1);
                      }}
                      className={cn("inline-flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-sm", mode === k ? "bg-white font-medium text-cc-ink-900 shadow-sm" : "text-cc-mist-500")}
                    >
                      <Icon className="h-4 w-4" />
                      {t}
                    </button>
                  ))}
                </div>
              </Step>

              {mode === "list" ? (
                <Step n={3} icon={ListChecks} title={L("Columns & order", "الأعمدة والترتيب")}>
                  <ColumnPicker meta={m} value={columns} onChange={setColumns} />
                  <div className="mt-3 flex gap-2">
                    <Select value={sort.replace(/^-/, "") || "__default"} onValueChange={(v) => setSort(v === "__default" ? "" : (sort.startsWith("-") ? "-" : "") + v)}>
                      <SelectTrigger className="h-9 flex-1 text-xs">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent className="max-h-80">
                        <SelectItem value="__default">{L("Default order", "الترتيب الافتراضي")}</SelectItem>
                        {m.columns
                          .filter((c) => c.sortable)
                          .map((c) => (
                            <SelectItem key={c.key} value={c.key}>
                              {pick(c)}
                            </SelectItem>
                          ))}
                      </SelectContent>
                    </Select>
                    <Button
                      variant="outline"
                      size="icon"
                      className="h-9 w-9"
                      disabled={!sort}
                      title={sort.startsWith("-") ? L("Descending", "تنازلي") : L("Ascending", "تصاعدي")}
                      onClick={() => setSort(sort.startsWith("-") ? sort.slice(1) : `-${sort}`)}
                    >
                      {sort.startsWith("-") ? <ArrowDown className="h-4 w-4" /> : <ArrowUp className="h-4 w-4" />}
                    </Button>
                  </div>
                </Step>
              ) : (
                <Step n={3} icon={Sigma} title={L("Group by & measures", "التجميع والمقاييس")}>
                  <div className="mb-1 text-[11px] font-medium text-cc-mist-500">{L("Group by (up to two)", "التجميع حسب (حتى بُعدين)")}</div>
                  <div className="space-y-2">
                    {groupBy.map((g, i) => (
                      <GroupByRow key={i} meta={m} value={g} onChange={(v) => setGroupBy(groupBy.map((x, j) => (j === i ? v : x)))} onRemove={() => setGroupBy(groupBy.filter((_, j) => j !== i))} />
                    ))}
                    {groupBy.length < 2 && (
                      <Button variant="outline" size="sm" className="w-full border-dashed" onClick={() => setGroupBy([...groupBy, firstGroupable(m)])}>
                        <Plus className="me-1.5 h-4 w-4" />
                        {L("Add a dimension", "إضافة بُعد")}
                      </Button>
                    )}
                  </div>
                  <div className="mb-1 mt-4 text-[11px] font-medium text-cc-mist-500">{L("Measures (up to six)", "المقاييس (حتى ستة)")}</div>
                  <div className="space-y-2">
                    {measures.map((x, i) => (
                      <MeasureRow
                        key={i}
                        meta={m}
                        value={x}
                        onChange={(v) => setMeasures(measures.map((y, j) => (j === i ? v : y)))}
                        onRemove={measures.length > 1 ? () => setMeasures(measures.filter((_, j) => j !== i)) : undefined}
                      />
                    ))}
                    {measures.length < 6 && (
                      <Button variant="outline" size="sm" className="w-full border-dashed" onClick={() => setMeasures([...measures, { fn: "sum", column: m.columns.find((c) => c.sortable && NUMERIC.includes(c.type))?.key ?? null }])}>
                        <Plus className="me-1.5 h-4 w-4" />
                        {L("Add a measure", "إضافة مقياس")}
                      </Button>
                    )}
                  </div>
                </Step>
              )}

              <Step n={4} icon={Search} title={L("Filters", "الفلاتر")}>
                {m.searchable && <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Contains text…", "يحتوي على نص…")} className="mb-3 h-9 text-sm" />}
                <div className="space-y-3">
                  {m.filters.map((f) => (
                    <FilterInput key={f.key} f={f} value={filters[f.key]} onChange={(v) => setFilters({ ...filters, [f.key]: v })} />
                  ))}
                </div>
                <label className="mt-3 flex items-center justify-between rounded-lg border border-dashed px-3 py-2 text-xs text-cc-mist-600">
                  {L("Include test records", "تضمين سجلات الاختبار")}
                  <Switch checked={includeTest} onCheckedChange={setIncludeTest} />
                </label>
              </Step>
            </>
          )}
        </div>

        {/* ------------------------------ preview ------------------------------ */}
        <div className="min-w-0">
          {m && usePeriod && (
            <div className="mb-3 cc-card/70 p-3">
              <PeriodPicker
                preset={preset}
                period={period}
                onChange={(a, b) => {
                  setPreset(a);
                  setPeriod(b);
                  setPage(1);
                }}
              />
              <p className="mt-1.5 text-[11px] text-cc-mist-400">
                {L("The period is chosen each time the report runs; a schedule uses the period it covers.", "تُختار الفترة عند كل تشغيل؛ والجدولة تستخدم الفترة التي تغطيها.")}
              </p>
            </div>
          )}
          {qMasked && (
            <div className="mb-3 rounded-lg border border-cc-amber-600/20 bg-cc-amber-100/60 px-3 py-2 text-[12px] text-cc-amber-600">
              {L(
                "This template also searches for something your role cannot see. The preview, its files and its approval apply that search; a change made here starts a new report without it.",
                "يبحث هذا القالب أيضاً عن قيمة لا يسمح دورك برؤيتها. المعاينة وملفاته واعتماده تطبّق هذا البحث؛ وأي تعديل هنا يبدأ تقريراً جديداً بدونه.",
              )}
            </div>
          )}
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-cc-mist-500">
            <Eye className="h-4 w-4 text-cc-green-700" />
            {L("Live preview", "معاينة مباشرة")}
            {preview.isFetching && <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-cc-green-500" />}
          </div>
          {!m ? (
            <Placeholder text={L("Choose a data source to start.", "اختر مصدر البيانات للبدء.")} />
          ) : !ready ? (
            <Placeholder text={mode === "summary" && !groupBy.length ? L("Add a dimension to group by.", "أضف بُعداً للتجميع.") : L("Complete the measures.", "أكمل المقاييس.")} />
          ) : preview.error ? (
            <ErrorBox error={preview.error} />
          ) : preview.isLoading ? (
            <Loading />
          ) : preview.data ? (
            <div className={cn("transition-opacity", preview.isFetching && "opacity-60")}>
              <ReportResult data={preview.data} page={page} onPage={setPage} />
              {mode === "summary" && !templateId && (
                <p className="mt-2 text-[11px] text-cc-mist-400">{L("Save the summary as a template to export it to Excel, CSV or PDF.", "احفظ الملخص كقالب لتصديره إلى Excel أو CSV أو PDF.")}</p>
              )}
            </div>
          ) : null}
        </div>
      </div>

      {saveOpen && (
        <SaveTemplateDialog
          open
          onOpenChange={setSaveOpen}
          templateId={templateId && tpl.data?.mine ? templateId : undefined}
          defaultName={tpl.data?.name ?? pick(m ?? { en: "", ar: "" })}
          defaultDescription={tpl.data?.description ?? ""}
          defaultShared={tpl.data?.is_shared ?? true}
          payload={{ config }}
          onSaved={(t) => {
            setLoadedFrom("");
            setSp({ template: t.id }, { replace: true });
            tpl.refetch();
          }}
        />
      )}
    </div>
  );
}

/** Same config, same JSON (key order and empty values don't count as changes). */
function normalise(c: Record<string, unknown>) {
  const keys = ["dataset", "columns", "filters", "sort", "q", "group_by", "measures", "include_test"];
  const out: Record<string, unknown> = {};
  for (const k of keys) {
    const v = c[k];
    if (v === undefined || v === "" || v === false || (Array.isArray(v) && !v.length) || (v && typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length)) continue;
    if (k === "measures" && Array.isArray(v)) out[k] = v.map((x: Measure) => [x.fn, x.fn === "count" ? null : x.column ?? null]);
    else if (k === "filters") out[k] = Object.fromEntries(Object.entries(v as object).sort(([a], [b]) => a.localeCompare(b)));
    else out[k] = v;
  }
  if (!out.group_by) delete out.measures;
  return out;
}

function firstGroupable(m: DatasetMeta) {
  if (m.has_period) return "period:month";
  return m.columns.find((c) => c.groupable)?.key ?? "";
}

function Step({ n, icon: Icon, title, children }: { n: number; icon: React.ElementType; title: string; children: React.ReactNode }) {
  return (
    <section className="cc-card p-4 shadow-sm">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-cc-ink-900">
        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-cc-green-500 text-[11px] font-bold text-white">{n}</span>
        <Icon className="h-4 w-4 text-cc-mist-400" />
        {title}
      </h2>
      {children}
    </section>
  );
}

function Placeholder({ text }: { text: string }) {
  return (
    <div className="flex min-h-[16rem] flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-cc-mist-300 bg-white text-sm text-cc-mist-400">
      <Layers className="h-8 w-8 text-cc-mist-200" />
      {text}
    </div>
  );
}

function ColumnPicker({ meta, value, onChange }: { meta: DatasetMeta; value: string[]; onChange: (v: string[]) => void }) {
  const { L, pick } = useControl();
  const [q, setQ] = useState("");
  const chosen = value.length ? value : meta.columns.filter((c) => c.default).map((c) => c.key);
  const set = (v: string[]) => onChange(v);
  const move = (i: number, d: number) => {
    const next = [...chosen];
    const j = i + d;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    set(next);
  };
  const col = (k: string) => meta.columns.find((c) => c.key === k);
  const list = meta.columns.filter((c) => !q || pick(c).toLowerCase().includes(q.toLowerCase()));
  return (
    <div>
      <div className="mb-2 flex flex-wrap gap-1">
        {chosen.map((k, i) => (
          <span key={k} className="inline-flex items-center gap-0.5 rounded-md border border-cc-green-500/50 bg-cc-green-50 py-0.5 pe-1 ps-1.5 text-[11px] text-cc-ink-900">
            <button className="text-cc-mist-400 hover:text-cc-mist-700 disabled:opacity-30" disabled={i === 0} onClick={() => move(i, -1)} title={L("Move earlier", "تقديم")}>
              <ChevronLeft className="h-3 w-3 rtl:rotate-180" />
            </button>
            {col(k) ? pick(col(k)!) : k}
            <button className="text-cc-mist-400 hover:text-cc-mist-700 disabled:opacity-30" disabled={i === chosen.length - 1} onClick={() => move(i, 1)} title={L("Move later", "تأخير")}>
              <ChevronRight className="h-3 w-3 rtl:rotate-180" />
            </button>
            <button className="text-cc-mist-400 hover:text-cc-red-600 disabled:opacity-30" disabled={chosen.length <= 1} onClick={() => set(chosen.filter((x) => x !== k))} title={L("Remove", "إزالة")}>
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
      </div>
      <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Find a column…", "ابحث عن عمود…")} className="mb-1.5 h-8 text-xs" />
      <div className="max-h-56 space-y-0.5 overflow-y-auto rounded-lg border border-cc-mist-100 p-1">
        {list.map((c) => {
          const on = chosen.includes(c.key);
          return (
            <label key={c.key} className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-xs hover:bg-cc-mist-50" title={pick({ en: c.description_en, ar: c.description_ar }) || undefined}>
              <Checkbox checked={on} disabled={on && chosen.length <= 1} onCheckedChange={(v) => set(v ? [...chosen, c.key] : chosen.filter((x) => x !== c.key))} />
              <span className="flex-1">{pick(c)}</span>
              {c.masked && <span className="text-[10px] text-cc-mist-400">•••</span>}
            </label>
          );
        })}
      </div>
    </div>
  );
}

function GroupByRow({ meta, value, onChange, onRemove }: { meta: DatasetMeta; value: string; onChange: (v: string) => void; onRemove: () => void }) {
  const { L, pick, lang } = useControl();
  const isPeriod = value.startsWith("period:");
  const [unit, on] = isPeriod ? value.slice(7).split("@") : ["month", ""];
  const dateCols = meta.columns.filter((c) => DATE.includes(c.type) && c.sortable);
  const groupable = meta.columns.filter((c) => c.groupable);
  const canPeriod = meta.has_period || dateCols.length > 0;
  return (
    <div className="rounded-lg border border-cc-mist-200 p-2">
      <div className="flex gap-1">
        <Select value={isPeriod ? "__period" : value || undefined} onValueChange={(v) => onChange(v === "__period" ? `period:month${meta.has_period ? "" : `@${dateCols[0]?.key}`}` : v)}>
          <SelectTrigger className="h-8 flex-1 text-xs">
            <SelectValue placeholder={L("Choose…", "اختر…")} />
          </SelectTrigger>
          <SelectContent className="max-h-80">
            {canPeriod && <SelectItem value="__period">{L("Time (day, month, quarter…)", "الزمن (يوم، شهر، ربع…)")}</SelectItem>}
            {groupable.map((c) => (
              <SelectItem key={c.key} value={c.key}>
                {pick(c)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onRemove} title={L("Remove", "إزالة")}>
          <Trash2 className="h-3.5 w-3.5 text-cc-mist-400" />
        </Button>
      </div>
      {isPeriod && (
        <div className="mt-1.5 flex gap-1">
          <Select value={unit} onValueChange={(u) => onChange(`period:${u}${on ? `@${on}` : ""}`)}>
            <SelectTrigger className="h-8 w-28 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {UNITS.map(([k, en, ar]) => (
                <SelectItem key={k} value={k}>
                  {lang === "ar" ? ar : en}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={on || "__default"} onValueChange={(c) => onChange(`period:${unit}${c === "__default" ? "" : `@${c}`}`)}>
            <SelectTrigger className="h-8 flex-1 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {meta.has_period && <SelectItem value="__default">{L("Record date", "تاريخ السجل")}</SelectItem>}
              {dateCols.map((c) => (
                <SelectItem key={c.key} value={c.key}>
                  {pick(c)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}
    </div>
  );
}

function MeasureRow({ meta, value, onChange, onRemove }: { meta: DatasetMeta; value: Measure; onChange: (v: Measure) => void; onRemove?: () => void }) {
  const { L, pick } = useControl();
  const fn = FNS.find((f) => f.key === value.fn) ?? FNS[0];
  const cols = meta.columns.filter((c) => c.sortable && (!fn.numeric || NUMERIC.includes(c.type)));
  return (
    <div className="flex gap-1">
      <Select
        value={value.fn}
        onValueChange={(f) => {
          const def = FNS.find((x) => x.key === f)!;
          const keep = value.column && cols.some((c) => c.key === value.column) && (!def.numeric || NUMERIC.includes(meta.columns.find((c) => c.key === value.column)?.type ?? ""));
          const first = meta.columns.find((c) => c.sortable && (!def.numeric || NUMERIC.includes(c.type)));
          onChange({ fn: f, column: f === "count" ? null : keep ? value.column : first?.key ?? null });
        }}
      >
        <SelectTrigger className="h-8 w-36 text-xs">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {FNS.map((f) => (
            <SelectItem key={f.key} value={f.key}>
              {L(f.en, f.ar)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {value.fn !== "count" && (
        <Select value={value.column ?? undefined} onValueChange={(c) => onChange({ ...value, column: c })}>
          <SelectTrigger className="h-8 min-w-0 flex-1 text-xs">
            <SelectValue placeholder={L("Column…", "العمود…")} />
          </SelectTrigger>
          <SelectContent className="max-h-80">
            {cols.map((c: ColumnMeta) => (
              <SelectItem key={c.key} value={c.key}>
                {pick(c)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
      {value.fn === "count" && <div className="flex-1" />}
      {onRemove && (
        <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onRemove} title={L("Remove", "إزالة")}>
          <Trash2 className="h-3.5 w-3.5 text-cc-mist-400" />
        </Button>
      )}
    </div>
  );
}

function FilterInput({ f, value, onChange }: { f: FilterMeta; value: unknown; onChange: (v: unknown) => void }) {
  const { L, lang, pick } = useControl();
  const choices = Object.entries(f.choices ?? {});
  const lab = (c: [string, string]) => (lang === "ar" ? c[1] : c[0]);
  const obj = (value ?? {}) as Record<string, string | undefined>;
  return (
    <div>
      <div className="mb-1 text-[11px] font-medium text-cc-mist-600">{pick(f)}</div>
      {f.type === "multi" && choices.length > 0 ? (
        <div className="flex flex-wrap gap-1">
          {choices.map(([k, c]) => {
            const arr = Array.isArray(value) ? (value as string[]) : [];
            const on = arr.includes(k);
            return (
              <button
                key={k}
                type="button"
                onClick={() => onChange(on ? arr.filter((x) => x !== k) : [...arr, k])}
                className={cn("rounded-full border px-2 py-0.5 text-[11px]", on ? "border-cc-green-500 bg-cc-green-500 text-cc-ink-900" : "border-cc-mist-200 bg-white text-cc-mist-600 hover:border-cc-mist-400")}
              >
                {lab(c)}
              </button>
            );
          })}
        </div>
      ) : f.type === "bool" ? (
        <div className="flex gap-1">
          {([
            [undefined, L("Any", "الكل")],
            [true, L("Yes", "نعم")],
            [false, L("No", "لا")],
          ] as [boolean | undefined, string][]).map(([v, t]) => (
            <button
              key={String(v)}
              type="button"
              onClick={() => onChange(v)}
              className={cn("rounded-md border px-2.5 py-1 text-xs", value === v ? "border-cc-ink-900 bg-cc-ink-900 text-white" : "border-cc-mist-200 text-cc-mist-600")}
            >
              {t}
            </button>
          ))}
        </div>
      ) : f.type === "daterange" ? (
        <div className="flex items-center gap-1">
          <Input type="date" className="h-8 text-xs" value={obj.from ?? ""} onChange={(e) => onChange(clean({ ...obj, from: e.target.value || undefined }))} />
          <span className="text-xs">{rangeArrow()}</span>
          <Input type="date" className="h-8 text-xs" value={obj.to ?? ""} onChange={(e) => onChange(clean({ ...obj, to: e.target.value || undefined }))} />
        </div>
      ) : f.type === "number_range" ? (
        <div className="flex items-center gap-1">
          <Input type="number" className="h-8 text-xs" placeholder={L("min", "من")} value={obj.min ?? ""} onChange={(e) => onChange(clean({ ...obj, min: e.target.value || undefined }))} />
          <Input type="number" className="h-8 text-xs" placeholder={L("max", "إلى")} value={obj.max ?? ""} onChange={(e) => onChange(clean({ ...obj, max: e.target.value || undefined }))} />
        </div>
      ) : choices.length > 0 ? (
        <Select value={value === undefined ? "__any" : String(value)} onValueChange={(v) => onChange(v === "__any" ? undefined : v)}>
          <SelectTrigger className="h-8 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__any">{L("Any", "الكل")}</SelectItem>
            {choices.map(([k, c]) => (
              <SelectItem key={k} value={k}>
                {lab(c)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        <Input className="h-8 text-xs" value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value || undefined)} />
      )}
    </div>
  );
}

function clean(o: Record<string, string | undefined>) {
  const out = Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== ""));
  return Object.keys(out).length ? out : undefined;
}
