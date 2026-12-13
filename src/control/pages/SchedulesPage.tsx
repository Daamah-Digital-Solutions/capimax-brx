import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CalendarClock, Download, Loader2, Mail, Pencil, Plus, Send, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { capi, cdownload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { fmtDate, fmtDateTime, rangeArrow } from "../format";
import { Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import type { Job, Period } from "../types";
import { jobStatus, useTemplates } from "./reportParts";

interface Schedule {
  id: string;
  template: string;
  template_name: string;
  frequency: string;
  frequency_label: string;
  file_format: string;
  language?: "en" | "ar";
  recipients: string[];
  notify_users: { id: string; email: string; name: string }[];
  is_active: boolean;
  next_run_at: string;
  last_run_at: string | null;
  last_job: Job | null;
  next_period: Period;
  /** A report of current positions: it reads the position when it runs (the period does not apply). */
  as_of?: boolean;
  created_by: string | null;
  created_at: string;
}

/** Schedules run at 07:00 UTC — the platform's one clock, the same for every office. */
const RUN_AT = "07:00 UTC";

const FREQ: Record<string, [string, string, string, string]> = {
  daily: ["Daily", "يومي", `Every morning at ${RUN_AT}, for the previous day`, `كل صباح الساعة ${RUN_AT} عن اليوم السابق`],
  weekly: ["Weekly", "أسبوعي", `Mondays at ${RUN_AT}, for the previous week`, `أيام الإثنين الساعة ${RUN_AT} عن الأسبوع السابق`],
  monthly: ["Monthly", "شهري", `On the 1st at ${RUN_AT}, for the previous month`, `يوم 1 الساعة ${RUN_AT} عن الشهر السابق`],
  month_end: ["Month-end close", "إقفال نهاية الشهر", "On the 1st at 00:00 UTC, right as the month closes — positions read at month end", "يوم 1 الساعة 00:00 UTC فور إقفال الشهر — الأرصدة كما هي في نهاية الشهر"],
  quarterly: ["Quarterly", "ربع سنوي", `First day of the quarter at ${RUN_AT}, for the previous quarter`, `أول يوم في الربع الساعة ${RUN_AT} عن الربع السابق`],
};
const FORMATS: [string, string][] = [
  ["xlsx", "Excel"],
  ["csv", "CSV"],
  ["pdf", "PDF"],
];

function useSchedules() {
  return useQuery({ queryKey: ["control", "report-schedules"], queryFn: () => capi<Schedule[]>("/reports/schedules/") });
}

/** M13-S4 — scheduled reports: a template prepared automatically and sent to staff. */
export default function SchedulesPage() {
  const { L, can } = useControl();
  const [sp, setSp] = useSearchParams();
  const list = useSchedules();
  const qc = useQueryClient();
  const [edit, setEdit] = useState<Schedule | "new" | null>(null);
  const [del, setDel] = useState<Schedule | null>(null);
  const [busy, setBusy] = useState("");
  const preset = sp.get("template") || "";
  const canExport = can("export", "masked");

  // Arriving from a template's "Schedule" button opens the new-schedule form for it.
  useEffect(() => {
    if (preset && canExport) setEdit("new");
  }, [preset, canExport]);

  const refresh = () => qc.invalidateQueries({ queryKey: ["control", "report-schedules"] });
  const patch = async (s: Schedule, body: Record<string, unknown>) => {
    setBusy(s.id);
    try {
      await capi(`/reports/schedules/${s.id}/`, { method: "PATCH", body });
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const runNow = async (s: Schedule) => {
    setBusy(s.id);
    try {
      await capi(`/reports/schedules/${s.id}/run-now/`, { body: {} });
      qc.invalidateQueries({ queryKey: ["control", "jobs"] });
      refresh();
      toast.success(L("The report is being prepared and sent now.", "يجري تجهيز التقرير وإرساله الآن."), {
        description: L("The regular timetable does not change.", "الجدول المعتاد لا يتغير."),
      });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  return (
    <div>
      <PageHeader
        code="M13-S4"
        title={L("Scheduled reports", "التقارير المجدولة")}
        intro={L(
          "A saved template prepared automatically — daily, weekly, monthly or quarterly — for the last complete period, e-mailed to staff and announced in the Control Center. Files also appear in the downloads centre.",
          "قالب محفوظ يُجهَّز تلقائياً — يومياً أو أسبوعياً أو شهرياً أو ربع سنوياً — عن آخر فترة مكتملة، ويُرسل بالبريد للموظفين ويُعلَن عنه في مركز التحكم. وتظهر الملفات أيضاً في مركز التنزيلات.",
        )}
        actions={
          canExport && (
            <Button size="sm" className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setEdit("new")}>
              <Plus className="h-4 w-4" />
              {L("New schedule", "جدولة جديدة")}
            </Button>
          )
        }
      />
      {!canExport && (
        <div className="mb-4 rounded-xl border border-cc-amber-600/25 bg-cc-amber-100 px-4 py-2 text-xs text-cc-amber-600">
          {L("Your role cannot export files, so it cannot create or run schedules.", "صلاحيتك لا تسمح بتصدير الملفات، لذا لا يمكنها إنشاء الجداول أو تشغيلها.")}
        </div>
      )}

      {list.isLoading && <Loading />}
      {list.error && <ErrorBox error={list.error} />}
      {list.data?.length === 0 && (
        <Empty>
          {L("No scheduled reports yet. Save a report as a template, then schedule it here.", "لا توجد تقارير مجدولة بعد. احفظ تقريراً كقالب ثم جدوله من هنا.")}{" "}
          <Link to="/control/reports/templates" className="font-medium text-cc-green-700 underline">
            {L("Saved templates", "القوالب المحفوظة")}
          </Link>
        </Empty>
      )}
      <div className="grid gap-3 lg:grid-cols-2">
        {list.data?.map((s) => (
          <ScheduleCard
            key={s.id}
            s={s}
            busy={busy === s.id}
            canExport={canExport}
            onToggle={(v) => patch(s, { is_active: v })}
            onRun={() => runNow(s)}
            onEdit={() => setEdit(s)}
            onDelete={() => setDel(s)}
          />
        ))}
      </div>

      {edit && (
        <ScheduleDialog
          s={edit === "new" ? null : edit}
          presetTemplate={preset}
          onClose={() => {
            setEdit(null);
            if (preset) {
              const next = new URLSearchParams(sp);
              next.delete("template");
              setSp(next, { replace: true });
            }
          }}
          onSaved={refresh}
        />
      )}
      {del && <DeleteScheduleDialog s={del} onClose={() => setDel(null)} onDone={refresh} />}
    </div>
  );
}

function ScheduleCard({
  s,
  busy,
  canExport,
  onToggle,
  onRun,
  onEdit,
  onDelete,
}: {
  s: Schedule;
  busy: boolean;
  canExport: boolean;
  onToggle: (v: boolean) => void;
  onRun: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { L, lang } = useControl();
  const f = FREQ[s.frequency];
  const job = s.last_job;
  return (
    <section className={cn("rounded-2xl border bg-white p-4 shadow-sm transition", s.is_active ? "border-cc-mist-200" : "border-dashed border-cc-mist-300 opacity-75")}>
      <div className="flex items-start gap-3">
        <div className={cn("flex h-10 w-10 shrink-0 items-center justify-center rounded-xl", s.is_active ? "bg-gradient-to-br from-cc-ink-900 to-cc-ink-600 text-[#e9cf74]" : "bg-cc-mist-100 text-cc-mist-400")}>
          <CalendarClock className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate font-semibold text-cc-ink-900">{s.template_name}</h3>
            <span className="rounded-md bg-cc-green-500/10 px-1.5 py-0.5 text-[11px] font-medium text-cc-green-700">{f ? (lang === "ar" ? f[1] : f[0]) : s.frequency_label}</span>
            <span className="rounded-md bg-cc-mist-100 px-1.5 py-0.5 text-[10px] uppercase text-cc-mist-500">{s.file_format === "xlsx" ? "Excel" : s.file_format}</span>
            {s.language && <span className="rounded-md bg-cc-mist-100 px-1.5 py-0.5 text-[10px] text-cc-mist-500">{s.language === "ar" ? L("Arabic file", "ملف عربي") : L("English file", "ملف إنجليزي")}</span>}
          </div>
          {f && <div className="mt-0.5 text-xs text-cc-mist-500">{lang === "ar" ? f[3] : f[2]}</div>}
        </div>
        <Switch checked={s.is_active} disabled={busy} onCheckedChange={onToggle} title={s.is_active ? L("Active — click to pause", "نشط — اضغط للإيقاف") : L("Paused — click to resume", "متوقف — اضغط للاستئناف")} />
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
        <div>
          <dt className="text-[11px] text-cc-mist-400">{L("Next run", "التشغيل التالي")}</dt>
          <dd className="tabular-nums text-cc-mist-700">{s.is_active ? fmtDateTime(s.next_run_at) : L("Paused", "متوقف")}</dd>
        </div>
        <div>
          <dt className="text-[11px] text-cc-mist-400">{L("It will cover", "سيغطي")}</dt>
          <dd className="tabular-nums text-cc-mist-700">
            {s.as_of ? (
              L("The position when it runs", "الموقف وقت التشغيل")
            ) : (
              <>
                {fmtDate(s.next_period.from)} {rangeArrow()} {fmtDate(s.next_period.to)}
              </>
            )}
          </dd>
        </div>
        <div className="col-span-2">
          <dt className="text-[11px] text-cc-mist-400">{L("Sent to", "يُرسل إلى")}</dt>
          <dd className="mt-0.5 flex flex-wrap gap-1">
            {s.recipients.map((e) => (
              <span key={e} className="inline-flex items-center gap-1 rounded-full border border-cc-mist-200 px-2 py-0.5 text-[11px] text-cc-mist-600" dir="ltr">
                <Mail className="h-3 w-3 text-cc-mist-400" />
                {e}
              </span>
            ))}
            {s.notify_users.map((u) => (
              <span key={u.id} className="inline-flex items-center gap-1 rounded-full border border-cc-mist-200 bg-cc-mist-100 px-2 py-0.5 text-[11px] text-cc-ink-700" dir="ltr">
                <Bell className="h-3 w-3" />
                {u.email}
              </span>
            ))}
            {!s.recipients.length && !s.notify_users.length && <span className="text-cc-mist-400">{L("Only you — by e-mail and in the downloads centre", "أنت فقط — بالبريد وفي مركز التنزيلات")}</span>}
          </dd>
        </div>
        <div className="col-span-2">
          <dt className="text-[11px] text-cc-mist-400">{L("Last run", "آخر تشغيل")}</dt>
          <dd className="mt-0.5 flex flex-wrap items-center gap-2 text-cc-mist-700">
            {s.last_run_at ? <span className="tabular-nums">{fmtDateTime(s.last_run_at)}</span> : <span className="text-cc-mist-400">{L("Not run yet", "لم يُشغَّل بعد")}</span>}
            {job && <StatusBadge value={job.status} label={jobStatus(job.status, L)} />}
            {job?.has_file && job.status === "done" && (
              <button className="inline-flex items-center gap-1 text-cc-green-700 hover:underline" onClick={() => cdownload(`/jobs/${job.id}/download/`, job.file_name || "report").catch((e) => toast.error(errorMessage(e)))}>
                <Download className="h-3.5 w-3.5" />
                {L("Download", "تنزيل")}
              </button>
            )}
            {job?.status === "failed" && job.error && <span className="text-cc-red-600">{job.error}</span>}
          </dd>
        </div>
      </dl>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-cc-mist-100 pt-3 text-[11px] text-cc-mist-400">
        <span dir="ltr">{s.created_by}</span>
        <div className="flex items-center gap-1">
          {canExport && (
            <Button size="sm" variant="outline" className="h-8 gap-1" disabled={busy} onClick={onRun}>
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
              {L("Send now", "أرسل الآن")}
            </Button>
          )}
          <Button size="icon" variant="ghost" className="h-8 w-8" title={L("Edit", "تعديل")} onClick={onEdit}>
            <Pencil className="h-4 w-4" />
          </Button>
          <Button size="icon" variant="ghost" className="h-8 w-8 text-cc-red-600 hover:bg-cc-red-100" title={L("Delete", "حذف")} onClick={onDelete}>
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </section>
  );
}

function ScheduleDialog({ s, presetTemplate, onClose, onSaved }: { s: Schedule | null; presetTemplate: string; onClose: () => void; onSaved: () => void }) {
  const { L, lang, me } = useControl();
  const templates = useTemplates();
  const staff = useQuery({ queryKey: ["control", "staff-directory"], queryFn: () => capi<{ id: string; email: string }[]>("/staff/directory/"), staleTime: 5 * 60_000 });
  const [template, setTemplate] = useState(s?.template ?? presetTemplate);
  const [frequency, setFrequency] = useState(s?.frequency ?? "monthly");
  const [format, setFormat] = useState(s?.file_format ?? "xlsx");
  const [language, setLanguage] = useState<"en" | "ar">(s?.language ?? lang);
  const [recipients, setRecipients] = useState<string[]>(s?.recipients ?? (me?.user.email ? [me.user.email.toLowerCase()] : []));
  const [notify, setNotify] = useState<string[]>(s?.notify_users.map((u) => u.id) ?? []);
  const [active, setActive] = useState(s?.is_active ?? true);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    try {
      const body = { template, frequency, file_format: format, language, recipients, notify_users: notify, is_active: active };
      if (s) await capi(`/reports/schedules/${s.id}/`, { method: "PATCH", body });
      else await capi("/reports/schedules/", { body });
      toast.success(s ? L("Schedule updated.", "تم تحديث الجدولة.") : L("Report scheduled.", "تمت جدولة التقرير."));
      onSaved();
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const staffList = staff.data ?? [];
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{s ? L("Edit schedule", "تعديل الجدولة") : L("Schedule a report", "جدولة تقرير")}</DialogTitle>
          <DialogDescription>{L("Each run covers the last complete period — a report of current positions reads the position when it runs. When it runs (UTC) is shown under How often.", "كل تشغيل يغطي آخر فترة مكتملة — وتقرير الأرصدة الحالية يقرأ الموقف وقت التشغيل. موعد التشغيل (بتوقيت UTC) يظهر تحت «التكرار».")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Field label={L("Template", "القالب")}>
            <Select value={template || undefined} onValueChange={setTemplate}>
              <SelectTrigger>
                <SelectValue placeholder={templates.isLoading ? L("Loading…", "جارٍ التحميل…") : L("Choose a saved template…", "اختر قالباً محفوظاً…")} />
              </SelectTrigger>
              <SelectContent className="max-h-80">
                {(templates.data ?? []).map((t) => (
                  <SelectItem key={t.id} value={t.id}>
                    {t.name}
                    {t.library_code ? ` · ${t.library_code}` : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {templates.data?.length === 0 && (
              <span className="mt-1 block text-[11px] text-cc-amber-600">{L("Save a report as a template first.", "احفظ تقريراً كقالب أولاً.")}</span>
            )}
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={L("How often", "التكرار")} hint={FREQ[frequency] ? (lang === "ar" ? FREQ[frequency][3] : FREQ[frequency][2]) : undefined}>
              <Select value={frequency} onValueChange={setFrequency}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {Object.entries(FREQ).map(([k, f]) => (
                    <SelectItem key={k} value={k}>
                      {lang === "ar" ? f[1] : f[0]}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label={L("File", "الملف")}>
              <div className="flex overflow-hidden rounded-md border border-cc-mist-200">
                {FORMATS.map(([k, t]) => (
                  <button key={k} type="button" onClick={() => setFormat(k)} className={cn("flex-1 py-2 text-xs", format === k ? "bg-cc-ink-900 font-medium text-white" : "text-cc-mist-600 hover:bg-cc-mist-50")}>
                    {t}
                  </button>
                ))}
              </div>
              <div className="mt-2 flex overflow-hidden rounded-md border border-cc-mist-200">
                {([["ar", "العربية"], ["en", "English"]] as const).map(([k, t]) => (
                  <button key={k} type="button" onClick={() => setLanguage(k)} className={cn("flex-1 py-1.5 text-xs", language === k ? "bg-cc-ink-900 font-medium text-white" : "text-cc-mist-600 hover:bg-cc-mist-50")}>
                    {t}
                  </button>
                ))}
              </div>
            </Field>
          </div>
          <StaffPicker
            label={L("E-mail the file to", "إرسال الملف بالبريد إلى")}
            icon={Mail}
            options={staffList.map((u) => ({ value: u.email.toLowerCase(), label: u.email }))}
            value={recipients}
            onChange={setRecipients}
            hint={L("Staff only — files are never e-mailed outside the team.", "للموظفين فقط — لا تُرسل الملفات خارج الفريق.")}
          />
          <StaffPicker
            label={L("Notify in the Control Center", "تنبيه داخل مركز التحكم")}
            icon={Bell}
            options={staffList.map((u) => ({ value: u.id, label: u.email }))}
            value={notify}
            onChange={setNotify}
          />
          <label className="flex items-center justify-between rounded-lg border px-3 py-2 text-sm">
            {L("Active", "نشط")}
            <Switch checked={active} onCheckedChange={setActive} />
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" disabled={busy || !template} onClick={save}>
            {busy && <Loader2 className="me-1.5 h-4 w-4 animate-spin" />}
            {s ? L("Save", "حفظ") : L("Schedule", "جدولة")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function StaffPicker({
  label,
  icon: Icon,
  options,
  value,
  onChange,
  hint,
}: {
  label: string;
  icon: React.ElementType;
  options: { value: string; label: string }[];
  value: string[];
  onChange: (v: string[]) => void;
  hint?: string;
}) {
  const { L } = useControl();
  const rest = options.filter((o) => !value.includes(o.value));
  const name = (v: string) => options.find((o) => o.value === v)?.label ?? v;
  return (
    <div>
      <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-cc-mist-600">
        <Icon className="h-3.5 w-3.5 text-cc-mist-400" />
        {label}
      </div>
      <div className="flex min-h-[2.5rem] flex-wrap items-center gap-1 rounded-md border border-cc-mist-200 p-1.5">
        {value.map((v) => (
          <span key={v} className="inline-flex items-center gap-1 rounded-full bg-cc-green-50 px-2 py-0.5 text-[11px] text-cc-ink-900" dir="ltr">
            {name(v)}
            <button type="button" onClick={() => onChange(value.filter((x) => x !== v))} className="text-cc-mist-400 hover:text-cc-red-600">
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
        {rest.length > 0 && (
          <Select value="" onValueChange={(v) => onChange([...value, v])}>
            <SelectTrigger className="h-7 w-auto min-w-[8rem] border-dashed text-[11px]">
              <SelectValue placeholder={L("+ Add staff member", "+ إضافة موظف")} />
            </SelectTrigger>
            <SelectContent className="max-h-72">
              {rest.map((o) => (
                <SelectItem key={o.value} value={o.value}>
                  {o.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>
      {hint && <div className="mt-1 text-[11px] text-cc-mist-400">{hint}</div>}
    </div>
  );
}

function DeleteScheduleDialog({ s, onClose, onDone }: { s: Schedule; onClose: () => void; onDone: () => void }) {
  const { L } = useControl();
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{L("Delete this schedule?", "حذف هذه الجدولة؟")}</DialogTitle>
          <DialogDescription>
            {L(
              `“${s.template_name}” will no longer be prepared automatically. The template and files already prepared are kept.`,
              `لن يُجهَّز «${s.template_name}» تلقائياً بعد الآن. يبقى القالب والملفات المجهزة سابقاً.`,
            )}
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
                await capi(`/reports/schedules/${s.id}/`, { method: "DELETE" });
                toast.success(L("Schedule deleted.", "تم حذف الجدولة."));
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
