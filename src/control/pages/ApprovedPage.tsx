import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BadgeCheck, CheckCircle2, FileDown, Fingerprint, History, PenLine, Plus, Search } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { capi, cdownload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { countLabel, fmtDateTime, fmtNumber, fmtPeriod, fmtUnit, shortHash } from "../format";
import { Card, Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import { InterimNotice, periodStillOpen } from "./reportParts";
import type { Period } from "../types";

interface Approved {
  id: string;
  title: string;
  library_code: string | null;
  period_label: string;
  period: Period | null;
  as_of: string;
  approved_at: string;
  approved_by: string | null;
  note: string;
  data_hash: string;
  has_file: boolean;
  corrections: number;
  /** approved before the period ended — its period figures still moved with the remaining days */
  open_at_approval?: boolean;
}

interface ApprovedPage {
  results: Approved[];
  total: number;
  offset: number;
  limit: number;
}

/** period: the period's figure (recomputed the same later) · position: the position at approval */
type Basis = "period" | "position";
type RowStatus = "same" | "changed" | "corrected" | "position" | "definition" | "unavailable";

interface ApprovedDetail extends Approved {
  /** the approved PDF's own SHA-256, taken at approval; file_intact = the kept file still matches it */
  file_sha256?: string | null;
  file_intact?: boolean | null;
  figures: { key: string; en: string; ar: string; unit?: string | null; value: string | number | null; basis?: Basis; definition_en?: string; definition_ar?: string }[];
  correction_list: {
    id: string;
    figure: string;
    value_as_approved: string;
    value_now: string;
    explanation: string;
    audit_ref: string | null;
    recorded_by: string | null;
    recorded_at: string;
  }[];
  compare?: {
    available: boolean;
    reason?: string;
    reason_ar?: string;
    rows: {
      key: string;
      en: string;
      ar: string;
      unit?: string | null;
      approved: string | number | null;
      now: string | number | null;
      basis: Basis;
      status: RowStatus;
      changed: boolean;
      definition_changed?: boolean | null;
      unavailable_en?: string | null;
      unavailable_ar?: string | null;
      definition_now_en?: string;
      definition_now_ar?: string;
    }[];
    changed?: number;
    corrected?: number;
    redefined?: number;
    unavailable?: number;
    positions?: number;
    period_figures_match?: boolean | null;
    open_at_approval?: boolean;
    fingerprint_now?: string;
  };
}

interface LibraryReport {
  code: string;
  category: string;
  category_en: string;
  category_ar: string;
  en: string;
  ar: string;
  kind: string;
  subject: string | null;
  uses_period: boolean;
}

function fig(v: unknown, unit?: string | null) {
  if (v === null || v === undefined || v === "") return "—";
  return fmtUnit(v, unit || "number");
}

/** M14-S4: reports frozen at approval — the figures, the data fingerprint and the PDF as approved. */
export function ApprovedPage() {
  const { L, can, sees } = useControl();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [approveOpen, setApproveOpen] = useState(false);
  // searched on the server, a page of 100 at a time (newest first) — the archive keeps every copy
  useEffect(() => {
    const t = setTimeout(() => setSearch(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  const list = useInfiniteQuery({
    queryKey: ["control", "approved", search],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => capi<ApprovedPage>(`/history/approved/?offset=${pageParam}${search ? `&q=${encodeURIComponent(search)}` : ""}`),
    getNextPageParam: (last) => (last.offset + last.results.length < last.total ? last.offset + last.limit : undefined),
  });
  const canApprove = can("approve", "full") && sees("numbers") && can("export", "view");
  const rows = useMemo(() => (list.data?.pages ?? []).flatMap((p) => p.results), [list.data]);
  const total = list.data?.pages[0]?.total ?? 0;

  return (
    <div>
      <PageHeader
        code="M14-S4"
        title={L("Approved reports archive", "أرشيف التقارير المعتمدة")}
        intro={L(
          "Every approved report keeps its figures, a fingerprint of the data and its PDF exactly as approved. Later changes never overwrite them — they are recorded as corrections with an explanation and an audit reference.",
          "كل تقرير معتمد يحتفظ بأرقامه وبصمة بياناته وملف PDF كما اعتُمد بالضبط. التغييرات اللاحقة لا تكتب فوقها أبداً — تُسجَّل كتصحيحات بتوضيح ومرجع تدقيق.",
        )}
        crumbs={[{ label: L("History", "السجل التاريخي") }]}
        actions={
          <>
            <Button size="sm" variant="outline" className="gap-1.5" asChild>
              <Link to="/control/history/as-of">
                <History className="h-4 w-4" />
                {L("Reports as of a reference date", "التقارير بتاريخ مرجعي")}
              </Link>
            </Button>
            {canApprove && (
              <Button size="sm" className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setApproveOpen(true)}>
                <BadgeCheck className="h-4 w-4" />
                {L("Approve a report", "اعتماد تقرير")}
              </Button>
            )}
          </>
        }
      />

      {list.isLoading && <Loading />}
      {list.error && <ErrorBox error={list.error} />}
      {list.data && (
        <Card
          title={L(
            `${fmtNumber(total)} approved ${total === 1 ? "report" : "reports"}${search ? " found" : ""}`,
            countLabel(total, ["", ""], ["تقرير معتمد واحد", "تقريران معتمدان", "تقارير معتمدة", "تقريراً معتمداً", "تقرير معتمد"]),
          )}
          actions={
            <div className="relative">
              <Search className="pointer-events-none absolute start-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-cc-mist-400" />
              <Input className="h-8 w-56 ps-8 text-xs" placeholder={L("Search title, code, approver…", "ابحث بالعنوان أو الرمز أو المعتمِد…")} value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
          }
          bodyClass="p-0"
        >
          {rows.length === 0 ? (
            <div className="p-4">
              <Empty>
                {search
                  ? L("No approved report matches your search.", "لا يوجد تقرير معتمد يطابق بحثك.")
                  : L("No report has been approved yet. Approving freezes a report's figures and PDF for good.", "لم يُعتمد أي تقرير بعد. الاعتماد يجمّد أرقام التقرير وملفه نهائياً.")}
              </Empty>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-cc-mist-50 text-[11px] uppercase tracking-wide text-cc-mist-500">
                  <tr>
                    <th className="px-4 py-2 text-start font-medium">{L("Report", "التقرير")}</th>
                    <th className="px-4 py-2 text-start font-medium">{L("Period", "الفترة")}</th>
                    <th className="px-4 py-2 text-start font-medium">{L("Approved", "الاعتماد")}</th>
                    <th className="px-4 py-2 text-start font-medium">{L("Data fingerprint", "بصمة البيانات")}</th>
                    <th className="px-4 py-2 text-end font-medium">{L("Corrections", "التصحيحات")}</th>
                    <th className="px-4 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-cc-mist-100">
                  {rows.map((a) => (
                    <tr key={a.id} className="cursor-pointer hover:bg-cc-green-50/60" onClick={() => navigate(`/control/history/approved/${a.id}`)}>
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-cc-ink-900">{a.title}</div>
                        {a.library_code && <div className="font-mono text-[11px] text-cc-mist-400">{a.library_code}</div>}
                      </td>
                      <td className="whitespace-nowrap px-4 py-2.5 text-cc-mist-600">
                        {fmtPeriod(a.period, a.period_label || "—")}
                        {a.open_at_approval && (
                          <div className="text-[11px] text-cc-amber-600">{L("Approved before the period ended", "اعتُمد قبل انتهاء الفترة")}</div>
                        )}
                      </td>
                      <td className="px-4 py-2.5">
                        <div className="whitespace-nowrap tabular-nums text-cc-mist-700" style={{ textAlign: "start" }}>
                          {fmtDateTime(a.approved_at)}
                        </div>
                        <div className="text-[11px] text-cc-mist-400">{a.approved_by ?? "—"}</div>
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-cc-mist-500" dir="ltr" style={{ textAlign: "start" }} title={a.data_hash}>
                        {shortHash(a.data_hash, 8)}
                      </td>
                      <td className="px-4 py-2.5 text-end">
                        {a.corrections ? (
                          <span className="rounded-full bg-cc-amber-100 px-2 py-0.5 text-[11px] font-medium text-cc-amber-600">{fmtNumber(a.corrections)}</span>
                        ) : (
                          <span className="text-cc-mist-300">0</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-end" onClick={(e) => e.stopPropagation()}>
                        {a.has_file && (
                          <Button
                            size="sm"
                            variant="ghost"
                            className="h-7 gap-1 px-2 text-xs text-cc-green-700"
                            onClick={() => cdownload(`/history/approved/${a.id}/file/`, `${a.title}.pdf`).catch((e) => toast.error(errorMessage(e)))}
                          >
                            <FileDown className="h-3.5 w-3.5" />
                            PDF
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {list.hasNextPage && (
                <div className="border-t border-cc-mist-100 p-3 text-center">
                  <Button size="sm" variant="outline" onClick={() => list.fetchNextPage()} disabled={list.isFetchingNextPage}>
                    {L(`Show more (${fmtNumber(total - rows.length)} older)`, `عرض المزيد (${fmtNumber(total - rows.length)} أقدم)`)}
                  </Button>
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {approveOpen && <ApproveDialog onClose={() => setApproveOpen(false)} onDone={(id) => navigate(`/control/history/approved/${id}`)} />}
    </div>
  );
}

function ApproveDialog({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const { L, pick } = useControl();
  const qc = useQueryClient();
  const lib = useQuery({
    queryKey: ["control", "report-library"],
    queryFn: () => capi<{ reports: LibraryReport[] }>("/reports/"),
    staleTime: 10 * 60_000,
  });
  const [code, setCode] = useState("");
  const [preset, setPreset] = useState<Preset>("last_month");
  const [period, setPeriod] = useState<Period>(presetPeriod("last_month"));
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  // Reports about one subject (an investor, a property…) are approved from their statement, not here.
  const choices = (lib.data?.reports ?? []).filter((r) => !r.subject && r.kind !== "pack");
  const report = choices.find((r) => r.code === code);

  const submit = async () => {
    if (!report) return;
    setBusy(true);
    try {
      const a = await capi<Approved>("/history/approved/", {
        body: { report: report.code, period: report.uses_period ? period : undefined, title: title.trim(), note: note.trim() },
      });
      toast.success(L("Report approved and frozen", "تم اعتماد التقرير وتجميده"));
      qc.invalidateQueries({ queryKey: ["control", "approved"] });
      onDone(a.id);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{L("Approve a report", "اعتماد تقرير")}</DialogTitle>
        </DialogHeader>
        {lib.isLoading && <Loading />}
        {lib.error && <ErrorBox error={lib.error} />}
        {lib.data && (
          <div className="space-y-4">
            <Field label={L("Report", "التقرير")}>
              <Select value={code} onValueChange={setCode}>
                <SelectTrigger>
                  <SelectValue placeholder={L("Choose a report from the library", "اختر تقريراً من المكتبة")} />
                </SelectTrigger>
                <SelectContent className="max-h-80">
                  {choices.map((r) => (
                    <SelectItem key={r.code} value={r.code}>
                      <span className="font-mono text-[11px] text-cc-mist-400">{r.code}</span> {pick(r)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            {report?.uses_period && (
              <div>
                <span className="mb-1 block text-xs font-medium text-cc-mist-600">{L("Period", "الفترة")}</span>
                <PeriodPicker preset={preset} period={period} onChange={(a, b) => { setPreset(a); setPeriod(b); }} />
              </div>
            )}
            {report?.uses_period && periodStillOpen(period) && <InterimNotice />}
            <Field label={L("Title (optional)", "العنوان (اختياري)")} hint={L("Defaults to the report name and period.", "افتراضياً اسم التقرير والفترة.")}>
              <Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
            </Field>
            <Field label={L("Approval note (optional)", "ملاحظة الاعتماد (اختيارية)")}>
              <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </Field>
            <div className="rounded-lg border border-cc-amber-600/25 bg-cc-amber-100 px-3 py-2 text-xs text-cc-amber-600">
              {L(
                "Approving freezes the figures, the data fingerprint and the PDF permanently. Any later change is recorded as a correction — the approved copy is never edited.",
                "الاعتماد يجمّد الأرقام وبصمة البيانات وملف PDF نهائياً. أي تغيير لاحق يُسجَّل كتصحيح — ولا تُعدَّل النسخة المعتمدة أبداً.",
              )}
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={submit} disabled={!report || busy}>
            <BadgeCheck className="h-4 w-4" />
            {busy ? L("Approving…", "جارٍ الاعتماد…") : L("Approve and freeze", "اعتماد وتجميد")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** One approved report: figures as approved vs. today, corrections log, frozen PDF. */
export function ApprovedDetailPage() {
  const { id = "" } = useParams();
  const { L, pick, can } = useControl();
  const [correct, setCorrect] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["control", "approved", id],
    queryFn: () => capi<ApprovedDetail>(`/history/approved/${encodeURIComponent(id)}/?compare=1`),
  });
  const canCorrect = can("approve", "full") || can("edit", "full");

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const a = q.data!;
  const cmp = a.compare;
  const nowBy = Object.fromEntries((cmp?.rows ?? []).map((r) => [r.key, r]));
  const corrBy = a.correction_list.reduce<Record<string, number>>((acc, c) => ({ ...acc, [c.figure]: (acc[c.figure] ?? 0) + 1 }), {});
  // the period's figures as approved vs today — positions always move and are left out
  const sameData = cmp?.available ? (cmp.period_figures_match ?? null) : null;
  const openAt = cmp?.open_at_approval ?? a.open_at_approval;

  return (
    <div>
      <PageHeader
        code="M14-S4"
        title={a.title}
        crumbs={[{ label: L("Approved reports archive", "أرشيف التقارير المعتمدة"), to: "/control/history/approved" }, { label: a.library_code || fmtPeriod(a.period, a.period_label) }]}
        actions={
          <>
            {canCorrect && a.figures.length > 0 && (
              <Button size="sm" variant="outline" className="gap-1.5" onClick={() => setCorrect("")}>
                <PenLine className="h-4 w-4" />
                {L("Record a correction", "تسجيل تصحيح")}
              </Button>
            )}
            {a.has_file && (
              <Button
                size="sm"
                className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800"
                onClick={() => cdownload(`/history/approved/${a.id}/file/`, `${a.title}.pdf`).catch((e) => toast.error(errorMessage(e)))}
              >
                <FileDown className="h-4 w-4" />
                {L("Approved PDF", "ملف PDF المعتمد")}
              </Button>
            )}
          </>
        }
      />

      <div className={cn("mb-5 grid gap-3 md:grid-cols-4", a.has_file && a.file_sha256 && "md:grid-cols-3 xl:grid-cols-5")}>
        <Meta label={L("Period", "الفترة")} value={fmtPeriod(a.period, a.period_label || "—")} />
        <Meta label={L("Figures as of", "الأرقام كما في")} value={<span>{fmtDateTime(a.as_of)}</span>} />
        <Meta label={L("Approved", "الاعتماد")} value={<span>{fmtDateTime(a.approved_at)}</span>} sub={a.approved_by ?? undefined} />
        <Meta
          label={L("Data fingerprint", "بصمة البيانات")}
          value={
            <span className="inline-flex items-center gap-1.5 font-mono text-xs" dir="ltr" title={a.data_hash}>
              <Fingerprint className="h-3.5 w-3.5 text-cc-green-500" />
              {shortHash(a.data_hash, 8)}
            </span>
          }
          sub={
            sameData === null
              ? cmp?.available && cmp.unavailable
                ? L(`${cmp.unavailable} figure(s) cannot be computed today — not compared`, `${cmp.unavailable} من الأرقام لا يمكن حسابها اليوم — لم تُقارن`)
                : undefined
              : sameData
                ? L("The period's figures still match today", "أرقام الفترة ما زالت مطابقة اليوم")
                : L("The period's figures differ today", "أرقام الفترة تختلف اليوم")
          }
          tone={sameData === false ? "warn" : sameData ? "good" : undefined}
        />
        {a.has_file && a.file_sha256 && (
          <Meta
            label={L("Approved PDF fingerprint", "بصمة ملف PDF المعتمد")}
            value={
              <span className="inline-flex items-center gap-1.5 font-mono text-xs" dir="ltr" title={a.file_sha256}>
                <Fingerprint className="h-3.5 w-3.5 text-cc-green-500" />
                {shortHash(a.file_sha256, 8)}
              </span>
            }
            sub={
              a.file_intact === false
                ? L("The kept PDF no longer matches its approval fingerprint", "ملف PDF المحفوظ لم يعد يطابق بصمة اعتماده")
                : a.file_intact
                  ? L("The kept PDF is the file approved", "ملف PDF المحفوظ هو الملف المعتمد نفسه")
                  : undefined
            }
            tone={a.file_intact === false ? "warn" : a.file_intact ? "good" : undefined}
          />
        )}
      </div>
      {openAt && (
        <div className="mb-5 flex items-start gap-2 rounded-xl border border-cc-amber-600/25 bg-cc-amber-100/60 px-4 py-3 text-sm text-cc-amber-600">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            {L(
              "Approved before the period ended: the period's figures also moved with the activity of its remaining days after approval — a difference is not necessarily a correction.",
              "اعتُمد قبل انتهاء الفترة: أرقام الفترة تحركت أيضاً بنشاط أيامها المتبقية بعد الاعتماد — فالفرق ليس بالضرورة تصحيحاً.",
            )}
          </span>
        </div>
      )}
      {a.note && (
        <div className="mb-5 rounded-xl border border-cc-mist-200 bg-white px-4 py-3 text-sm text-cc-mist-600">
          <span className="font-semibold text-cc-ink-900">{L("Approval note: ", "ملاحظة الاعتماد: ")}</span>
          {a.note}
        </div>
      )}

      <Card
        title={L("Figures as approved vs. today", "الأرقام كما اعتُمدت مقابل اليوم")}
        actions={
          cmp?.available ? (
            cmp.changed ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-cc-amber-100 px-2 py-0.5 text-[11px] font-medium text-cc-amber-600">
                <AlertTriangle className="h-3 w-3" />
                {L(`${cmp.changed} changed since approval`, `${cmp.changed} تغيّر منذ الاعتماد`)}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded-full bg-cc-green-50 px-2 py-0.5 text-[11px] font-medium text-cc-green-700">
                <CheckCircle2 className="h-3 w-3" />
                {L("Nothing changed since approval", "لم يتغير شيء منذ الاعتماد")}
              </span>
            )
          ) : null
        }
        bodyClass="p-0"
      >
        {cmp && !cmp.available && (
          <div className="border-b border-cc-mist-100 bg-cc-mist-50 px-4 py-2 text-xs text-cc-mist-500">
            {L("Today's figures cannot be recomputed for this report", "لا يمكن إعادة حساب أرقام اليوم لهذا التقرير")}
            {cmp.reason ? ` — ${L(cmp.reason, cmp.reason_ar || cmp.reason)}` : ""}
          </div>
        )}
        {a.figures.length === 0 ? (
          <div className="p-4">
            <Empty>{L("This report has no headline figures.", "هذا التقرير بلا أرقام رئيسية.")}</Empty>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-cc-mist-50 text-[11px] uppercase tracking-wide text-cc-mist-500">
                <tr>
                  <th className="px-4 py-2 text-start font-medium">{L("Figure", "الرقم")}</th>
                  <th className="px-4 py-2 text-end font-medium">{L("As approved", "كما اعتُمد")}</th>
                  <th className="px-4 py-2 text-end font-medium">{L("Today", "اليوم")}</th>
                  <th className="px-4 py-2 text-start font-medium">{L("Since approval", "منذ الاعتماد")}</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-cc-mist-100">
                {a.figures.map((f) => {
                  const r = nowBy[f.key];
                  return (
                    <tr key={f.key} className={cn(r?.status === "changed" && "bg-cc-amber-100/50")}>
                      <td className="px-4 py-2.5 text-cc-mist-700">
                        {pick(f)}
                        {(r?.basis ?? f.basis) === "position" && (
                          <span className="ms-1.5 text-[11px] text-cc-mist-400">{L("· position at approval", "· الموقف وقت الاعتماد")}</span>
                        )}
                        {corrBy[f.key] ? (
                          <span className="ms-2 rounded-full bg-cc-amber-100 px-1.5 text-[10px] font-medium text-cc-amber-600">
                            {L(`${corrBy[f.key]} correction(s)`, `${corrBy[f.key]} تصحيح`)}
                          </span>
                        ) : null}
                      </td>
                      <td className="px-4 py-2.5 text-end font-semibold tabular-nums text-cc-ink-900" dir="ltr">{fig(f.value, f.unit)}</td>
                      <td className={cn("px-4 py-2.5 text-end tabular-nums", r?.status === "changed" ? "font-semibold text-cc-amber-600" : "text-cc-mist-500")} dir="ltr">
                        {cmp?.available ? fig(r?.now, f.unit) : "—"}
                      </td>
                      <td className="px-4 py-2.5">{cmp?.available && r ? <StatusTag r={r} /> : null}</td>
                      <td className="px-4 py-2.5 text-end">
                        {canCorrect && r?.status === "changed" && (
                          <Button size="sm" variant="ghost" className="h-7 px-2 text-xs text-cc-green-700" onClick={() => setCorrect(f.key)}>
                            {L("Record correction", "تسجيل تصحيح")}
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card className="mt-5" title={L("Corrections log", "سجل التصحيحات")} bodyClass={a.correction_list.length ? "p-0" : undefined}>
        {a.correction_list.length === 0 ? (
          <Empty>{L("No correction has been recorded against this report.", "لم يُسجَّل أي تصحيح على هذا التقرير.")}</Empty>
        ) : (
          <ul className="divide-y divide-cc-mist-100">
            {a.correction_list.map((c) => {
              const f = a.figures.find((x) => x.key === c.figure);
              return (
                <li key={c.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-sm font-medium text-cc-ink-900">{f ? pick(f) : c.figure}</div>
                    <div className="flex items-center gap-2 text-[11px] text-cc-mist-400">
                      {c.audit_ref && (
                        <span className="rounded bg-cc-mist-100 px-1.5 font-mono text-cc-mist-600" title={L("Audit reference", "مرجع التدقيق")}>
                          {c.audit_ref}
                        </span>
                      )}
                      <span>{fmtDateTime(c.recorded_at)}</span>
                      <span>· {c.recorded_by ?? "—"}</span>
                    </div>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-sm tabular-nums" dir="ltr" style={{ justifyContent: "flex-start" }}>
                    <span className="text-cc-mist-400 line-through">{fig(c.value_as_approved, f?.unit)}</span>
                    <span className="text-cc-mist-300">→</span>
                    <span className="font-semibold text-cc-amber-600">{fig(c.value_now, f?.unit)}</span>
                  </div>
                  <p className="mt-1 text-xs text-cc-mist-600">{c.explanation}</p>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {correct !== null && (
        <CorrectionDialog
          report={a}
          initialFigure={correct}
          onClose={() => setCorrect(null)}
          onDone={() => {
            setCorrect(null);
            q.refetch();
          }}
        />
      )}
    </div>
  );
}

/** What happened to one approved figure since approval (M14-C5): the same, changed (a correction to record),
 *  corrected (a recorded correction explains today's value), a position (another day's position, not a
 *  correction) or a changed definition (it counts something else now). */
function StatusTag({ r }: { r: NonNullable<ApprovedDetail["compare"]>["rows"][number] }) {
  const { L, pick } = useControl();
  const tag = (cls: string, text: string, title?: string) => (
    <span title={title} className={cn("inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium", cls)}>
      {text}
    </span>
  );
  switch (r.status) {
    case "changed":
      return tag("bg-cc-amber-100 text-cc-amber-600", L("Changed — record the correction", "تغيّر — سجّل التصحيح"));
    case "corrected":
      return tag("bg-cc-green-50 text-cc-green-700", L("Corrected (recorded)", "صُحّح (مسجّل)"));
    case "position":
      return tag(
        "bg-cc-mist-100 text-cc-mist-600",
        L("Position — not comparable", "موقف لحظي — غير قابل للمقارنة"),
        L(
          "The period does not apply to this figure: the approved value is the position at approval and today's is today's position — not a correction of the report.",
          "لا تنطبق الفترة على هذا الرقم: القيمة المعتمدة هي الموقف وقت الاعتماد وقيمة اليوم هي موقف اليوم — وليست تصحيحاً للتقرير.",
        ),
      );
    case "unavailable":
      return tag(
        "bg-cc-mist-100 text-cc-mist-600",
        L("Unavailable today — not a change", "غير متاح اليوم — وليس تغييراً"),
        r.unavailable_en ? pick({ en: r.unavailable_en, ar: r.unavailable_ar ?? r.unavailable_en }) : undefined,
      );
    case "definition":
      return tag(
        "bg-cc-mist-100 text-cc-ink-800",
        L("Definition changed since approval", "تغيّر التعريف منذ الاعتماد"),
        r.definition_now_en ? `${L("Definition now: ", "التعريف الآن: ")}${pick({ en: r.definition_now_en, ar: r.definition_now_ar ?? r.definition_now_en })}` : undefined,
      );
    default:
      return tag("bg-cc-green-50 text-cc-green-700", L("Same", "مطابق"));
  }
}

function Meta({ label, value, sub, tone }: { label: string; value: React.ReactNode; sub?: string; tone?: "good" | "warn" }) {
  return (
    <div className="cc-card p-3.5 shadow-sm">
      <div className="text-[11px] text-cc-mist-400">{label}</div>
      <div className="mt-1 text-sm font-medium text-cc-ink-900">{value}</div>
      {sub && <div className={cn("mt-0.5 text-[11px]", tone === "warn" ? "text-cc-amber-600" : tone === "good" ? "text-cc-green-700" : "text-cc-mist-400")}>{sub}</div>}
    </div>
  );
}

function CorrectionDialog({ report, initialFigure, onClose, onDone }: { report: ApprovedDetail; initialFigure: string; onClose: () => void; onDone: () => void }) {
  const { L, pick } = useControl();
  const nowOf = (key: string) => {
    const r = report.compare?.rows.find((x) => x.key === key);
    return r && r.now !== null && r.now !== undefined ? String(r.now) : "";
  };
  const [figure, setFigure] = useState(initialFigure);
  const [value, setValue] = useState(initialFigure ? nowOf(initialFigure) : "");
  const [explanation, setExplanation] = useState("");
  const [busy, setBusy] = useState(false);
  const f = report.figures.find((x) => x.key === figure);
  const valid = !!f && value.trim().length > 0 && explanation.trim().length >= 10;

  const submit = async () => {
    setBusy(true);
    try {
      const r = await capi<{ id: string; audit_ref: string | null }>(`/history/approved/${report.id}/corrections/`, {
        body: { figure, value_now: value.trim(), explanation: explanation.trim() },
      });
      toast.success(L("Correction recorded", "تم تسجيل التصحيح"), { description: r.audit_ref ?? undefined });
      onDone();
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
          <DialogTitle>{L("Record a correction", "تسجيل تصحيح")}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <Field label={L("Figure", "الرقم")}>
            <Select
              value={figure}
              onValueChange={(v) => {
                setFigure(v);
                setValue(nowOf(v));
              }}
            >
              <SelectTrigger>
                <SelectValue placeholder={L("Choose the figure", "اختر الرقم")} />
              </SelectTrigger>
              <SelectContent className="max-h-80">
                {report.figures
                  .filter((x) => (report.compare?.rows.find((r) => r.key === x.key)?.basis ?? x.basis) !== "position")
                  .map((x) => (
                    <SelectItem key={x.key} value={x.key}>
                      {pick(x)}
                    </SelectItem>
                  ))}
              </SelectContent>
            </Select>
          </Field>
          {f && (
            <div className="rounded-lg bg-cc-mist-50 px-3 py-2 text-xs text-cc-mist-600">
              {L("Value as approved:", "القيمة كما اعتُمدت:")}{" "}
              <span className="font-semibold tabular-nums text-cc-ink-900" dir="ltr">
                {fig(f.value, f.unit)}
              </span>
            </div>
          )}
          <Field label={L("Correct value", "القيمة الصحيحة")}>
            <Input dir="ltr" value={value} maxLength={120} onChange={(e) => setValue(e.target.value)} />
          </Field>
          <Field label={L("Explanation", "التوضيح")} hint={L("What changed and why (at least 10 characters). It is kept in the audit log.", "ما الذي تغيّر ولماذا (10 أحرف على الأقل). يُحفظ في سجل التدقيق.")}>
            <Textarea rows={3} value={explanation} onChange={(e) => setExplanation(e.target.value)} />
          </Field>
          <div className="text-[11px] text-cc-mist-400">
            {L("The approved copy is never edited — the correction is shown alongside it.", "النسخة المعتمدة لا تُعدَّل أبداً — يظهر التصحيح بجانبها.")}
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={submit} disabled={!valid || busy}>
            <Plus className="h-4 w-4" />
            {L("Record correction", "تسجيل التصحيح")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default ApprovedPage;
