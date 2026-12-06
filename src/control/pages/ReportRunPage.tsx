import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CalendarClock, Check, Loader2, Play, Save, Search, UserRound, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { fmtDate, fmtNumber, rangeArrow } from "../format";
import { ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import type { Period } from "../types";
import { ApproveButton, ExportButtons, ReportResult, SaveTemplateDialog, useLibrary, type RunResult } from "./reportParts";

interface SubjectHit {
  id: string;
  label: string;
  ref: string;
  fields: Record<string, unknown>;
}

/** M13 — run one library report: period, subject (statements), on-screen result, export, save, approve. */
export default function ReportRunPage() {
  const { code = "" } = useParams();
  const [sp, setSp] = useSearchParams();
  const { L, lang } = useControl();
  const lib = useLibrary();
  const report = lib.data?.reports.find((r) => r.code.toUpperCase() === code.toUpperCase());

  const [preset, setPreset] = useState<Preset>(report?.subject ? "all" : "mtd");
  const [period, setPeriod] = useState<Period>(presetPeriod(report?.subject ? "all" : "mtd"));
  const [subject, setSubject] = useState<{ id: string; label: string } | null>(sp.get("subject") ? { id: sp.get("subject")!, label: "" } : null);
  const [page, setPage] = useState(1);
  const [saveOpen, setSaveOpen] = useState(false);

  // Statements are usually about the whole history; other reports default to this month.
  useEffect(() => {
    if (!report) return;
    const p: Preset = report.subject ? "all" : "mtd";
    setPreset(p);
    setPeriod(presetPeriod(p));
    setPage(1);
  }, [report?.code]); // eslint-disable-line react-hooks/exhaustive-deps

  const ready = !!report && report.kind !== "pack" && (!report.subject || !!subject);
  const body = { period: report?.uses_period ? period : undefined, subject_id: subject?.id };
  const run = useQuery({
    queryKey: ["control", "report-run", code, body, page],
    queryFn: () => capi<RunResult>(`/reports/${code}/run/`, { body: { ...body, page, page_size: 50 } }),
    enabled: ready,
    placeholderData: keepPreviousData,
  });

  // A subject opened from a link arrives with its id only: take its label from the run.
  useEffect(() => {
    if (run.data?.subject && subject && !subject.label && run.data.subject.id === subject.id) setSubject(run.data.subject);
  }, [run.data, subject]);

  if (lib.isLoading) return <Loading />;
  if (lib.error) return <ErrorBox error={lib.error} />;
  if (!report) return <ErrorBox error={L(`Unknown report ${code}.`, `تقرير غير معروف ${code}.`)} />;

  const title = lang === "ar" ? report.ar : report.en;
  const subjectName = lang === "ar" ? report.subject_ar : report.subject_en;

  return (
    <div>
      <PageHeader
        code={report.code}
        title={title}
        intro={lang === "ar" ? report.description_ar : report.description_en}
        crumbs={[{ label: L("Reports library", "مكتبة التقارير"), to: "/control/reports" }, { label: report.code }]}
        actions={
          <>
            <ExportButtons path={`/reports/${report.code}/export/`} body={body} disabled={!ready} />
            <Button size="sm" variant="outline" className="gap-1.5" disabled={!ready} onClick={() => setSaveOpen(true)}>
              <Save className="h-4 w-4" />
              {L("Save as template", "حفظ كقالب")}
            </Button>
            <ApproveButton disabled={!ready || !run.data} body={{ report: report.code, period: body.period, subject_id: subject?.id, title }} />
          </>
        }
      />

      <div className="mb-5 space-y-3 rounded-2xl border border-slate-200 bg-white/70 p-3">
        {report.subject && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-xs font-medium text-slate-600">{subjectName}</span>
            <SubjectPicker
              subject={report.subject}
              value={subject}
              placeholder={L(`Choose the ${subjectName?.toLowerCase()}…`, `اختر ${subjectName ?? ""}…`)}
              onChange={(s) => {
                setSubject(s);
                setPage(1);
                const next = new URLSearchParams(sp);
                if (s) next.set("subject", s.id);
                else next.delete("subject");
                setSp(next, { replace: true });
              }}
            />
          </div>
        )}
        {report.uses_period ? (
          <PeriodPicker
            preset={preset}
            period={period}
            onChange={(a, b) => {
              setPreset(a);
              setPeriod(b);
              setPage(1);
            }}
          />
        ) : (
          <div className="text-xs text-slate-500">{L("This report shows the position as it is now.", "يعرض هذا التقرير الوضع كما هو الآن.")}</div>
        )}
      </div>

      {report.kind === "pack" && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800">
          {L("The funding & acquisition pack is prepared in ", "تُجهَّز حزمة التمويل والاستحواذ في ")}
          <Link to="/control/packs/new" className="font-semibold underline">
            {L("Funding & acquisition packs", "حزم التمويل والاستحواذ")}
          </Link>
          .
        </div>
      )}

      {report.subject && !subject && (
        <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <UserRound className="h-8 w-8 text-slate-300" />
          <div className="text-sm text-slate-500">
            {L(`Choose the ${subjectName?.toLowerCase()} this statement is about.`, `اختر ${subjectName ?? ""} الذي يخصه هذا الكشف.`)}
          </div>
        </div>
      )}

      {ready && (
        <>
          {run.isLoading && <Loading label={L("Preparing the report…", "جارٍ تجهيز التقرير…")} />}
          {run.error && <ErrorBox error={run.error} />}
          {run.data && (
            <div className={cn("transition-opacity", run.isFetching && "opacity-60")}>
              <RunMeta data={run.data} />
              <ReportResult data={run.data} page={page} onPage={setPage} />
            </div>
          )}
        </>
      )}

      {saveOpen && (
        <SaveTemplateDialog
          open
          onOpenChange={setSaveOpen}
          defaultName={subject?.label ? `${title} — ${subject.label}` : title}
          payload={{ library_code: report.code, config: { subject_id: subject?.id, ...(report.uses_period && preset === "custom" ? { period } : {}) } }}
        />
      )}
    </div>
  );
}

function RunMeta({ data }: { data: RunResult }) {
  const { L } = useControl();
  const p = data.period;
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
      {data.subject && (
        <span className="inline-flex items-center gap-1.5">
          <UserRound className="h-3.5 w-3.5 text-[#9a7a12]" />
          <span className="font-medium text-slate-700">{data.subject.label}</span>
        </span>
      )}
      {p && (p.from || p.to) && (
        <span className="inline-flex items-center gap-1.5">
          <CalendarClock className="h-3.5 w-3.5 text-[#9a7a12]" />
          <span className="tabular-nums">
            {p.from ? fmtDate(p.from) : "…"} {rangeArrow()} {p.to ? fmtDate(p.to) : "…"}
          </span>
        </span>
      )}
      {data.sections && data.sections.length > 1 && (
        <span>
          {fmtNumber(data.sections.length)} {L("sections", "أقسام")}
        </span>
      )}
      <span className="ms-auto inline-flex items-center gap-1 text-emerald-700">
        <Play className="h-3 w-3" />
        {L("Live figures from the platform", "أرقام حية من المنصة")}
      </span>
    </div>
  );
}

export function SubjectPicker({
  subject,
  value,
  onChange,
  placeholder,
}: {
  subject: string;
  value: { id: string; label: string } | null;
  onChange: (v: { id: string; label: string } | null) => void;
  placeholder: string;
}) {
  const { L } = useControl();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [qLive, setQLive] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQLive(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  const hits = useQuery({
    queryKey: ["control", "report-subjects", subject, qLive],
    queryFn: () => capi<{ total: number; results: SubjectHit[] }>(`/reports/subjects/${subject}/?q=${encodeURIComponent(qLive)}`),
    enabled: open,
    placeholderData: keepPreviousData,
  });
  return (
    <div className="flex items-center gap-1">
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            className={cn(
              "inline-flex min-w-[16rem] items-center gap-2 rounded-lg border px-3 py-2 text-start text-sm transition",
              value ? "border-[#c9a227] bg-[#fdf8e6] font-medium text-[#0b1f3a]" : "border-slate-200 bg-white text-slate-400 hover:border-slate-300",
            )}
          >
            <Search className="h-4 w-4 shrink-0 text-slate-400" />
            <span className="truncate">{value ? value.label || value.id : placeholder}</span>
          </button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-[22rem] p-2">
          <Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Name, e-mail or reference…", "الاسم أو البريد أو المرجع…")} className="mb-2" />
          <div className="max-h-72 overflow-y-auto">
            {hits.isLoading && (
              <div className="flex justify-center py-6">
                <Loader2 className="h-4 w-4 animate-spin text-[#c9a227]" />
              </div>
            )}
            {hits.data?.results.length === 0 && <div className="py-6 text-center text-xs text-slate-400">{L("Nothing found.", "لا توجد نتائج.")}</div>}
            {hits.data?.results.map((h) => (
              <button
                key={h.id}
                onClick={() => {
                  onChange({ id: h.id, label: h.label });
                  setOpen(false);
                }}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-start text-sm hover:bg-[#fbf7ea]"
              >
                <span className="min-w-0 flex-1 truncate">{h.label}</span>
                {h.ref && <span className="font-mono text-[11px] text-slate-400">{h.ref}</span>}
                {value?.id === h.id && <Check className="h-4 w-4 text-emerald-600" />}
              </button>
            ))}
            {hits.data && hits.data.total > hits.data.results.length && (
              <div className="px-2 pt-1 text-[11px] text-slate-400">
                {L(`${hits.data.total} in total — type to narrow down.`, `${hits.data.total} إجمالاً — اكتب لتضييق البحث.`)}
              </div>
            )}
          </div>
        </PopoverContent>
      </Popover>
      {value && (
        <Button variant="ghost" size="icon" className="h-8 w-8" title={L("Clear", "مسح")} onClick={() => onChange(null)}>
          <X className="h-4 w-4" />
        </Button>
      )}
    </div>
  );
}
