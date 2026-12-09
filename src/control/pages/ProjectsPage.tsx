import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, CalendarClock, LayoutGrid, Loader2, MapPin, Pencil, Plus, Table2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { recordPath } from "../drill";
import { fmtDate, fmtMoney, fmtNumber, toNum, decimalInput } from "../format";
import { DataTable, useDatasetMeta } from "../components/DataTable";
import { Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import type { QueryResult } from "../types";

export interface ControlProject {
  id: string;
  name: string;
  name_ar: string;
  country: string;
  city: string;
  status: string;
  status_label: string;
  total_value_usd: string | null;
  start_date: string | null;
  expected_completion: string | null;
  completion_percent: number;
  notes: string;
  is_test: boolean;
  developer: string | null;
  developer_brand: string | null;
  properties: { id: string; slug: string; name: string; name_ar?: string }[];
}

const STATUSES: [string, string, string][] = [
  ["planning", "Planning", "التخطيط"],
  ["under_construction", "Under construction", "قيد الإنشاء"],
  ["completed", "Completed", "مكتمل"],
  ["operating", "Operating", "قيد التشغيل"],
];

export function useProjects() {
  return useQuery({
    queryKey: ["control", "projects"],
    queryFn: () => capi<ControlProject[]>("/projects/"),
  });
}

/** A developer by its company name — or, with none on record, its contact name, then its reference. */
const devLabel = (r: Record<string, unknown>) => String(r.company || r.contact || r.ref || "");

function useDevelopers() {
  return useQuery({
    queryKey: ["control", "developer-names"],
    queryFn: () => capi<QueryResult>("/datasets/developers/query/", { body: { page_size: 500, include_test: true, columns: ["ref", "company", "contact"], sort: "company" } }),
    staleTime: 5 * 60_000,
  });
}

/** M05-S3 — projects: each development with its developer, status, value, progress and the properties offered from it. */
export default function ProjectsPage() {
  const { L, can, lang } = useControl();
  const navigate = useNavigate();
  const projects = useProjects();
  const devs = useDevelopers();
  const meta = useDatasetMeta("projects");
  const editable = can("edit", "full");
  const [view, setView] = useState<"cards" | "table">("cards");
  const [status, setStatus] = useState<string>("");
  const [editing, setEditing] = useState<ControlProject | "new" | null>(null);

  const devName = useMemo(() => {
    const m = new Map<string, string>();
    for (const r of devs.data?.rows ?? []) m.set(r._id, devLabel(r));
    return m;
  }, [devs.data]);
  const statusLabel = (p: ControlProject) => {
    const ch = meta.data?.columns.find((c) => c.key === "status")?.choices?.[p.status];
    return ch ? (lang === "ar" ? ch[1] : ch[0]) : p.status_label;
  };

  const list = useMemo(() => projects.data ?? [], [projects.data]);
  const shown = status ? list.filter((p) => p.status === status) : list;
  const totals = useMemo(() => {
    const by: Record<string, number> = {};
    let value = 0;
    let props = 0;
    for (const p of list) {
      by[p.status] = (by[p.status] ?? 0) + 1;
      value += toNum(p.total_value_usd) ?? 0;
      props += p.properties.length;
    }
    return { by, value, props };
  }, [list]);

  return (
    <div>
      <PageHeader
        code="M05-S3"
        title={L("Projects", "المشاريع")}
        intro={L(
          "Every development the platform offers units from: its developer, stage, value and progress, and the properties listed from it. A property is attached to its project from the property's own profile.",
          "كل مشروع تطرح المنصة وحدات منه: مطوره ومرحلته وقيمته ونسبة إنجازه والعقارات المطروحة منه. يُربط العقار بمشروعه من ملف العقار نفسه.",
        )}
        actions={
          <>
            <div className="flex rounded-lg border border-cc-mist-200 bg-white p-0.5">
              {(
                [
                  ["cards", LayoutGrid, L("Cards", "بطاقات")],
                  ["table", Table2, L("Table", "جدول")],
                ] as const
              ).map(([k, Icon, t]) => (
                <button
                  key={k}
                  title={t}
                  onClick={() => setView(k)}
                  className={cn("rounded-md px-2 py-1", view === k ? "bg-cc-ink-900 text-white" : "text-cc-mist-500 hover:bg-cc-mist-50")}
                >
                  <Icon className="h-4 w-4" />
                </button>
              ))}
            </div>
            {editable && (
              <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setEditing("new")}>
                <Plus className="h-4 w-4" />
                {L("New project", "مشروع جديد")}
              </Button>
            )}
          </>
        }
      />

      {view === "table" ? (
        <DataTable dataset="projects" title="" />
      ) : projects.isLoading ? (
        <Loading />
      ) : projects.error ? (
        <ErrorBox error={projects.error} />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <button
              onClick={() => setStatus("")}
              className={cn("rounded-full border px-3 py-1 text-xs", !status ? "border-cc-ink-900 bg-cc-ink-900 text-white" : "border-cc-mist-200 bg-white text-cc-mist-600 hover:bg-cc-mist-50")}
            >
              {L("All", "الكل")} <span className="tabular-nums opacity-70">{fmtNumber(list.length)}</span>
            </button>
            {STATUSES.map(([k, en, ar]) => (
              <button
                key={k}
                onClick={() => setStatus(k)}
                className={cn("rounded-full border px-3 py-1 text-xs", status === k ? "border-cc-ink-900 bg-cc-ink-900 text-white" : "border-cc-mist-200 bg-white text-cc-mist-600 hover:bg-cc-mist-50")}
              >
                {L(en, ar)} <span className="tabular-nums opacity-70">{fmtNumber(totals.by[k] ?? 0)}</span>
              </button>
            ))}
            <span className="ms-auto text-xs text-cc-mist-500">
              {L("Total project value", "إجمالي قيمة المشاريع")}{" "}
              <b className="tabular-nums text-cc-ink-900" dir="ltr">{fmtMoney(totals.value, true)}</b> · {fmtNumber(totals.props)} {L("properties", "عقار")}
            </span>
          </div>

          {shown.length === 0 ? (
            <Empty>
              {list.length === 0
                ? L("No projects yet. Create one, then attach its properties from each property's profile.", "لا توجد مشاريع بعد. أنشئ مشروعاً ثم اربط عقاراته من ملف كل عقار.")
                : L("No projects at this stage.", "لا توجد مشاريع في هذه المرحلة.")}
            </Empty>
          ) : (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {shown.map((p) => {
                const name = lang === "ar" && p.name_ar ? p.name_ar : p.name;
                const dev = p.developer ? devName.get(p.developer) : null;
                return (
                  <div
                    key={p.id}
                    role="link"
                    tabIndex={0}
                    onClick={() => navigate(recordPath("project", p.id))}
                    onKeyDown={(e) => e.key === "Enter" && navigate(recordPath("project", p.id))}
                    className="group flex cursor-pointer flex-col cc-card p-4 shadow-sm transition hover:border-cc-green-500 hover:shadow-md"
                  >
                    <div className="mb-2 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="truncate font-semibold text-cc-ink-900 group-hover:text-cc-ink-800">{name}</h3>
                        <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-cc-mist-500">
                          {(p.city || p.country) && (
                            <span className="inline-flex items-center gap-1">
                              <MapPin className="h-3 w-3" />
                              {[p.city, p.country].filter(Boolean).join(", ")}
                            </span>
                          )}
                          <span className="inline-flex items-center gap-1">
                            <Building2 className="h-3 w-3" />
                            {p.developer ? dev ?? L("Developer account", "حساب المطور") : L("No developer linked", "لا يوجد مطور مرتبط")}
                          </span>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1">
                        {p.is_test && <span className="rounded bg-cc-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-cc-amber-600">{L("Test", "تجريبي")}</span>}
                        <StatusBadge value={p.status} label={statusLabel(p)} />
                      </div>
                    </div>

                    <div className="mb-3 grid grid-cols-2 gap-2">
                      <div className="rounded-lg bg-cc-mist-50 px-2.5 py-1.5">
                        <div className="text-[10px] text-cc-mist-500">{L("Project value", "قيمة المشروع")}</div>
                        <div className="font-semibold tabular-nums text-cc-ink-900" dir="ltr">{p.total_value_usd !== null ? fmtMoney(p.total_value_usd) : "—"}</div>
                      </div>
                      <div className="rounded-lg bg-cc-mist-50 px-2.5 py-1.5">
                        <div className="text-[10px] text-cc-mist-500">{L("Expected completion", "الإنجاز المتوقع")}</div>
                        <div className="flex items-center gap-1 font-semibold text-cc-ink-900">
                          <CalendarClock className="h-3.5 w-3.5 text-cc-mist-400" />
                          {p.expected_completion ? fmtDate(p.expected_completion) : "—"}
                        </div>
                      </div>
                    </div>

                    <div className="mb-3">
                      <div className="mb-1 flex justify-between text-[11px] text-cc-mist-500">
                        <span>{L("Progress", "نسبة الإنجاز")}</span>
                        <span className="tabular-nums font-medium text-cc-mist-700" dir="ltr">{p.completion_percent}%</span>
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-cc-mist-100">
                        <div
                          className={cn("h-full rounded-full", p.completion_percent >= 100 ? "bg-cc-green-500" : "bg-cc-green-500")}
                          style={{ width: `${Math.min(100, Math.max(0, p.completion_percent))}%` }}
                        />
                      </div>
                    </div>

                    <div className="mt-auto">
                      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-cc-mist-400">
                        {L("Properties", "العقارات")} · {fmtNumber(p.properties.length)}
                      </div>
                      {p.properties.length === 0 ? (
                        <p className="text-[11px] text-cc-mist-400">{L("None attached yet.", "لم يُربط أي عقار بعد.")}</p>
                      ) : (
                        <div className="flex flex-wrap gap-1">
                          {p.properties.slice(0, 6).map((x) => (
                            <Link
                              key={x.id}
                              to={recordPath("property", x.id)}
                              onClick={(e) => e.stopPropagation()}
                              className="max-w-[12rem] truncate rounded-md border border-cc-mist-200 bg-white px-1.5 py-0.5 text-[11px] text-cc-green-700 hover:border-cc-green-500"
                            >
                              {(lang === "ar" && x.name_ar) || x.name}
                            </Link>
                          ))}
                          {p.properties.length > 6 && <span className="px-1 text-[11px] text-cc-mist-400">+{p.properties.length - 6}</span>}
                        </div>
                      )}
                    </div>

                    {editable && (
                      <div className="mt-3 flex justify-end border-t border-cc-mist-100 pt-2">
                        <Button
                          size="sm"
                          variant="ghost"
                          className="h-7 gap-1 px-2 text-xs text-cc-mist-600"
                          onClick={(e) => {
                            e.stopPropagation();
                            setEditing(p);
                          }}
                        >
                          <Pencil className="h-3 w-3" />
                          {L("Edit", "تعديل")}
                        </Button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}

      {editing && <ProjectDialog project={editing === "new" ? null : editing} developers={devs.data?.rows.map((r) => ({ id: r._id, name: devLabel(r) })) ?? []} onClose={() => setEditing(null)} />}
    </div>
  );
}

function ProjectDialog({ project, developers, onClose }: { project: ControlProject | null; developers: { id: string; name: string }[]; onClose: () => void }) {
  const { L } = useControl();
  const qc = useQueryClient();
  const [f, setF] = useState({
    name: project?.name ?? "",
    name_ar: project?.name_ar ?? "",
    country: project?.country ?? "",
    city: project?.city ?? "",
    status: project?.status ?? "planning",
    total_value_usd: project?.total_value_usd ?? "",
    start_date: project?.start_date ?? "",
    expected_completion: project?.expected_completion ?? "",
    completion_percent: String(project?.completion_percent ?? 0),
    developer: project?.developer ?? "",
    notes: project?.notes ?? "",
    is_test: project?.is_test ?? false,
  });
  const [busy, setBusy] = useState<"" | "save" | "delete">("");
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((s) => ({ ...s, [k]: v }));
  const pct = Number(f.completion_percent);
  const valid = f.name.trim() !== "" && Number.isInteger(pct) && pct >= 0 && pct <= 100 && (f.total_value_usd === "" || Number(f.total_value_usd) >= 0);

  const save = async () => {
    setBusy("save");
    try {
      const body = {
        ...f,
        total_value_usd: f.total_value_usd === "" ? null : f.total_value_usd,
        start_date: f.start_date || null,
        expected_completion: f.expected_completion || null,
        completion_percent: pct,
        developer: f.developer || null,
      };
      if (project) await capi(`/projects/${project.id}/`, { method: "PATCH", body });
      else await capi("/projects/", { body });
      toast.success(project ? L("Project updated", "حُدّث المشروع") : L("Project created", "أُنشئ المشروع"));
      qc.invalidateQueries({ queryKey: ["control", "projects"] });
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const remove = async () => {
    if (!project) return;
    if (!window.confirm(L(`Delete the project "${project.name}"? This cannot be undone.`, `حذف المشروع "${project.name}"؟ لا يمكن التراجع عن ذلك.`))) return;
    setBusy("delete");
    try {
      await capi(`/projects/${project.id}/`, { method: "DELETE" });
      toast.success(L("Project deleted", "حُذف المشروع"));
      qc.invalidateQueries({ queryKey: ["control", "projects"] });
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{project ? L("Edit project", "تعديل المشروع") : L("New project", "مشروع جديد")}</DialogTitle>
          <DialogDescription>{L("Every change is recorded in the audit trail.", "كل تغيير يُسجَّل في سجل التدقيق.")}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={L("Name (English)", "الاسم (بالإنجليزية)")}>
            <Input value={f.name} onChange={(e) => set("name", e.target.value)} maxLength={160} dir="ltr" />
          </Field>
          <Field label={L("Name (Arabic)", "الاسم (بالعربية)")}>
            <Input value={f.name_ar} onChange={(e) => set("name_ar", e.target.value)} maxLength={160} dir="rtl" />
          </Field>
          <Field label={L("Country", "الدولة")}>
            <Input value={f.country} onChange={(e) => set("country", e.target.value)} maxLength={80} />
          </Field>
          <Field label={L("City", "المدينة")}>
            <Input value={f.city} onChange={(e) => set("city", e.target.value)} maxLength={80} />
          </Field>
          <Field label={L("Stage", "المرحلة")}>
            <Select value={f.status} onValueChange={(v) => set("status", v)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {STATUSES.map(([k, en, ar]) => (
                  <SelectItem key={k} value={k}>
                    {L(en, ar)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label={L("Developer account", "حساب المطور")}>
            <Select value={f.developer || "_none"} onValueChange={(v) => set("developer", v === "_none" ? "" : v)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="_none">{L("— None —", "— بدون —")}</SelectItem>
                {developers.map((d) => (
                  <SelectItem key={d.id} value={d.id}>
                    {d.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label={L("Project value (USD)", "قيمة المشروع (دولار)")}>
            <Input value={f.total_value_usd} onChange={(e) => set("total_value_usd", decimalInput(e.target.value))} inputMode="decimal" dir="ltr" />
          </Field>
          <Field label={L("Completion %", "نسبة الإنجاز %")}>
            <Input type="number" min={0} max={100} step={1} value={f.completion_percent} onChange={(e) => set("completion_percent", e.target.value)} dir="ltr" />
          </Field>
          <Field label={L("Start date", "تاريخ البدء")}>
            <Input type="date" value={f.start_date} onChange={(e) => set("start_date", e.target.value)} dir="ltr" />
          </Field>
          <Field label={L("Expected completion", "الإنجاز المتوقع")}>
            <Input type="date" value={f.expected_completion} onChange={(e) => set("expected_completion", e.target.value)} dir="ltr" />
          </Field>
          <div className="sm:col-span-2">
            <Field label={L("Notes", "ملاحظات")}>
              <Textarea value={f.notes} onChange={(e) => set("notes", e.target.value)} maxLength={4000} rows={3} />
            </Field>
          </div>
          <label className="flex items-center gap-2 text-sm text-cc-mist-600 sm:col-span-2">
            <Switch checked={f.is_test} onCheckedChange={(v) => set("is_test", v)} />
            {L("Test project (kept out of reports by default)", "مشروع تجريبي (مستبعد من التقارير افتراضياً)")}
          </label>
        </div>
        <DialogFooter className="gap-2 sm:justify-between">
          {project ? (
            <Button
              variant="ghost"
              className="gap-1.5 text-cc-red-600 hover:bg-cc-red-100 hover:text-cc-red-600"
              disabled={!!busy || project.properties.length > 0}
              title={project.properties.length > 0 ? L("Move its properties to another project first.", "انقل عقاراته إلى مشروع آخر أولاً.") : undefined}
              onClick={remove}
            >
              {busy === "delete" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
              {L("Delete", "حذف")}
            </Button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose}>
              {L("Cancel", "إلغاء")}
            </Button>
            <Button disabled={!valid || !!busy} onClick={save} className="bg-cc-ink-900 hover:bg-cc-ink-800">
              {busy === "save" && <Loader2 className="me-2 h-4 w-4 animate-spin" />}
              {project ? L("Save changes", "حفظ التغييرات") : L("Create project", "إنشاء المشروع")}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
