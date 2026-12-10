import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowDownLeft, ArrowUpRight, CalendarClock, Play, Save, SlidersHorizontal, UserRound, Wallet } from "lucide-react";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { fmtDate, fmtMoney, fmtNumber, rangeArrow } from "../format";
import { Btn, ErrorBox, Loading, PageHeader } from "../components/Page";
import { EMPTY_REFINE, ReportRefine, SubjectPicker, refineBody, refineCount, type Refine } from "../components/ReportRefine";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import type { Period } from "../types";
import { ApproveButton, ExportButtons, ReportResult, SaveTemplateDialog, useLibrary, type RunResult } from "./reportParts";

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
  const [refine, setRefine] = useState<Refine>(EMPTY_REFINE);
  const [pages, setPages] = useState<Record<string, number>>({});
  const changeRefine = (r: Refine) => {
    setRefine(r);
    setPages({});
  };

  // Statements are usually about the whole history; other reports default to this month.
  useEffect(() => {
    if (!report) return;
    const p: Preset = report.subject ? "all" : "mtd";
    setPreset(p);
    setPeriod(presetPeriod(p));
    setPage(1);
    setRefine(EMPTY_REFINE);
    setPages({});
  }, [report?.code]); // eslint-disable-line react-hooks/exhaustive-deps

  const ready = !!report && report.kind !== "pack" && (!report.subject || !!subject);
  // Period, subject, scope, sections and per-section filters: the same for the screen, the files,
  // the saved template and the approved copy.
  const body = { period: report?.uses_period ? period : undefined, subject_id: subject?.id, ...refineBody(refine) };
  const run = useQuery({
    queryKey: ["control", "report-run", code, body, page, pages],
    queryFn: () => capi<RunResult>(`/reports/${code}/run/`, { body: { ...body, page, page_size: 50, section_pages: pages } }),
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
            <Btn size="sm" variant="secondary" disabled={!ready} onClick={() => setSaveOpen(true)}>
              <Save className="h-4 w-4" />
              {L("Save as template", "حفظ كقالب")}
            </Btn>
            <ApproveButton disabled={!ready || !run.data} body={{ report: report.code, ...body, title }} />
          </>
        }
      />

      <div className="cc-card mb-5 space-y-4 p-4">
        {report.subject && (
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-xs font-medium text-cc-mist-600">{subjectName}</span>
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
          <div className="text-xs text-cc-mist-500">{L("This report shows the position as it is now.", "يعرض هذا التقرير الوضع كما هو الآن.")}</div>
        )}
        {report.kind !== "kpis" && report.kind !== "pack" && (
          <RefineBlock>
            <ReportRefine report={report} value={refine} onChange={changeRefine} />
          </RefineBlock>
        )}
        {refineCount(refine) > 0 && (
          <div className="flex items-center gap-2 text-[12px] text-cc-mist-500">
            <SlidersHorizontal className="h-3.5 w-3.5 text-cc-green-600" />
            {L("The same refinements go into the files, the saved template and the approved copy.", "تنطبق نفس التضييقات على الملفات والقالب المحفوظ والنسخة المعتمدة.")}
            <button type="button" className="font-semibold text-cc-red-600 hover:underline" onClick={() => changeRefine(EMPTY_REFINE)}>
              {L("Clear all", "مسح الكل")}
            </button>
          </div>
        )}
      </div>

      {report.kind === "pack" && (
        <div className="rounded-xl border border-cc-amber-600/25 bg-cc-amber-100 p-4 text-sm text-cc-amber-600">
          {L("The funding & acquisition pack is prepared in ", "تُجهَّز حزمة التمويل والاستحواذ في ")}
          <Link to="/control/packs/new" className="font-semibold underline">
            {L("Funding & acquisition packs", "حزم التمويل والاستحواذ")}
          </Link>
          .
        </div>
      )}

      {report.subject && !subject && (
        <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-cc-mist-300 bg-white p-10 text-center">
          <UserRound className="h-8 w-8 text-cc-mist-300" />
          <div className="text-sm text-cc-mist-500">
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
              {run.data.balances && <Balances b={run.data.balances} />}
              <ReportResult
                data={run.data}
                page={page}
                onPage={setPage}
                controls={{
                  filters: refine.sectionFilters,
                  onFilters: (i, v) => {
                    const next = { ...refine.sectionFilters };
                    if (Object.keys(v).length) next[String(i)] = v;
                    else delete next[String(i)];
                    changeRefine({ ...refine, sectionFilters: next });
                  },
                  allowed: report.sections.map((x) => x.filters),
                  onPage: (i, p) => setPages((cur) => ({ ...cur, [String(i)]: p })),
                }}
              />
            </div>
          )}
        </>
      )}

      {saveOpen && (
        <SaveTemplateDialog
          open
          onOpenChange={setSaveOpen}
          defaultName={subject?.label ? `${title} — ${subject.label}` : title}
          payload={{ library_code: report.code, config: { subject_id: subject?.id, ...refineBody(refine), ...(report.uses_period && preset === "custom" ? { period } : {}) } }}
        />
      )}
    </div>
  );
}

function RunMeta({ data }: { data: RunResult }) {
  const { L } = useControl();
  const p = data.period;
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-cc-mist-500">
      {data.subject && (
        <span className="inline-flex items-center gap-1.5">
          <UserRound className="h-3.5 w-3.5 text-cc-green-700" />
          <span className="font-medium text-cc-mist-700">{data.subject.label}</span>
        </span>
      )}
      {p && (p.from || p.to) && (
        <span className="inline-flex items-center gap-1.5">
          <CalendarClock className="h-3.5 w-3.5 text-cc-green-700" />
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
      <span className="ms-auto inline-flex items-center gap-1 text-cc-green-700">
        <Play className="h-3 w-3" />
        {L("Live figures from the platform", "أرقام حية من المنصة")}
      </span>
    </div>
  );
}

/** The refine controls sit under the period, separated by a hairline. */
function RefineBlock({ children }: { children: React.ReactNode }) {
  return <div className="border-t border-cc-mist-100 pt-4 empty:hidden [&:not(:has(*))]:hidden">{children}</div>;
}

/** D7: opening balance, money in, money out and closing balance of the statement's account. */
function Balances({ b }: { b: NonNullable<RunResult["balances"]> }) {
  const { L, lang } = useControl();
  const tiles: [string, string, typeof Wallet, string][] = [
    [L("Opening balance", "الرصيد الافتتاحي"), b.opening, Wallet, "text-cc-ink-900"],
    [L("Money in", "الوارد"), b.money_in, ArrowDownLeft, "text-cc-green-700"],
    [L("Money out", "الصادر"), b.money_out, ArrowUpRight, "text-cc-red-600"],
    [L("Closing balance", "الرصيد الختامي"), b.closing, Wallet, "text-cc-ink-900"],
  ];
  return (
    <div className="mb-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {tiles.map(([label, v, Icon, tone], i) => (
          <div key={label} className={cn("cc-card flex items-center gap-3 p-4", i === 3 && "ring-1 ring-cc-green-500/40")}>
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cc-green-50 text-cc-green-700">
              <Icon className="h-5 w-5" />
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-medium text-cc-mist-500">{label}</div>
              <div className={cn("cc-num text-[20px] font-extrabold", tone)} dir="ltr">
                {fmtMoney(v)}
              </div>
            </div>
          </div>
        ))}
      </div>
      {b.available_now != null && (
        // M10-C1: the wallet now — what its owner can use and what pending withdrawals hold
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {([[L("Reserved for withdrawals at opening", "المحجوز لطلبات السحب في البداية"), b.reserved_opening], [L("Reserved for withdrawals at closing", "المحجوز لطلبات السحب في النهاية"), b.reserved_closing], [L("Available now", "المتاح حالياً"), b.available_now], [L("Reserved for withdrawals now", "المحجوز لطلبات السحب حالياً"), b.reserved_now]] as [string, string | undefined][]).map(([label, v]) => (
            <div key={label} className="cc-card flex items-center justify-between gap-3 px-4 py-3">
              <span className="text-[12px] font-medium text-cc-mist-500">{label}</span>
              <span className="cc-num text-[16px] font-bold text-cc-ink-900" dir="ltr">{fmtMoney(v)}</span>
            </div>
          ))}
        </div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-3 text-[11.5px] text-cc-mist-500">
        <span>{L("From", "المصدر")}: {lang === "ar" ? b.source_ar : b.source_en}</span>
        {b.whole_account && <span className="font-medium text-cc-ink-800">{L("Balances are for the whole account — not narrowed by the filters.", "الأرصدة للحساب كاملاً — لا تتأثر بعوامل التصفية.")}</span>}
        {!b.ledger_matches_balance && (
          <span className="inline-flex items-center gap-1 rounded-lg bg-cc-amber-100 px-2 py-0.5 font-medium text-cc-amber-600">
            <AlertTriangle className="h-3.5 w-3.5" />
            {L(`The ledger does not add up to the balance held now (${fmtMoney(b.balance_now)}).`, `مجموع القيود لا يساوي الرصيد الحالي (${fmtMoney(b.balance_now)}).`)}
          </span>
        )}
      </div>
    </div>
  );
}
