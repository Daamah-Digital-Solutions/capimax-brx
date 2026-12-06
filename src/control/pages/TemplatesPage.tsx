import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, CalendarClock, Layers, Loader2, Pencil, Play, Search, Share2, Trash2, UserRound, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { fmtDateTime } from "../format";
import { Empty, ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import type { Period } from "../types";
import { ApproveButton, ExportButtons, ReportResult, useTemplates, type RunResult, type TemplateRow } from "./reportParts";

/** M13-S3 — saved templates: run, export, approve, edit, schedule or delete. */
export default function TemplatesPage() {
  const { L, me } = useControl();
  const list = useTemplates();
  const [q, setQ] = useState("");
  const [scope, setScope] = useState<"all" | "mine" | "shared">("all");
  const [openId, setOpenId] = useState("");
  const [del, setDel] = useState<TemplateRow | null>(null);
  const isGm = me?.grant.role === "general_manager";

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (list.data ?? []).filter(
      (t) =>
        (scope === "all" || (scope === "mine" ? t.mine : !t.mine)) &&
        (!needle || [t.name, t.description, t.library_code, t.dataset_en, t.dataset_ar, t.owner].some((x) => (x || "").toLowerCase().includes(needle))),
    );
  }, [list.data, q, scope]);
  const open = list.data?.find((t) => t.id === openId);

  return (
    <div>
      <PageHeader
        code="M13-S3"
        title={L("Saved templates", "القوالب المحفوظة")}
        intro={L(
          "Reports saved with their settings — library reports (with their investor, property, provider or broker) and custom reports from the builder. Run one for any period, export it, approve it or schedule it.",
          "تقارير محفوظة بإعداداتها — تقارير المكتبة (بالمستثمر أو العقار أو المزود أو الوسيط) والتقارير المخصصة من المنشئ. شغّل أياً منها لأي فترة، أو صدّره، أو اعتمده، أو جدوله.",
        )}
        actions={
          <Link to="/control/reports/builder" className="inline-flex items-center gap-1.5 rounded-lg bg-[#0f2744] px-3 py-2 text-sm font-medium text-white hover:bg-[#163a63]">
            <Layers className="h-4 w-4" />
            {L("New custom report", "تقرير مخصص جديد")}
          </Link>
        }
      />

      <div className="mb-4 flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white/70 p-3 sm:flex-row sm:items-center">
        <div className="relative sm:w-72">
          <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Search templates…", "ابحث في القوالب…")} className="ps-9" />
        </div>
        <div className="flex gap-1">
          {(
            [
              ["all", L("All", "الكل")],
              ["mine", L("Mine", "قوالبي")],
              ["shared", L("Shared with me", "مشتركة معي")],
            ] as [typeof scope, string][]
          ).map(([k, t]) => (
            <button key={k} onClick={() => setScope(k)} className={cn("rounded-lg px-3 py-1.5 text-sm", scope === k ? "bg-[#0f2744] font-medium text-white" : "text-slate-600 hover:bg-slate-100")}>
              {t}
            </button>
          ))}
        </div>
      </div>

      {list.isLoading && <Loading />}
      {list.error && <ErrorBox error={list.error} />}
      {list.data && rows.length === 0 && (
        <Empty>
          {list.data.length === 0
            ? L("No templates yet. Save a library report or a custom report as a template to find it here.", "لا توجد قوالب بعد. احفظ تقريراً من المكتبة أو تقريراً مخصصاً كقالب ليظهر هنا.")
            : L("No template matches.", "لا يوجد قالب مطابق.")}
        </Empty>
      )}
      {rows.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] uppercase tracking-wide text-slate-500">
                <th className="px-4 py-2 text-start font-semibold">{L("Template", "القالب")}</th>
                <th className="px-3 py-2 text-start font-semibold">{L("Based on", "مبني على")}</th>
                <th className="hidden px-3 py-2 text-start font-semibold lg:table-cell">{L("Owner", "المالك")}</th>
                <th className="hidden px-3 py-2 text-start font-semibold md:table-cell">{L("Updated", "آخر تحديث")}</th>
                <th className="px-3 py-2 text-end font-semibold">{L("Actions", "الإجراءات")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <TemplateLine key={t.id} t={t} active={t.id === openId} canEdit={t.mine || isGm} onOpen={() => setOpenId(t.id === openId ? "" : t.id)} onDelete={() => setDel(t)} />
              ))}
            </tbody>
          </table>
        </div>
      )}

      {open && <TemplateRunPanel key={open.id} t={open} onClose={() => setOpenId("")} />}
      {del && <DeleteDialog t={del} onClose={() => setDel(null)} onDone={() => openId === del.id && setOpenId("")} />}
    </div>
  );
}

function TemplateLine({ t, active, canEdit, onOpen, onDelete }: { t: TemplateRow; active: boolean; canEdit: boolean; onOpen: () => void; onDelete: () => void }) {
  const { L, lang } = useControl();
  const navigate = useNavigate();
  const editTo = t.library_code
    ? `/control/reports/run/${t.library_code}${t.config.subject_id ? `?subject=${t.config.subject_id}` : ""}`
    : `/control/reports/builder?template=${t.id}`;
  return (
    <tr className={cn("border-b border-slate-50 transition", active ? "bg-[#fbf7ea]" : "hover:bg-slate-50/60")}>
      <td className="px-4 py-3">
        <button onClick={onOpen} className="text-start">
          <div className="flex items-center gap-2 font-medium text-[#0b1f3a] hover:text-[#1d4f91]">
            {t.name}
            {t.is_shared && <Share2 className="h-3 w-3 text-slate-400" aria-label={L("Shared", "مشترك")} />}
            {t.schedules > 0 && (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-50 px-1.5 text-[10px] text-emerald-700">
                <CalendarClock className="h-3 w-3" />
                {t.schedules}
              </span>
            )}
          </div>
          {t.description && <div className="mt-0.5 line-clamp-1 text-xs text-slate-500">{t.description}</div>}
        </button>
      </td>
      <td className="px-3 py-3 text-xs">
        {t.library ? (
          <span className="inline-flex items-center gap-1.5">
            <BookOpen className="h-3.5 w-3.5 text-[#9a7a12]" />
            <span className="font-mono text-[11px] text-[#9a7a12]">{t.library_code}</span>
            <span className="text-slate-600">{lang === "ar" ? t.library.ar : t.library.en}</span>
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-slate-600">
            <Layers className="h-3.5 w-3.5 text-sky-600" />
            {L("Custom", "مخصص")} · {lang === "ar" ? t.dataset_ar : t.dataset_en}
          </span>
        )}
      </td>
      <td className="hidden px-3 py-3 text-xs text-slate-500 lg:table-cell" dir="ltr">
        {t.mine ? <span className="text-[#9a7a12]">{L("You", "أنت")}</span> : t.owner}
      </td>
      <td className="hidden whitespace-nowrap px-3 py-3 text-xs tabular-nums text-slate-500 md:table-cell">{fmtDateTime(t.updated_at)}</td>
      <td className="px-3 py-3">
        <div className="flex items-center justify-end gap-1">
          <Button size="sm" variant={active ? "default" : "outline"} className={cn("h-8 gap-1", active && "bg-[#0f2744] hover:bg-[#163a63]")} onClick={onOpen}>
            <Play className="h-3.5 w-3.5" />
            {L("Run", "تشغيل")}
          </Button>
          <Button size="icon" variant="ghost" className="h-8 w-8" title={L("Schedule", "جدولة")} onClick={() => navigate(`/control/reports/schedules?template=${t.id}`)}>
            <CalendarClock className="h-4 w-4" />
          </Button>
          {canEdit && (
            <Button size="icon" variant="ghost" className="h-8 w-8" title={t.library_code ? L("Open the report", "فتح التقرير") : L("Edit", "تعديل")} onClick={() => navigate(editTo)}>
              <Pencil className="h-4 w-4" />
            </Button>
          )}
          {canEdit && (
            <Button size="icon" variant="ghost" className="h-8 w-8 text-rose-600 hover:bg-rose-50 hover:text-rose-700" title={L("Delete", "حذف")} onClick={onDelete}>
              <Trash2 className="h-4 w-4" />
            </Button>
          )}
        </div>
      </td>
    </tr>
  );
}

function TemplateRunPanel({ t, onClose }: { t: TemplateRow; onClose: () => void }) {
  const { L, lang } = useControl();
  const usesPeriod = t.library ? t.library.uses_period : true;
  const saved = t.config.period as Period | undefined;
  const [preset, setPreset] = useState<Preset>(saved ? "custom" : t.library?.subject ? "all" : "mtd");
  const [period, setPeriod] = useState<Period>(saved ?? presetPeriod(t.library?.subject ? "all" : "mtd"));
  const [page, setPage] = useState(1);
  const body = { period: usesPeriod ? period : undefined };
  const run = useQuery({
    queryKey: ["control", "template-run", t.id, body, page],
    queryFn: () => capi<RunResult>(`/reports/templates/${t.id}/run/`, { body: { ...body, page, page_size: 50 } }),
    placeholderData: keepPreviousData,
  });
  return (
    <section className="mt-5 rounded-2xl border-2 border-[#c9a227]/40 bg-gradient-to-b from-[#fffdf5] to-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="text-[11px] font-semibold uppercase tracking-wide text-[#9a7a12]">{L("Running template", "تشغيل القالب")}</div>
          <h2 className="text-lg font-semibold text-[#0b1f3a]">{t.name}</h2>
          {run.data?.subject && (
            <div className="mt-0.5 inline-flex items-center gap-1 text-xs text-slate-500">
              <UserRound className="h-3.5 w-3.5" />
              {run.data.subject.label}
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ExportButtons path={`/reports/templates/${t.id}/export/`} body={body} />
          <ApproveButton disabled={!run.data} body={{ template: t.id, period: body.period, title: t.name }} />
          <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onClose} title={L("Close", "إغلاق")}>
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>
      {usesPeriod && (
        <div className="mb-3 rounded-xl border border-slate-200 bg-white p-3">
          <PeriodPicker
            preset={preset}
            period={period}
            onChange={(a, b) => {
              setPreset(a);
              setPeriod(b);
              setPage(1);
            }}
          />
        </div>
      )}
      {run.isLoading && <Loading label={L("Preparing the report…", "جارٍ تجهيز التقرير…")} />}
      {run.error && <ErrorBox error={run.error} />}
      {run.data && (
        <div className={cn("transition-opacity", run.isFetching && "opacity-60")}>
          {run.data.report.code && (
            <div className="mb-2 text-xs text-slate-500">
              <span className="font-mono text-[#9a7a12]">{run.data.report.code}</span> · {lang === "ar" ? run.data.report.ar : run.data.report.en}
            </div>
          )}
          <ReportResult data={run.data} page={page} onPage={setPage} />
        </div>
      )}
    </section>
  );
}

function DeleteDialog({ t, onClose, onDone }: { t: TemplateRow; onClose: () => void; onDone: () => void }) {
  const { L } = useControl();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{L("Delete this template?", "حذف هذا القالب؟")}</DialogTitle>
          <DialogDescription>
            <span className="font-medium text-slate-800">{t.name}</span>
            {" — "}
            {t.schedules > 0
              ? L(`its ${t.schedules} schedule(s) will stop and be deleted too. This cannot be undone.`, `ستتوقف جداولها (${t.schedules}) وتُحذف أيضاً. لا يمكن التراجع عن ذلك.`)
              : L("This cannot be undone. Files already prepared stay in the downloads centre.", "لا يمكن التراجع عن ذلك. الملفات المجهزة سابقاً تبقى في مركز التنزيلات.")}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button
            variant="destructive"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await capi(`/reports/templates/${t.id}/`, { method: "DELETE" });
                qc.invalidateQueries({ queryKey: ["control", "report-templates"] });
                qc.invalidateQueries({ queryKey: ["control", "report-schedules"] });
                toast.success(L("Template deleted.", "تم حذف القالب."));
                onDone();
                onClose();
              } catch (e) {
                toast.error(errorMessage(e));
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy && <Loader2 className="me-1.5 h-4 w-4 animate-spin" />}
            {L("Delete", "حذف")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
