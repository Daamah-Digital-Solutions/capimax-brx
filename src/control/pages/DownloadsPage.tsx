import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Clock, Download, FileSpreadsheet, FileText, Loader2, RefreshCw, Search, Sheet } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { capi, cdownload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { fmtDateTime, fmtNumber } from "../format";
import { Empty, ErrorBox, Loading, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import type { Job } from "../types";
import { jobStatus } from "./reportParts";

const KIND: Record<string, [string, string]> = {
  export: ["Export / report", "تصدير / تقرير"],
  scheduled_report: ["Scheduled report", "تقرير مجدول"],
  snapshot: ["Snapshot", "لقطة"],
  reconciliation: ["Reconciliation", "مطابقة"],
  archive_documents: ["Document archiving", "أرشفة المستندات"],
  funding_pack: ["Funding pack", "حزمة تمويل"],
  approved_report: ["Approved report", "تقرير معتمد"],
};

const FORMAT_ICON: Record<string, React.ElementType> = { xlsx: FileSpreadsheet, csv: Sheet, pdf: FileText };

/** M13-S5 — downloads centre: every file prepared for you (exports, reports, schedules, packs). */
export default function DownloadsPage() {
  const { L, lang, me, can } = useControl();
  const isGm = me?.grant.role === "general_manager";
  const [all, setAll] = useState(false);
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const jobs = useQuery({
    queryKey: ["control", "jobs", all],
    queryFn: () => capi<Job[]>(`/jobs/${all ? "?all=1" : ""}`),
    // Keep the list live while something is still being prepared.
    refetchInterval: (query) => ((query.state.data as Job[] | undefined)?.some((j) => j.status === "queued" || j.status === "running") ? 2500 : false),
  });

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (jobs.data ?? []).filter(
      (j) => (!status || j.status === status) && (!needle || [j.ref, j.title, j.file_name, j.requested_by].some((x) => (x || "").toLowerCase().includes(needle))),
    );
  }, [jobs.data, status, q]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const j of jobs.data ?? []) c[j.status] = (c[j.status] ?? 0) + 1;
    return c;
  }, [jobs.data]);

  const download = async (j: Job) => {
    try {
      await cdownload(`/jobs/${j.id}/download/`, j.file_name || j.ref);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <div>
      <PageHeader
        code="M13-S5"
        title={L("Downloads centre", "مركز التنزيلات")}
        intro={L(
          "Every file prepared for you — exports, reports, statements, scheduled reports and packs. Files are built with your role's access and only you can download them; every download is recorded.",
          "كل ملف جُهّز لك — التصديرات والتقارير والكشوف والتقارير المجدولة والحزم. تُبنى الملفات حسب صلاحيتك ولا يمكن تنزيلها إلا لك، وكل تنزيل مسجَّل.",
        )}
        actions={
          <Button size="sm" variant="outline" className="gap-1.5" onClick={() => jobs.refetch()} disabled={jobs.isFetching}>
            <RefreshCw className={cn("h-4 w-4", jobs.isFetching && "animate-spin")} />
            {L("Refresh", "تحديث")}
          </Button>
        }
      />
      {!can("export", "masked") && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-800">
          {L("Your role does not allow downloading files.", "صلاحيتك لا تسمح بتنزيل الملفات.")}
        </div>
      )}

      <div className="mb-4 flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white/70 p-3 lg:flex-row lg:items-center">
        <div className="relative lg:w-72">
          <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Reference, title or file…", "المرجع أو العنوان أو الملف…")} className="ps-9" />
        </div>
        <div className="flex flex-wrap gap-1">
          {(
            [
              ["", L("All", "الكل"), null],
              ["done", L("Ready", "جاهز"), CheckCircle2],
              ["running", L("Preparing", "قيد التجهيز"), Loader2],
              ["queued", L("Queued", "في الانتظار"), Clock],
              ["failed", L("Failed", "فشل"), AlertTriangle],
            ] as [string, string, React.ElementType | null][]
          ).map(([k, t, Icon]) => (
            <button
              key={k}
              onClick={() => setStatus(k)}
              className={cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm", status === k ? "bg-[#0f2744] font-medium text-white" : "text-slate-600 hover:bg-slate-100")}
            >
              {Icon && <Icon className="h-3.5 w-3.5" />}
              {t}
              <span className={cn("rounded-full px-1.5 text-[10px] tabular-nums", status === k ? "bg-white/20" : "bg-slate-100 text-slate-500")}>
                {k ? counts[k] ?? 0 : jobs.data?.length ?? 0}
              </span>
            </button>
          ))}
        </div>
        {isGm && (
          <label className="flex items-center gap-2 text-xs text-slate-600 lg:ms-auto">
            <Switch checked={all} onCheckedChange={setAll} />
            {L("All staff", "كل الموظفين")}
          </label>
        )}
      </div>

      {jobs.isLoading && <Loading />}
      {jobs.error && <ErrorBox error={jobs.error} />}
      {jobs.data && rows.length === 0 && (
        <Empty>{jobs.data.length === 0 ? L("Nothing prepared yet. Exports and reports you request appear here.", "لم يُجهَّز شيء بعد. تظهر هنا التصديرات والتقارير التي تطلبها.") : L("No file matches.", "لا يوجد ملف مطابق.")}</Empty>
      )}
      {rows.length > 0 && (
        <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] uppercase tracking-wide text-slate-500">
                <th className="px-4 py-2 text-start font-semibold">{L("File", "الملف")}</th>
                <th className="px-3 py-2 text-start font-semibold">{L("Type", "النوع")}</th>
                <th className="px-3 py-2 text-start font-semibold">{L("Status", "الحالة")}</th>
                <th className="px-3 py-2 text-end font-semibold">{L("Rows", "الصفوف")}</th>
                <th className="px-3 py-2 text-start font-semibold">{L("Requested", "تاريخ الطلب")}</th>
                {all && <th className="px-3 py-2 text-start font-semibold">{L("By", "بواسطة")}</th>}
                <th className="px-3 py-2" />
              </tr>
            </thead>
            <tbody>
              {rows.map((j) => {
                const fmt = String(j.params?.format ?? (j.file_name.split(".").pop() || "")).toLowerCase();
                const Icon = FORMAT_ICON[fmt] ?? FileText;
                const mine = j.requested_by === me?.user.email;
                const kind = KIND[j.kind];
                return (
                  <tr key={j.id} className="border-b border-slate-50 hover:bg-[#fbf7ea]">
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2.5">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-[#9a7a12]">
                          <Icon className="h-4 w-4" />
                        </div>
                        <div className="min-w-0">
                          <div className="truncate font-medium text-[#0b1f3a]">{j.title || j.file_name || j.ref}</div>
                          <div className="flex items-center gap-2 text-[11px] text-slate-400">
                            <span className="font-mono">{j.ref}</span>
                            {j.file_name && <span className="truncate" dir="ltr">{j.file_name}</span>}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-xs text-slate-600">{kind ? (lang === "ar" ? kind[1] : kind[0]) : j.kind}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex flex-col gap-1">
                        <StatusBadge value={j.status} label={jobStatus(j.status, L)} />
                        {j.status === "running" && (
                          <div className="h-1 w-24 overflow-hidden rounded-full bg-slate-100">
                            <div className="h-full rounded-full bg-[#c9a227] transition-all" style={{ width: `${Math.max(5, j.progress)}%` }} />
                          </div>
                        )}
                        {j.status === "failed" && j.error && <span className="max-w-xs text-[11px] text-rose-600">{j.error}</span>}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 text-end tabular-nums text-slate-600" dir="ltr">
                      {j.row_count === null ? "—" : fmtNumber(j.row_count)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2.5 text-xs tabular-nums text-slate-500">
                      {fmtDateTime(j.created_at)}
                      {j.finished_at && j.status === "done" && <div className="text-[10px] text-slate-400">{L("ready", "جاهز")} {fmtDateTime(j.finished_at)}</div>}
                    </td>
                    {all && (
                      <td className="px-3 py-2.5 text-xs text-slate-500" dir="ltr">
                        {j.requested_by || L("System", "النظام")}
                      </td>
                    )}
                    <td className="px-3 py-2.5 text-end">
                      {j.status === "done" && j.has_file && mine ? (
                        <Button size="sm" className="h-8 gap-1.5 bg-[#0f2744] hover:bg-[#163a63]" onClick={() => download(j)}>
                          <Download className="h-3.5 w-3.5" />
                          {L("Download", "تنزيل")}
                        </Button>
                      ) : j.status === "done" && j.has_file ? (
                        <span className="text-[11px] text-slate-400">{L("Requester only", "لمقدم الطلب فقط")}</span>
                      ) : j.status === "queued" || j.status === "running" ? (
                        <Loader2 className="ms-auto h-4 w-4 animate-spin text-[#c9a227]" />
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {jobs.data && jobs.data.length >= 200 && <p className="mt-2 text-[11px] text-slate-400">{L("Showing the latest 200 files.", "تُعرض أحدث 200 ملف.")}</p>}
    </div>
  );
}
