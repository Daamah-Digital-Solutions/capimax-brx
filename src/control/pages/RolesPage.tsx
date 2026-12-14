import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Lock, Plus, Save, Trash2, Users } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { fmtDateTime } from "../format";
import { Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";

interface Role {
  id: string;
  code: string;
  name_en: string;
  name_ar: string;
  description_en: string;
  description_ar: string;
  permissions: Record<string, string>;
  is_builtin: boolean;
  members: number;
}
interface RolesResponse {
  capabilities: string[];
  levels: string[];
  /** M15-C1: the levels each capability offers — exactly what the server enforces */
  allowed?: Record<string, string[]>;
  can_manage: boolean;
  roles: Role[];
}
interface Staff {
  id: string;
  email: string;
  name: string;
  is_superuser: boolean;
  is_active: boolean;
  last_login: string | null;
  role: string | null;
  role_name_en: string;
  role_name_ar: string;
  assignment_active: boolean;
}

export const CAPABILITY_LABELS: Record<string, [string, string, string, string]> = {
  numbers: ["Figures", "الأرقام", "Amounts, quantities and rates", "المبالغ والكميات والنسب"],
  personal: ["Personal data", "البيانات الشخصية", "Names, emails, phones, addresses", "الأسماء والبريد والهاتف والعنوان"],
  id_documents: ["Identity documents", "مستندات الهوية", "Preview (view) and download (full)", "المعاينة (عرض) والتنزيل (كامل)"],
  bank: ["Bank data", "البيانات البنكية", "Account numbers and IBANs", "أرقام الحسابات والآيبان"],
  edit: ["Operations", "العمليات", "Act on exceptions, file requests", "معالجة الاستثناءات وتقديم الطلبات"],
  approve: ["Approve", "الاعتماد", "Approve money operations (maker–checker)", "اعتماد العمليات المالية (مقدِّم ومعتمِد)"],
  export: ["Export", "التصدير", "Excel / CSV / PDF and reports", "Excel / CSV / PDF والتقارير"],
};

export const LEVEL_LABELS: Record<string, [string, string, string]> = {
  none: ["Hidden", "محجوب", "bg-cc-mist-100 text-cc-mist-400"],
  masked: ["Masked", "مُقنّع", "bg-cc-amber-100 text-cc-amber-600"],
  view: ["View", "عرض", "bg-cc-mist-100 text-cc-ink-700"],
  full: ["Full", "كامل", "bg-cc-green-50 text-cc-green-700"],
};

/** M15-S1 + M15-S2: roles with their permission matrix, and which staff member holds which role. */
export default function RolesPage({ view = "roles" }: { view?: "roles" | "staff" }) {
  const { L } = useControl();
  return (
    <div>
      <PageHeader
        code={view === "roles" ? "M15-S2" : "M15-S1"}
        title={view === "roles" ? L("Permissions matrix", "مصفوفة الصلاحيات") : L("Users & roles", "المستخدمون والأدوار")}
        intro={
          view === "roles"
            ? L(
                "Each role decides, per data category, whether a staff member sees it in full, masked, or not at all — and whether they can act, approve or export. Changes apply on the next page load.",
                "يحدد كل دور لكل فئة بيانات هل يراها الموظف كاملة أو مقنّعة أو لا يراها — وهل يمكنه التنفيذ أو الاعتماد أو التصدير. تسري التغييرات عند تحميل الصفحة التالي.",
              )
            : L(
                "Staff accounts and their Control Center role. Staff accounts are created in the back office; here access is given, changed or removed.",
                "حسابات الموظفين ودور كل منهم في مركز التحكم. تُنشأ حسابات الموظفين من لوحة الإدارة؛ وهنا تُمنح الصلاحية أو تُغيّر أو تُسحب.",
              )
        }
      />
      {view === "roles" ? <RolesMatrix /> : <StaffList />}
    </div>
  );
}

function RolesMatrix() {
  const { L, lang } = useControl();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["control", "roles"], queryFn: () => capi<RolesResponse>("/roles/") });
  const [draft, setDraft] = useState<Record<string, Record<string, string>>>({});
  const [busy, setBusy] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  useEffect(() => setDraft({}), [q.data]);
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const { capabilities, levels, can_manage, roles } = q.data!;
  const allowedFor = (c: string) => q.data!.allowed?.[c] ?? levels;
  const perms = (r: Role) => ({ ...r.permissions, ...(draft[r.id] ?? {}) });
  const dirty = (r: Role) => !!draft[r.id] && Object.entries(draft[r.id]).some(([c, v]) => r.permissions[c] !== v);

  const save = async (r: Role) => {
    setBusy(r.id);
    try {
      await capi(`/roles/${r.id}/`, { method: "PATCH", body: { permissions: perms(r) } });
      toast.success(L("Permissions saved.", "حُفظت الصلاحيات."));
      qc.invalidateQueries({ queryKey: ["control", "roles"] });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const remove = async (r: Role) => {
    if (!window.confirm(L(`Delete the role “${r.name_en}”?`, `حذف الدور «${r.name_ar}»؟`))) return;
    setBusy(r.id);
    try {
      await capi(`/roles/${r.id}/`, { method: "DELETE" });
      toast.success(L("Role deleted.", "حُذف الدور."));
      qc.invalidateQueries({ queryKey: ["control", "roles"] });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  return (
    <>
      {!can_manage && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-cc-mist-200 bg-cc-mist-50 px-4 py-2 text-sm text-cc-mist-600">
          <Lock className="h-4 w-4" />
          {L("Only the general manager can change roles. You are viewing them.", "يغيّر الأدوار المدير العام فقط. أنت تعرضها.")}
        </div>
      )}
      <div className="overflow-x-auto cc-card">
        <table className="w-full min-w-[960px] text-sm">
          <thead>
            <tr className="border-b border-cc-mist-100 bg-cc-mist-50/70 text-[11px] text-cc-mist-500">
              <th className="px-4 py-3 text-start font-semibold">{L("Role", "الدور")}</th>
              {capabilities.map((c) => (
                <th key={c} className="px-2 py-3 text-center font-semibold" title={L(CAPABILITY_LABELS[c]?.[2] ?? "", CAPABILITY_LABELS[c]?.[3] ?? "")}>
                  {CAPABILITY_LABELS[c] ? L(CAPABILITY_LABELS[c][0], CAPABILITY_LABELS[c][1]) : c}
                  <div className="mt-0.5 font-normal normal-case text-cc-mist-400">{CAPABILITY_LABELS[c] ? L(CAPABILITY_LABELS[c][2], CAPABILITY_LABELS[c][3]) : ""}</div>
                </th>
              ))}
              <th className="px-3 py-3" />
            </tr>
          </thead>
          <tbody>
            {roles.map((r) => {
              const locked = !can_manage || r.code === "general_manager";
              const p = perms(r);
              return (
                <tr key={r.id} className={cn("border-b border-cc-mist-50 align-top", dirty(r) && "bg-cc-green-50/60")}>
                  <td className="px-4 py-3">
                    <div className="font-semibold text-cc-ink-900">{lang === "ar" ? r.name_ar : r.name_en}</div>
                    <div className="mt-0.5 max-w-[16rem] text-xs text-cc-mist-500">{lang === "ar" ? r.description_ar : r.description_en}</div>
                    <div className="mt-1 inline-flex items-center gap-1 text-[11px] text-cc-mist-400">
                      <Users className="h-3 w-3" />
                      {r.members} {L("staff", "موظف")}
                      {r.is_builtin && <span className="ms-1 rounded bg-cc-mist-100 px-1.5">{L("built-in", "أساسي")}</span>}
                    </div>
                  </td>
                  {capabilities.map((c) => (
                    <td key={c} className="px-2 py-3 text-center">
                      {locked ? (
                        <LevelChip level={p[c]} />
                      ) : (
                        <Select value={p[c]} onValueChange={(v) => setDraft({ ...draft, [r.id]: { ...(draft[r.id] ?? {}), [c]: v } })}>
                          <SelectTrigger className={cn("mx-auto h-8 w-[6.5rem] border-0 text-xs font-medium", LEVEL_LABELS[p[c]]?.[2])}>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {allowedFor(c).map((lv) => (
                              <SelectItem key={lv} value={lv}>
                                {L(LEVEL_LABELS[lv]?.[0] ?? lv, LEVEL_LABELS[lv]?.[1] ?? lv)}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    </td>
                  ))}
                  <td className="px-3 py-3">
                    {!locked && (
                      <div className="flex justify-end gap-1">
                        <Button size="sm" disabled={!dirty(r) || busy === r.id} className="h-8 gap-1 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => save(r)}>
                          {busy === r.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                          {L("Save", "حفظ")}
                        </Button>
                        {!r.is_builtin && (
                          <Button size="sm" variant="ghost" className="h-8 text-cc-red-600" disabled={busy === r.id} onClick={() => remove(r)} title={L("Delete role", "حذف الدور")}>
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-cc-mist-500">
        {levels.map((lv) => (
          <span key={lv} className="inline-flex items-center gap-1.5">
            <LevelChip level={lv} />
            {lv === "none" && L("the column is not shown at all", "لا يظهر العمود إطلاقاً")}
            {lv === "masked" && L("shown as ••• (the value is never sent)", "يظهر ••• (لا تُرسل القيمة)")}
            {lv === "view" && L("can see / preview", "يرى ويعاين")}
            {lv === "full" && L("can see, act, download", "يرى وينفذ وينزّل")}
          </span>
        ))}
        {can_manage && (
          <Button size="sm" variant="outline" className="ms-auto gap-1.5" onClick={() => setNewOpen(true)}>
            <Plus className="h-4 w-4" />
            {L("New role", "دور جديد")}
          </Button>
        )}
      </div>
      {newOpen && <NewRoleDialog capabilities={capabilities} levels={levels} allowed={q.data!.allowed} onClose={() => setNewOpen(false)} />}
    </>
  );
}

function LevelChip({ level }: { level: string }) {
  const { L } = useControl();
  const lab = LEVEL_LABELS[level];
  return <span className={cn("inline-block rounded-md px-2 py-1 text-xs font-medium", lab?.[2])}>{lab ? L(lab[0], lab[1]) : level}</span>;
}

function NewRoleDialog({ capabilities, levels, allowed, onClose }: { capabilities: string[]; levels: string[]; allowed?: Record<string, string[]>; onClose: () => void }) {
  const { L } = useControl();
  const qc = useQueryClient();
  const [f, setF] = useState({ name_en: "", name_ar: "", description_en: "", description_ar: "" });
  const [perms, setPerms] = useState<Record<string, string>>(() => Object.fromEntries(capabilities.map((c) => [c, "none"])));
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    try {
      await capi("/roles/", { body: { ...f, permissions: perms } });
      toast.success(L("Role created.", "أُنشئ الدور."));
      qc.invalidateQueries({ queryKey: ["control", "roles"] });
      onClose();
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
          <DialogTitle>{L("New role", "دور جديد")}</DialogTitle>
        </DialogHeader>
        <div className="grid grid-cols-2 gap-3">
          <Field label={L("Name (English)", "الاسم (إنجليزي)")}>
            <Input dir="ltr" value={f.name_en} onChange={(e) => setF({ ...f, name_en: e.target.value })} />
          </Field>
          <Field label={L("Name (Arabic)", "الاسم (عربي)")}>
            <Input dir="rtl" value={f.name_ar} onChange={(e) => setF({ ...f, name_ar: e.target.value })} />
          </Field>
          <Field label={L("Description (English)", "الوصف (إنجليزي)")}>
            <Input dir="ltr" value={f.description_en} onChange={(e) => setF({ ...f, description_en: e.target.value })} />
          </Field>
          <Field label={L("Description (Arabic)", "الوصف (عربي)")}>
            <Input dir="rtl" value={f.description_ar} onChange={(e) => setF({ ...f, description_ar: e.target.value })} />
          </Field>
        </div>
        <div className="mt-2 space-y-2">
          {capabilities.map((c) => (
            <div key={c} className="flex items-center justify-between gap-3 text-sm">
              <span>
                {CAPABILITY_LABELS[c] ? L(CAPABILITY_LABELS[c][0], CAPABILITY_LABELS[c][1]) : c}
                <span className="ms-2 text-xs text-cc-mist-400">{CAPABILITY_LABELS[c] ? L(CAPABILITY_LABELS[c][2], CAPABILITY_LABELS[c][3]) : ""}</span>
              </span>
              <div className="flex gap-1">
                {(allowed?.[c] ?? levels).map((lv) => (
                  <button
                    key={lv}
                    type="button"
                    onClick={() => setPerms({ ...perms, [c]: lv })}
                    className={cn("rounded-md border px-2 py-1 text-xs", perms[c] === lv ? cn("border-transparent font-semibold", LEVEL_LABELS[lv]?.[2]) : "border-cc-mist-200 text-cc-mist-500")}
                  >
                    {L(LEVEL_LABELS[lv]?.[0] ?? lv, LEVEL_LABELS[lv]?.[1] ?? lv)}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{L("Cancel", "إلغاء")}</Button>
          <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" disabled={busy || !f.name_en.trim() || !f.name_ar.trim()} onClick={submit}>
            {busy && <Loader2 className="me-1.5 h-4 w-4 animate-spin" />}
            {L("Create role", "إنشاء الدور")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function StaffList() {
  const { L, lang, me } = useControl();
  const qc = useQueryClient();
  const staff = useQuery({ queryKey: ["control", "staff"], queryFn: () => capi<Staff[]>("/staff/"), retry: false });
  const roles = useQuery({ queryKey: ["control", "roles"], queryFn: () => capi<RolesResponse>("/roles/") });
  const [busy, setBusy] = useState("");
  const [q, setQ] = useState("");
  const rows = useMemo(() => (staff.data ?? []).filter((s) => !q || `${s.email} ${s.name}`.toLowerCase().includes(q.toLowerCase())), [staff.data, q]);
  if (staff.isLoading || roles.isLoading) return <Loading />;
  if (staff.error) return <ErrorBox error={staff.error} />;
  const assign = async (s: Staff, role: string) => {
    if (role === "" && !window.confirm(L(`Remove Control Center access for ${s.email}?`, `سحب صلاحية مركز التحكم من ${s.email}؟`))) return;
    setBusy(s.id);
    try {
      await capi(`/staff/${s.id}/role/`, { method: "PUT", body: { role } });
      toast.success(role ? L("Role assigned.", "عُيّن الدور.") : L("Access removed.", "سُحبت الصلاحية."));
      qc.invalidateQueries({ queryKey: ["control", "staff"] });
      qc.invalidateQueries({ queryKey: ["control", "roles"] });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <div className="cc-card">
      <div className="border-b border-cc-mist-100 p-3">
        <Input className="h-9 max-w-xs" value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Search staff…", "ابحث عن موظف…")} />
      </div>
      {!rows.length ? (
        <Empty>{L("No staff accounts.", "لا توجد حسابات موظفين.")}</Empty>
      ) : (
        <table className="w-full text-sm">
          <thead className="bg-cc-mist-50/70 text-[11px] text-cc-mist-500">
            <tr>
              <th className="px-4 py-2.5 text-start">{L("Staff member", "الموظف")}</th>
              <th className="px-4 py-2.5 text-start">{L("Last sign-in", "آخر دخول")}</th>
              <th className="px-4 py-2.5 text-start">{L("Control Center role", "الدور في مركز التحكم")}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((s) => (
              <tr key={s.id} className="border-t border-cc-mist-50">
                <td className="px-4 py-2.5">
                  {s.name && <div className="font-medium text-cc-ink-900">{s.name}</div>}
                  <div className={s.name ? "text-xs text-cc-mist-500" : "font-medium text-cc-ink-900"} dir="ltr">
                    {s.email}
                  </div>
                  {!s.is_active && <span className="text-[11px] text-cc-red-600">{L("Account disabled", "الحساب معطّل")}</span>}
                </td>
                <td className="px-4 py-2.5 text-xs text-cc-mist-500">{s.last_login ? fmtDateTime(s.last_login) : "—"}</td>
                <td className="px-4 py-2.5">
                  {s.is_superuser ? (
                    <span className="inline-flex items-center gap-1.5 rounded-md bg-cc-green-500/15 px-2 py-1 text-xs font-medium text-cc-green-700">
                      <Lock className="h-3 w-3" />
                      {lang === "ar" ? s.role_name_ar : s.role_name_en} · {L("superuser", "مستخدم أعلى")}
                    </span>
                  ) : (
                    <div className="flex items-center gap-2">
                      <Select value={s.assignment_active && s.role ? s.role : "__none"} disabled={busy === s.id} onValueChange={(v) => assign(s, v === "__none" ? "" : v)}>
                        <SelectTrigger className="h-8 w-56 text-xs">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__none">{L("No access", "بلا صلاحية")}</SelectItem>
                          {(roles.data?.roles ?? []).map((r) => (
                            <SelectItem key={r.code} value={r.code}>
                              {lang === "ar" ? r.name_ar : r.name_en}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      {busy === s.id && <Loader2 className="h-4 w-4 animate-spin text-cc-mist-400" />}
                      {me?.user.email === s.email && <span className="text-[11px] text-cc-mist-400">{L("you", "أنت")}</span>}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
