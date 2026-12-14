import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BarChart3,
  ChevronLeft,
  ChevronRight,
  Columns3,
  Download,
  Filter,
  Info,
  Loader2,
  Search,
  SearchX,
  X,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Switch } from "@/components/ui/switch";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { recordPath } from "../drill";
import { AR_RECORDS, chartText, countLabel, fmtBucket, humanize, fmtCountry, fmtMoneyIn, fmtNumber, fmtUnit, rangeArrow } from "../format";
import type { ColumnMeta, DatasetMeta, FilterMeta, GroupResult, QueryParams, QueryResult, Row } from "../types";
import { CellValue, isNumericType } from "./Cell";
import { ExportDialog } from "./ExportDialog";
import { Btn } from "./Page";

/** A refusal (a list that does not exist, or that the role cannot open) is final: asking again only showed
 * "0 records" for several seconds first. A server or network error is still retried (an update, a blip). */
export function retryUnlessRefused(failures: number, e: unknown) {
  const status = (e as { status?: number } | null)?.status;
  return !(status && status >= 400 && status < 500) && failures < 3;
}

export function useDatasetMeta(key: string) {
  return useQuery({
    queryKey: ["control", "meta", key],
    queryFn: () => capi<DatasetMeta>(`/datasets/${key}/`),
    staleTime: 5 * 60_000,
    retry: retryUnlessRefused,
  });
}

interface Props {
  dataset: string;
  /** Starting query (from a drill-down, a module screen or a profile section). */
  initial?: QueryParams;
  /** Fixed scope that the user cannot remove (e.g. the profile's own records). */
  locked?: QueryParams;
  title?: string;
  compact?: boolean;
  /** Extra per-row actions (preview a document, work an exception, match a bank line…). */
  rowActions?: (row: Row, refresh: () => void) => React.ReactNode;
  /** Open the record when a row is clicked (default: the dataset's entity profile). */
  onRowClick?: (row: Row) => void;
  hideExport?: boolean;
  pageSize?: number;
  /** Page-specific actions on the list as filtered on screen, or on the rows picked
   *  (e.g. approve every dictionary entry shown). */
  bulkActions?: (ctx: { params: QueryParams; total: number; selected: string[]; refresh: () => void; clear: () => void }) => React.ReactNode;
}

const DRILL_KEYS = ["pin", "ids", "where", "dq"] as const;

export function DataTable({ dataset, initial, locked, title, compact, rowActions, onRowClick, hideExport, pageSize, bulkActions }: Props) {
  const { L, lang, pick, can, valueLabel } = useControl();
  const navigate = useNavigate();
  const metaQ = useDatasetMeta(dataset);
  const meta = metaQ.data;

  const [q, setQ] = useState(initial?.q ?? "");
  const [qLive, setQLive] = useState(initial?.q ?? "");
  const [filters, setFilters] = useState<Record<string, unknown>>(initial?.filters ?? {});
  const [period, setPeriod] = useState(initial?.period ?? {});
  const [sort, setSort] = useState<string | undefined>(initial?.sort);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(pageSize ?? (compact ? 10 : 25));
  const [columns, setColumns] = useState<string[] | undefined>(initial?.columns);
  const [includeTest, setIncludeTest] = useState(!!initial?.include_test);
  const [drill, setDrill] = useState<QueryParams>(() => {
    const d: QueryParams = {};
    DRILL_KEYS.forEach((k) => {
      if (initial?.[k]) (d as Record<string, unknown>)[k] = initial[k];
    });
    return d;
  });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [view, setView] = useState<"list" | "group">("list");
  const [exportOpen, setExportOpen] = useState(false);

  // A new drill-down (same screen, new params) resets the table.
  const initialKey = JSON.stringify(initial ?? {});
  useEffect(() => {
    setQ(initial?.q ?? "");
    setQLive(initial?.q ?? "");
    setFilters(initial?.filters ?? {});
    setPeriod(initial?.period ?? {});
    setSort(initial?.sort);
    setColumns(initial?.columns);
    setIncludeTest(!!initial?.include_test);
    const d: QueryParams = {};
    DRILL_KEYS.forEach((k) => {
      if (initial?.[k]) (d as Record<string, unknown>)[k] = initial[k];
    });
    setDrill(d);
    setPage(1);
    setSelected(new Set());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialKey, dataset]);

  useEffect(() => {
    const t = setTimeout(() => {
      setQ(qLive);
      setPage(1);
    }, 350);
    return () => clearTimeout(t);
  }, [qLive]);

  const visibleCols: ColumnMeta[] = useMemo(() => {
    if (!meta) return [];
    if (columns?.length) return columns.map((k) => meta.columns.find((c) => c.key === k)).filter(Boolean) as ColumnMeta[];
    return meta.columns.filter((c) => c.default);
  }, [meta, columns]);

  const params: QueryParams = useMemo(() => {
    const p: QueryParams = {
      ...drill,
      ...(locked ?? {}),
      columns: visibleCols.map((c) => c.key),
      page,
      page_size: size,
    };
    const f = { ...filters, ...(locked?.filters ?? {}) };
    if (Object.keys(f).length) p.filters = f;
    if (period.from || period.to) p.period = period;
    if (q) p.q = q;
    if (sort) p.sort = sort;
    if (includeTest) p.include_test = true;
    if (locked?.pin || drill.pin) p.pin = { ...(drill.pin ?? {}), ...(locked?.pin ?? {}) };
    return p;
  }, [drill, locked, visibleCols, page, size, filters, period, q, sort, includeTest]);

  const dataQ = useQuery({
    queryKey: ["control", "query", dataset, params],
    queryFn: () => capi<QueryResult>(`/datasets/${dataset}/query/`, { body: params }),
    enabled: !!meta,
    placeholderData: keepPreviousData,
  });

  const res = dataQ.data;
  const rows = res?.rows ?? [];
  const total = res?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / size));
  const refresh = () => dataQ.refetch();

  const activeFilterCount = Object.values(filters).filter((v) => !(v === undefined || v === "" || (Array.isArray(v) && !v.length))).length;

  const openRow = (row: Row) => {
    if (onRowClick) return onRowClick(row);
    const link = row._links?.ref ?? Object.values(row._links ?? {})[0];
    if (link && meta && link.entity === meta.entity) navigate(recordPath(link.entity, link.id));
    else if (meta?.entity) {
      const id = row._open === undefined ? row._id : row._open;
      if (id) navigate(recordPath(meta.entity, id));
    }
  };

  const toggleSort = (c: ColumnMeta) => {
    if (!c.sortable || c.masked) return;
    setPage(1);
    if (sort === c.key) setSort(`-${c.key}`);
    else if (sort === `-${c.key}`) setSort(undefined);
    else setSort(c.key);
  };

  const allOnPage = rows.length > 0 && rows.every((r) => selected.has(r._id));

  if (metaQ.isError) {
    const status = (metaQ.error as { status?: number } | null)?.status;
    const refused = !!status && status >= 400 && status < 500;
    return (
      <div className="rounded-2xl border border-cc-red-600/20 bg-cc-red-100/60 p-4 text-sm text-cc-red-600">
        {refused
          ? L("This list is not available for your role.", "هذه القائمة غير متاحة لصلاحيتك.")
          : L("This list could not be loaded. Please try again in a moment.", "تعذّر تحميل هذه القائمة. حاول مرة أخرى بعد قليل.")}
      </div>
    );
  }

  return (
    <div className={cn("cc-card overflow-hidden", compact && "shadow-none")}>
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-cc-mist-200/70 px-4 py-3">
        {title !== undefined && (
          <div className="me-2 min-w-0">
            <div className="truncate text-[14px] font-bold text-cc-ink-900">{title || (meta ? pick(meta) : "")}</div>
            <div className="text-[11.5px] font-medium text-cc-mist-500">
              {dataQ.isFetching && !res ? "…" : countLabel(total, ["record", "records"], AR_RECORDS)}
            </div>
          </div>
        )}
        {meta?.searchable && (
          <div className="relative w-full sm:w-64">
            <Search className="pointer-events-none absolute start-3 top-2.5 h-4 w-4 text-cc-mist-400" />
            <Input
              value={qLive}
              onChange={(e) => setQLive(e.target.value)}
              placeholder={L("Search this list…", "ابحث في القائمة…")}
              className="h-9 rounded-xl border-cc-mist-200 bg-cc-mist-50 ps-9 text-[13px] focus-visible:bg-white focus-visible:ring-cc-green-500/40"
            />
          </div>
        )}
        {meta?.has_period && (
          <div className="flex h-9 items-center gap-1 rounded-xl border border-cc-mist-200 bg-cc-mist-50 px-1 text-xs text-cc-mist-400">
            <Input
              type="date"
              value={period.from ?? ""}
              onChange={(e) => {
                setPeriod((p) => ({ ...p, from: e.target.value || undefined }));
                setPage(1);
              }}
              className="h-7 w-[8.25rem] border-0 bg-transparent px-1.5 text-xs text-cc-ink-900 shadow-none focus-visible:ring-0"
              aria-label={L("From", "من")}
            />
            <span>{rangeArrow()}</span>
            <Input
              type="date"
              value={period.to ?? ""}
              onChange={(e) => {
                setPeriod((p) => ({ ...p, to: e.target.value || undefined }));
                setPage(1);
              }}
              className="h-7 w-[8.25rem] border-0 bg-transparent px-1.5 text-xs text-cc-ink-900 shadow-none focus-visible:ring-0"
              aria-label={L("To", "إلى")}
            />
          </div>
        )}
        {meta && meta.filters.length > 0 && (
          <FiltersPopover
            meta={meta}
            values={filters}
            locked={locked?.filters}
            onChange={(v) => {
              setFilters(v);
              setPage(1);
            }}
            count={activeFilterCount}
          />
        )}
        <div className="ms-auto flex items-center gap-1.5">
          {!compact && meta?.has_test !== false && (
            <label className="flex cursor-pointer items-center gap-1.5 rounded-lg px-2 text-[11.5px] font-medium text-cc-mist-500" title={L("Test records are excluded from live reports unless you include them.", "سجلات الاختبار مستبعدة من التقارير الحية ما لم تضمّنها.")}>
              <Switch
                checked={includeTest || !!locked?.include_test}
                disabled={!!locked?.include_test}
                onCheckedChange={(v) => { setIncludeTest(v); setPage(1); }}
                className="scale-75"
              />
              {L("Test data", "بيانات الاختبار")}
            </label>
          )}
          {meta && (
            <Btn
              variant={view === "group" ? "primary" : "secondary"}
              size="sm"
              className="h-9"
              onClick={() => setView(view === "group" ? "list" : "group")}
              title={L("Count and add up by any column", "العدّ والجمع حسب أي عمود")}
            >
              <BarChart3 className="h-4 w-4" />
              <span className="hidden md:inline">{L("Analyse", "تحليل")}</span>
            </Btn>
          )}
          {meta && <ColumnsPopover meta={meta} visible={visibleCols.map((c) => c.key)} onChange={setColumns} />}
          {bulkActions && meta && bulkActions({ params, total, selected: [...selected], refresh, clear: () => setSelected(new Set()) })}
          {!hideExport && can("export", "masked") && meta && (
            <Btn variant="primary" size="sm" className="h-9" onClick={() => setExportOpen(true)}>
              <Download className="h-4 w-4" />
              <span className="hidden md:inline">{L("Export", "تصدير")}</span>
            </Btn>
          )}
        </div>
      </div>

      {/* Drill-down scope chips */}
      {Object.keys(drill).length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-b border-cc-green-200/60 bg-cc-green-50 px-4 py-2.5 text-xs">
          <span className="font-semibold text-cc-green-700">{L("Showing the records behind:", "عرض السجلات المكوّنة لـ:")}</span>
          {DRILL_KEYS.filter((k) => drill[k]).map((k) => (
            <span key={k} className="inline-flex items-center gap-1.5 rounded-lg border border-cc-green-200 bg-white px-2 py-1 font-medium text-cc-ink-800">
              {k === "ids"
                ? countLabel((drill.ids ?? []).length, ["selected record", "selected records"], ["سجل واحد محدد", "سجلان محددان", "سجلات محددة", "سجلاً محدداً", "سجل محدد"])
                : k === "dq"
                  ? L("data-quality check", "فحص جودة البيانات") + `: ${drill.dq}`
                  : k === "where"
                    ? Object.entries(drill.where ?? {}).map(([a, b]) => `${colLabel(meta, a, lang)}: ${whereValue(meta, a, b, lang, valueLabel)}`).join(" · ")
                    : Object.entries(drill.pin ?? {})
                        .map(([a, b]) => {
                          const p = res?.pins?.find((x) => x.key === a);
                          return p ? `${L(p.en, p.ar)} ${L(p.value_en, p.value_ar)}`.trim() : `${a} = ${String(b).slice(0, 12)}`;
                        })
                        .join(" · ")}
              <button
                className="rounded text-cc-mist-400 transition hover:text-cc-red-600"
                onClick={() => {
                  setDrill((d) => {
                    const n = { ...d };
                    delete (n as Record<string, unknown>)[k];
                    return n;
                  });
                  setPage(1);
                }}
                title={L("Remove", "إزالة")}
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
      )}

      {view === "group" && meta ? (
        <GroupView
          meta={meta}
          params={params}
          onPick={(col, val) => {
            setDrill((d) => ({ ...d, where: { ...(d.where ?? {}), [col]: val } }));
            setView("list");
            setPage(1);
          }}
        />
      ) : (
        <>
          <div className="relative overflow-x-auto">
            {dataQ.isFetching && (
              <div className="absolute inset-x-0 top-0 z-10 h-0.5 animate-pulse bg-gradient-to-r from-transparent via-cc-green-500 to-transparent" />
            )}
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-cc-mist-200/70 bg-cc-mist-50 text-[11px] font-semibold uppercase tracking-[0.06em] text-cc-mist-500 rtl:tracking-normal">
                  {!compact && (
                    <th className="w-10 px-4 py-3">
                      <Checkbox
                        checked={allOnPage}
                        onCheckedChange={(v) => {
                          const s = new Set(selected);
                          rows.forEach((r) => (v ? s.add(r._id) : s.delete(r._id)));
                          setSelected(s);
                        }}
                        aria-label={L("Select page", "تحديد الصفحة")}
                      />
                    </th>
                  )}
                  {visibleCols.map((c) => (
                    <th
                      key={c.key}
                      className={cn(
                        "whitespace-nowrap px-4 py-3 text-start font-semibold",
                        isNumericType(c.type) && "text-end",
                        c.sortable && !c.masked && "cursor-pointer select-none transition hover:text-cc-ink-900",
                        sort?.replace(/^-/, "") === c.key && "text-cc-ink-900",
                      )}
                      onClick={() => toggleSort(c)}
                      title={pick({ en: c.description_en, ar: c.description_ar }) || undefined}
                    >
                      <span className="inline-flex items-center gap-1">
                        {pick(c)}
                        {c.masked && <span className="text-cc-mist-400">•</span>}
                        {c.sortable && !c.masked && (sort === c.key ? <ArrowUp className="h-3 w-3 text-cc-green-600" /> : sort === `-${c.key}` ? <ArrowDown className="h-3 w-3 text-cc-green-600" /> : <ArrowUpDown className="h-3 w-3 opacity-30" />)}
                      </span>
                    </th>
                  ))}
                  {rowActions && <th className="px-4 py-3" />}
                </tr>
              </thead>
              <tbody>
                {!res && dataQ.isLoading &&
                  Array.from({ length: compact ? 3 : 6 }).map((_, i) => (
                    <tr key={i} className="border-b border-cc-mist-100">
                      <td colSpan={visibleCols.length + 2} className="px-4 py-3.5">
                        <div className="h-4 animate-pulse rounded-md bg-gradient-to-r from-cc-mist-100 via-cc-mist-50 to-cc-mist-100" style={{ width: `${90 - i * 8}%` }} />
                      </td>
                    </tr>
                  ))}
                {res && rows.length === 0 && (
                  <tr>
                    <td colSpan={visibleCols.length + 2} className="px-4 py-14 text-center">
                      <div className="flex flex-col items-center gap-2.5 text-cc-mist-500">
                        <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-cc-mist-100 text-cc-mist-400">
                          <SearchX className="h-5 w-5" />
                        </span>
                        <span className="text-[13px] font-semibold text-cc-ink-800">{L("No records match.", "لا توجد سجلات مطابقة.")}</span>
                        {(activeFilterCount > 0 || q || Object.keys(drill).length > 0) && (
                          <span className="text-[12px]">{L("Try clearing a filter or the search.", "جرّب إزالة فلتر أو مسح البحث.")}</span>
                        )}
                      </div>
                    </td>
                  </tr>
                )}
                {rows.map((r) => (
                  <tr
                    key={r._id}
                    className={cn("group cursor-pointer border-b border-cc-mist-100 transition-colors last:border-b-0 hover:bg-cc-green-50/70", selected.has(r._id) && "bg-cc-green-50")}
                    onClick={() => openRow(r)}
                  >
                    {!compact && (
                      <td className="px-4 py-2.5" onClick={(e) => e.stopPropagation()}>
                        <Checkbox
                          checked={selected.has(r._id)}
                          onCheckedChange={(v) => {
                            const s = new Set(selected);
                            if (v) s.add(r._id);
                            else s.delete(r._id);
                            setSelected(s);
                          }}
                        />
                      </td>
                    )}
                    {visibleCols.map((c) => (
                      <td
                        key={c.key}
                        className={cn(
                          "px-4 py-2.5 align-middle text-cc-mist-700",
                          isNumericType(c.type) && "text-end",
                          // Free text keeps a readable width instead of wrapping word by word;
                          // long values wrap at ~22rem.
                          c.type === "text" && "min-w-[9rem] max-w-[22rem]",
                          ["email", "country", "status"].includes(c.type) && "whitespace-nowrap",
                        )}
                      >
                        <CellValue col={c} value={r[c.key]} row={r} />
                      </td>
                    ))}
                    {rowActions && (
                      <td className="px-4 py-2.5 text-end" onClick={(e) => e.stopPropagation()}>
                        {rowActions(r, refresh)}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
              {res && Object.keys(res.totals ?? {}).length > 0 && rows.length > 0 && (
                <tfoot>
                  <tr className="border-t border-cc-mist-200 bg-cc-mist-50 text-[12px] font-bold text-cc-ink-900">
                    {!compact && <td />}
                    {visibleCols.map((c, i) => (
                      <td key={c.key} className={cn("px-4 py-3", isNumericType(c.type) && "text-end")}>
                        {c.key in res.totals ? (
                          <span dir="ltr" className="cc-num">
                            {c.type === "money"
                              ? fmtMoneyIn(res.totals[c.key], (res.totals._ccy as unknown as Record<string, string> | undefined)?.[c.key])
                              : fmtNumber(res.totals[c.key])}
                          </span>
                        ) : i === 0 ? (
                          <span title={L("Totals cover every matching record, not only this page.", "الإجماليات تشمل كل السجلات المطابقة وليس هذه الصفحة فقط.")}>
                            {L("Total (all matching)", "الإجمالي (كل المطابق)")}
                          </span>
                        ) : null}
                      </td>
                    ))}
                    {rowActions && <td />}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>

          {/* Footer / pagination */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-cc-mist-200/70 px-4 py-2.5 text-[12px] font-medium text-cc-mist-500">
            <div className="flex items-center gap-2">
              {selected.size > 0 && (
                <span className="inline-flex items-center rounded-lg bg-cc-ink-900 px-2.5 py-1 text-[11.5px] font-semibold text-white">
                  {selected.size} {L("selected", "محدد")}
                  <button className="ms-1.5 opacity-70 hover:opacity-100" onClick={() => setSelected(new Set())}>
                    ×
                  </button>
                </span>
              )}
              <span>
                {total > 0
                  ? `${fmtNumber((page - 1) * size + 1)}–${fmtNumber(Math.min(page * size, total))} ${L("of", "من")} ${fmtNumber(total)}`
                  : ""}
              </span>
            </div>
            <div className="flex items-center gap-1">
              <Select value={String(size)} onValueChange={(v) => { setSize(Number(v)); setPage(1); }}>
                <SelectTrigger className="h-8 w-[4.75rem] rounded-lg border-cc-mist-200 text-xs" aria-label={L("Rows per page", "عدد الصفوف في الصفحة")}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[10, 25, 50, 100, 250].map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Btn variant="secondary" size="sm" className="h-8 w-8 px-0" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label={L("Previous page", "الصفحة السابقة")}>
                <ChevronLeft className="h-4 w-4 rtl:rotate-180" />
              </Btn>
              <span className="cc-num min-w-[3.5rem] text-center text-cc-ink-900">
                {page} / {pages}
              </span>
              <Btn variant="secondary" size="sm" className="h-8 w-8 px-0" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label={L("Next page", "الصفحة التالية")}>
                <ChevronRight className="h-4 w-4 rtl:rotate-180" />
              </Btn>
            </div>
          </div>
        </>
      )}

      {meta && (
        <ExportDialog
          open={exportOpen}
          onOpenChange={setExportOpen}
          meta={meta}
          params={params}
          total={total}
          selected={[...selected]}
          pageIds={rows.map((r) => r._id)}
          title={title || pick(meta)}
        />
      )}
    </div>
  );
}

const PERIOD_UNIT: Record<string, [string, string]> = {
  day: ["Day", "اليوم"], week: ["Week", "الأسبوع"], month: ["Month", "الشهر"], quarter: ["Quarter", "الربع"], year: ["Year", "السنة"],
};

/** A drill-down value as words: "June 2026", "Liquidity market fee", a country name — never raw. */
function whereValue(meta: DatasetMeta | undefined, key: string, v: unknown, lang: string, valueLabel: (s: string) => string | undefined) {
  if (v === null || v === undefined || v === "") return lang === "ar" ? "(غير محدد)" : "(none)";
  if (key.startsWith("period:")) return fmtBucket(key, v);
  const c = meta?.columns.find((x) => x.key === key);
  const ch = c?.choices?.[String(v)];
  if (ch) return lang === "ar" ? ch[1] : ch[0];
  if (c?.type === "country") return fmtCountry(v);
  if (typeof v === "boolean") return v ? (lang === "ar" ? "نعم" : "Yes") : lang === "ar" ? "لا" : "No";
  return valueLabel(String(v)) ?? String(v);
}

function colLabel(meta: DatasetMeta | undefined, key: string, lang: string) {
  if (key.startsWith("period:")) {
    const u = PERIOD_UNIT[key.slice(7).split("@")[0]];
    return u ? (lang === "ar" ? u[1] : u[0]) : lang === "ar" ? "الفترة" : "Period";
  }
  const c = meta?.columns.find((x) => x.key === key);
  return c ? (lang === "ar" ? c.ar : c.en) : key;
}

// --------------------------------------------------------------------------- //
// Filters
// --------------------------------------------------------------------------- //
export function FiltersPopover({
  meta,
  values,
  locked,
  onChange,
  count,
}: {
  meta: DatasetMeta;
  values: Record<string, unknown>;
  locked?: Record<string, unknown>;
  onChange: (v: Record<string, unknown>) => void;
  count: number;
}) {
  const { L, pick } = useControl();
  const set = (k: string, v: unknown) => {
    const n = { ...values };
    if (v === undefined || v === "" || (Array.isArray(v) && !v.length)) delete n[k];
    else n[k] = v;
    onChange(n);
  };
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Btn variant="secondary" size="sm" className={cn("h-9", count > 0 && "border-cc-green-400 bg-cc-green-50")}>
          <Filter className="h-4 w-4" />
          {L("Filters", "الفلاتر")}
          {count > 0 && <span className="cc-num flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-cc-green-500 px-1 text-[10px] font-bold text-cc-ink-900">{count}</span>}
        </Btn>
      </PopoverTrigger>
      <PopoverContent className="max-h-[70vh] w-80 overflow-y-auto rounded-2xl border-cc-mist-200 p-0 shadow-xl" align="start">
        <div className="flex items-center justify-between border-b border-cc-mist-200/70 px-4 py-3">
          <span className="text-[13px] font-bold text-cc-ink-900">{L("Filters", "الفلاتر")}</span>
          {count > 0 && (
            <button className="text-xs font-semibold text-cc-red-600 hover:underline" onClick={() => onChange({})}>
              {L("Clear all", "مسح الكل")}
            </button>
          )}
        </div>
        <div className="space-y-4 p-4">
          {meta.filters
            .filter((f) => !(locked && f.key in locked))
            .map((f) => (
              <FilterField key={f.key} f={f} value={values[f.key]} onChange={(v) => set(f.key, v)} label={pick(f)} />
            ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}

function FilterField({ f, value, onChange, label }: { f: FilterMeta; value: unknown; onChange: (v: unknown) => void; label: string }) {
  const { L, lang } = useControl();
  const choices = Object.entries(f.choices ?? {});
  const lab = (c: [string, string]) => (lang === "ar" ? c[1] : c[0]);
  return (
    <div>
      <div className="mb-1.5 text-[12px] font-semibold text-cc-mist-600">{label}</div>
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
                className={cn(
                  "rounded-lg border px-2.5 py-1 text-[11.5px] font-medium transition",
                  on ? "border-cc-green-500 bg-cc-green-500 text-cc-ink-900" : "border-cc-mist-200 bg-white text-cc-mist-600 hover:border-cc-green-300",
                )}
              >
                {lab(c)}
              </button>
            );
          })}
        </div>
      ) : f.type === "bool" ? (
        <div className="flex gap-1">
          {[
            [undefined, L("Any", "الكل")],
            [true, L("Yes", "نعم")],
            [false, L("No", "لا")],
          ].map(([v, t]) => (
            <button
              key={String(v)}
              type="button"
              onClick={() => onChange(v)}
              className={cn(
                "rounded-lg border px-3 py-1 text-xs font-medium transition",
                value === v ? "border-cc-ink-900 bg-cc-ink-900 text-white" : "border-cc-mist-200 text-cc-mist-600 hover:border-cc-green-300",
              )}
            >
              {t as string}
            </button>
          ))}
        </div>
      ) : f.type === "daterange" ? (
        <div className="flex items-center gap-1">
          <Input
            type="date"
            className="h-8 text-xs"
            value={((value as { from?: string })?.from as string) ?? ""}
            onChange={(e) => onChange({ ...((value as object) ?? {}), from: e.target.value || undefined })}
          />
          <span className="text-xs">{rangeArrow()}</span>
          <Input
            type="date"
            className="h-8 text-xs"
            value={((value as { to?: string })?.to as string) ?? ""}
            onChange={(e) => onChange({ ...((value as object) ?? {}), to: e.target.value || undefined })}
          />
        </div>
      ) : f.type === "number_range" ? (
        <div className="flex items-center gap-1">
          <Input type="number" className="h-8 text-xs" placeholder={L("min", "من")} value={(value as { min?: string })?.min ?? ""} onChange={(e) => onChange({ ...((value as object) ?? {}), min: e.target.value })} />
          <Input type="number" className="h-8 text-xs" placeholder={L("max", "إلى")} value={(value as { max?: string })?.max ?? ""} onChange={(e) => onChange({ ...((value as object) ?? {}), max: e.target.value })} />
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

// --------------------------------------------------------------------------- //
// Columns
// --------------------------------------------------------------------------- //
function ColumnsPopover({ meta, visible, onChange }: { meta: DatasetMeta; visible: string[]; onChange: (v: string[] | undefined) => void }) {
  const { L, pick } = useControl();
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Btn variant="secondary" size="sm" className="h-9" title={L("Columns", "الأعمدة")}>
          <Columns3 className="h-4 w-4" />
          <span className="hidden md:inline">{L("Columns", "الأعمدة")}</span>
        </Btn>
      </PopoverTrigger>
      <PopoverContent className="max-h-[70vh] w-72 overflow-y-auto rounded-2xl border-cc-mist-200 p-0 shadow-xl" align="end">
        <div className="flex items-center justify-between border-b border-cc-mist-200/70 px-4 py-3 text-[13px] font-bold text-cc-ink-900">
          {L("Columns", "الأعمدة")} <span className="cc-num text-xs font-medium text-cc-mist-400">{visible.length}/{meta.columns.length}</span>
        </div>
        <div className="space-y-0.5 p-2">
          {meta.columns.map((c) => {
            const on = visible.includes(c.key);
            return (
              <label key={c.key} className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2 py-1.5 text-[13px] text-cc-ink-800 hover:bg-cc-mist-50">
                <Checkbox
                  checked={on}
                  onCheckedChange={(v) => {
                    const next = v ? meta.columns.filter((x) => visible.includes(x.key) || x.key === c.key).map((x) => x.key) : visible.filter((k) => k !== c.key);
                    onChange(next.length ? next : undefined);
                  }}
                />
                <span className="flex-1">{pick(c)}</span>
                {c.masked && <span className="text-[10px] text-cc-mist-400">{L("masked", "محجوب")}</span>}
              </label>
            );
          })}
        </div>
        <div className="flex justify-between border-t border-cc-mist-200/70 px-4 py-2.5">
          <button className="text-xs font-semibold text-cc-mist-500 hover:text-cc-ink-900" onClick={() => onChange(undefined)}>
            {L("Default", "الافتراضي")}
          </button>
          <button className="text-xs font-semibold text-cc-green-700 hover:text-cc-green-600" onClick={() => onChange(meta.columns.map((c) => c.key))}>
            {L("All columns", "كل الأعمدة")}
          </button>
        </div>
      </PopoverContent>
    </Popover>
  );
}

// --------------------------------------------------------------------------- //
// Analyse: count / add up by any column (answers "how many … by status / country / period")
// --------------------------------------------------------------------------- //
function GroupView({ meta, params, onPick }: { meta: DatasetMeta; params: QueryParams; onPick: (col: string, val: unknown) => void }) {
  const { L, pick, lang, valueLabel } = useControl();
  const groupable = meta.columns.filter((c) => c.groupable && !c.masked);
  const periodOpts = meta.has_period
    ? [
        ["period:month", L("Month", "الشهر")],
        ["period:quarter", L("Quarter", "الربع")],
        ["period:year", L("Year", "السنة")],
        ["period:day", L("Day", "اليوم")],
      ]
    : [];
  const [by, setBy] = useState<string>(groupable.find((c) => c.type === "status")?.key ?? groupable[0]?.key ?? periodOpts[0]?.[0] ?? "");
  const sums = meta.columns.filter((c) => c.sortable && !c.masked && isNumericType(c.type) && c.type !== "percent");
  const distinctable = meta.columns.filter((c) => c.agg === "count" && c.sortable && !c.masked);
  const [measure, setMeasure] = useState("count");

  const body: QueryParams = useMemo(() => {
    const { columns: _c, page: _p, page_size: _s, sort: _o, ...rest } = params;
    void _c; void _p; void _s; void _o;
    const m =
      measure === "count"
        ? [{ fn: "count", as: "n" }]
        : measure.startsWith("distinct:")
          ? [{ fn: "count", as: "n" }, { fn: "distinct", column: measure.slice(9), as: "v" }]
          : [{ fn: "count", as: "n" }, { fn: "sum", column: measure, as: "v" }];
    return { ...rest, group_by: by ? [by] : [], measures: m };
  }, [params, by, measure]);

  const q = useQuery({
    queryKey: ["control", "group", meta.key, body],
    queryFn: () => capi<GroupResult>(`/datasets/${meta.key}/group/`, { body }),
    enabled: !!by,
  });
  const col = meta.columns.find((c) => c.key === by);
  const key = measure === "count" ? "n" : "v";
  const unit = measure === "count" || measure.startsWith("distinct:") ? "count" : meta.columns.find((c) => c.key === measure)?.type === "money" ? "money" : "count";
  const label = (v: unknown) => {
    if (v === null || v === undefined || v === "") return L("(none)", "(غير محدد)");
    if (by.startsWith("period:")) return fmtBucket(by, v);
    if (col?.type === "country") return fmtCountry(v);
    const named = q.data?.labels?.[by]?.[String(v)];
    if (named) return lang === "ar" ? named[1] : named[0];
    const ch = col?.choices?.[String(v)];
    if (ch) return lang === "ar" ? ch[1] : ch[0];
    return valueLabel(String(v)) ?? (col?.type === "status" ? humanize(String(v)) : String(v));
  };
  const data = (q.data?.groups ?? []).map((g) => ({ raw: g[by], name: label(g[by]), n: Number(g.n ?? 0), v: Number(g[key] ?? 0) }));
  const totalV = data.reduce((a, b) => a + (key === "n" ? b.n : b.v), 0);

  return (
    <div className="p-5">
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div>
          <div className="mb-1.5 text-[12px] font-semibold text-cc-mist-600">{L("Group by", "التجميع حسب")}</div>
          <Select value={by} onValueChange={setBy}>
            <SelectTrigger className="h-9 w-56 rounded-xl border-cc-mist-200 text-[13px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {periodOpts.map(([k, t]) => (
                <SelectItem key={k} value={k}>
                  {L("Period", "الفترة")} · {t}
                </SelectItem>
              ))}
              {groupable.map((c) => (
                <SelectItem key={c.key} value={c.key}>
                  {pick(c)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <div className="mb-1.5 text-[12px] font-semibold text-cc-mist-600">{L("Measure", "المقياس")}</div>
          <Select value={measure} onValueChange={setMeasure}>
            <SelectTrigger className="h-9 w-64 rounded-xl border-cc-mist-200 text-[13px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="count">{L("Number of records", "عدد السجلات")}</SelectItem>
              {distinctable.map((c) => (
                <SelectItem key={c.key} value={`distinct:${c.key}`}>
                  {L("Unique", "عدد فريد")} · {pick(c)}
                </SelectItem>
              ))}
              {sums.map((c) => (
                <SelectItem key={c.key} value={c.key}>
                  {L("Sum of", "مجموع")} · {pick(c)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="ms-auto flex items-center gap-1.5 text-[12px] text-cc-mist-500">
          <Info className="h-3.5 w-3.5" />
          {L("Click a bar or a row to open its records.", "اضغط على أي عمود أو صف لفتح سجلاته.")}
        </div>
      </div>
      {q.isLoading ? (
        <div className="flex h-64 items-center justify-center text-cc-mist-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      ) : data.length === 0 ? (
        <div className="py-12 text-center text-sm text-cc-mist-400">{L("No records match.", "لا توجد سجلات مطابقة.")}</div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-5">
          <div className="h-80 rounded-2xl border border-cc-mist-200/70 bg-cc-mist-50/50 p-3 lg:col-span-3" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.slice(0, 40)} margin={{ top: 8, right: 8, left: 8, bottom: 40 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E4E9E7" vertical={false} />
                <XAxis dataKey="name" tickFormatter={chartText} tick={{ fontSize: 10, fill: "#6B7B78" }} axisLine={false} tickLine={false} angle={-30} textAnchor="end" interval={0} height={60} />
                <YAxis tick={{ fontSize: 10, fill: "#6B7B78" }} axisLine={false} tickLine={false} tickFormatter={(v) => fmtUnit(v, unit, true)} width={64} />
                <RTooltip cursor={{ fill: "rgba(47,173,111,0.08)" }} contentStyle={{ borderRadius: 12, border: "1px solid #E4E9E7", boxShadow: "0 10px 30px -12px rgba(10,41,40,0.25)", fontSize: 12 }} formatter={(v: number) => fmtUnit(v, unit)} />
                <Bar dataKey={key} fill="#2FAD6F" maxBarSize={44} radius={[8, 8, 0, 0]} cursor="pointer" onClick={(d: { raw?: unknown }) => onPick(by, d.raw ?? null)} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="max-h-80 overflow-y-auto rounded-2xl border border-cc-mist-200/70 lg:col-span-2">
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 bg-cc-mist-50 text-[11px] font-semibold uppercase tracking-[0.06em] text-cc-mist-500 rtl:tracking-normal">
                <tr>
                  <th className="px-3 py-2 text-start">{by.startsWith("period:") ? L("Period", "الفترة") : col ? pick(col) : by}</th>
                  <th className="px-3 py-2 text-end">{L("Records", "السجلات")}</th>
                  {key === "v" && <th className="px-3 py-2 text-end">{L("Value", "القيمة")}</th>}
                  <th className="px-3 py-2 text-end">%</th>
                </tr>
              </thead>
              <tbody>
                {data.map((d, i) => (
                  <tr key={i} className="cursor-pointer border-t border-cc-mist-100 transition-colors hover:bg-cc-green-50/70" onClick={() => onPick(by, d.raw ?? null)}>
                    <td className="px-3 py-2 font-medium text-cc-ink-800">{d.name}</td>
                    <td className="cc-num px-3 py-2 text-end">{fmtNumber(d.n)}</td>
                    {key === "v" && <td className="cc-num px-3 py-2 text-end font-semibold text-cc-ink-900" dir="ltr">{fmtUnit(d.v, unit)}</td>}
                    <td className="cc-num px-3 py-2 text-end text-cc-mist-500">
                      {totalV ? ((100 * (key === "n" ? d.n : d.v)) / totalV).toFixed(1) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="border-t border-cc-mist-200 bg-cc-mist-50 font-bold text-cc-ink-900">
                  <td className="px-3 py-2">{L("Total", "الإجمالي")}</td>
                  <td className="cc-num px-3 py-2 text-end">{fmtNumber(q.data?.totals?.n)}</td>
                  {key === "v" && <td className="cc-num px-3 py-2 text-end" dir="ltr">{fmtUnit(q.data?.totals?.v, unit)}</td>}
                  <td />
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
