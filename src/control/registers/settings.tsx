// M20-S3 — the registers' settings: the editable lists, the expense approval limits, who may view /
// preview / download / edit / approve each register, the reminders and the operating-result definition.
// The general manager changes them; every change is in the audit trail.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { capi, errorMessage } from "../api";
import { fmtDateTime, fmtMoney } from "../format";
import { Btn, Card, Empty, ErrorBox, Field, Loading, PageHeader, Tabs } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import { RecordForm, useInvalidate, useReg, type Action, type OptionItem, type Section } from "./shared";
import { OPTION_KINDS } from "./specs";

const ACTIONS: [Action, string, string][] = [
  ["view", "View", "عرض"], ["preview", "Preview", "معاينة"], ["download", "Download", "تنزيل"], ["edit", "Edit", "تعديل"], ["approve", "Approve", "اعتماد"],
];
const SECTIONS: Section[] = ["fees", "assets", "expenses", "rights"];

export default function RegisterSettingsPage() {
  const { L, m, meta } = useReg();
  const [tab, setTab] = useState("lists");
  if (meta.isLoading) return <Loading />;
  if (meta.isError) return <ErrorBox error={meta.error} />;
  const gm = !!m?.is_gm;
  return (
    <div>
      <PageHeader code="M20-S3" title={L("Register settings & permissions", "إعدادات السجلات وصلاحياتها")}
        intro={L("The lists every register picks from (platforms, legal entities, departments, categories), the expense approval limits, who may view, preview, download, edit and approve each register, the default reminders and the definition of the operating result. Only the general manager changes them.",
          "القوائم التي تختار منها السجلات (المنصات والكيانات القانونية والأقسام والتصنيفات)، وحدود اعتماد المصروفات، ومن يحق له العرض والمعاينة والتنزيل والتعديل والاعتماد في كل سجل، ومواعيد التذكير الافتراضية، وتعريف النتيجة التشغيلية. يغيّرها المدير العام فقط.")} />
      <Tabs value={tab} onChange={setTab} items={[
        { key: "lists", label: L("Lists", "القوائم") },
        { key: "rules", label: L("Approval limits", "حدود الاعتماد") },
        ...(gm ? [{ key: "perms", label: L("Permissions", "الصلاحيات") }] : []),
        { key: "general", label: L("Reminders & operating result", "التذكير والنتيجة التشغيلية") },
      ]} />
      {tab === "lists" && <Lists />}
      {tab === "rules" && <Rules gm={gm} />}
      {tab === "perms" && gm && <Permissions />}
      {tab === "general" && <General gm={gm} />}
    </div>
  );
}

function Lists() {
  const { L, m, may } = useReg();
  const inv = useInvalidate();
  const [form, setForm] = useState<(Partial<OptionItem> & { kind: string }) | null>(null);
  const canEdit = SECTIONS.some((s) => may(s, "edit"));
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      {OPTION_KINDS.map(([kind, en, ar]) => (
        <Card key={kind} title={L(en, ar)} actions={canEdit && <Btn size="sm" onClick={() => setForm({ kind, is_active: true })}><Plus className="h-3.5 w-3.5" />{L("Add", "إضافة")}</Btn>}>
          {!(m?.options?.[kind] ?? []).length ? <Empty>{L("Nothing yet.", "لا شيء بعد.")}</Empty> : (
            <ul className="divide-y divide-cc-mist-100 text-[13px]">
              {(m?.options?.[kind] ?? []).map((o) => (
                <li key={o.id} className="flex items-center justify-between gap-2 py-1.5">
                  <span className={o.is_active ? "" : "text-cc-mist-400 line-through"}>{o.name_en}{o.name_ar && o.name_ar !== o.name_en ? ` · ${o.name_ar}` : ""}</span>
                  {canEdit && <button className="text-cc-mist-400 hover:text-cc-green-700" onClick={() => setForm({ ...o, kind })}><Pencil className="h-3.5 w-3.5" /></button>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      ))}
      {form && <RecordForm open onClose={() => setForm(null)} title={form.id ? L("Edit entry", "تعديل البند") : L("New entry", "بند جديد")}
        specs={[
          { key: "name_en", en: "Name (English)", ar: "الاسم (إنجليزي)", type: "text", required: true },
          { key: "name_ar", en: "Name (Arabic)", ar: "الاسم (عربي)", type: "text" },
          { key: "is_active", en: "In use", ar: "مستخدم", type: "bool", hint: ["An entry no longer used is hidden from the forms and kept on old records.", "البند غير المستخدم يُخفى من النماذج ويبقى على السجلات القديمة."] },
        ]}
        initial={{ ...form, id: form.id ?? "" }}
        submit={async (b) => {
          if (form.id) await capi(`/registers/options/${form.id}/`, { method: "PATCH", body: b });
          else await capi("/registers/options/", { body: { ...b, kind: form.kind } });
          inv();
        }} />}
    </div>
  );
}

interface Rule { id: string; min_usd: string; max_usd: string | null; roles: string[]; role_names: string[]; role_names_ar: string[]; separate_maker: boolean; note: string }
interface RoleRow { id: string; code: string; name_en: string; name_ar: string; matrix: Record<Section, Action[]>; custom: boolean }

function useRoles(enabled: boolean) {
  return useQuery({ queryKey: ["control", "registers", "permissions"], queryFn: () => capi<{ roles: RoleRow[] }>("/registers/permissions/"), enabled });
}

function Rules({ gm }: { gm: boolean }) {
  const { L, lang } = useReg();
  const q = useQuery({ queryKey: ["control", "registers", "rules"], queryFn: () => capi<Rule[]>("/registers/approval-rules/") });
  const roles = useRoles(gm);
  const [form, setForm] = useState<Partial<Rule> | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!form) return;
    setBusy(true);
    try {
      await capi(form.id ? `/registers/approval-rules/${form.id}/` : "/registers/approval-rules/", { method: form.id ? "PATCH" : "POST", body: form });
      setForm(null);
      void q.refetch();
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  if (q.isLoading) return <Loading />;
  return (
    <Card title={L("Expense approval limits (USD)", "حدود اعتماد المصروفات (دولار)")}
      subtitle={L("Each amount range names the roles that approve it. Without a rule, any role allowed to approve expenses approves — never whoever entered or requested the expense.", "كل نطاق مبالغ يحدد الأدوار التي تعتمده. بلا قاعدة، يعتمده أي دور مسموح له باعتماد المصروفات — وليس من أدخل المصروف أو طلبه أبداً.")}
      actions={gm && <Btn size="sm" variant="accent" onClick={() => setForm({ min_usd: "0", max_usd: null, roles: [], separate_maker: true, note: "" })}><Plus className="h-3.5 w-3.5" />{L("Rule", "قاعدة")}</Btn>}>
      {!(q.data ?? []).length ? <Empty>{L("No limits set yet.", "لم تُحدد حدود بعد.")}</Empty> : (
        <table className="w-full text-[13px]">
          <thead><tr className="text-cc-mist-500"><th className="py-1 text-start font-semibold">{L("From", "من")}</th><th className="text-start font-semibold">{L("Up to", "حتى")}</th><th className="text-start font-semibold">{L("Approved by", "يعتمده")}</th><th /></tr></thead>
          <tbody>
            {(q.data ?? []).map((r) => (
              <tr key={r.id} className="border-t border-cc-mist-100">
                <td className="cc-num py-1.5" dir="ltr">{fmtMoney(r.min_usd)}</td>
                <td className="cc-num" dir="ltr">{r.max_usd ? fmtMoney(r.max_usd) : "∞"}</td>
                <td>{(lang === "ar" ? r.role_names_ar : r.role_names).join(lang === "ar" ? "، " : ", ")}{r.separate_maker ? <span className="text-cc-mist-400"> · {L("maker ≠ checker", "المُدخل ≠ المعتمد")}</span> : null}</td>
                <td className="text-end">{gm && <span className="inline-flex gap-2">
                  <button className="text-cc-mist-400 hover:text-cc-green-700" onClick={() => setForm(r)}><Pencil className="h-3.5 w-3.5" /></button>
                  <button className="text-cc-mist-400 hover:text-cc-red-600" onClick={async () => { try { await capi(`/registers/approval-rules/${r.id}/`, { method: "DELETE" }); void q.refetch(); } catch (e) { toast.error(errorMessage(e)); } }}><Trash2 className="h-3.5 w-3.5" /></button>
                </span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {form && (
        <div className="mt-4 grid gap-3 rounded-2xl border border-cc-green-200 bg-cc-green-50/40 p-4 sm:grid-cols-2">
          <Field label={L("From (USD)", "من (دولار)")}><Input dir="ltr" value={form.min_usd ?? ""} onChange={(e) => setForm({ ...form, min_usd: e.target.value })} className="bg-white" /></Field>
          <Field label={L("Up to (USD, empty = no limit)", "حتى (دولار، فارغ = بلا حد)")}><Input dir="ltr" value={form.max_usd ?? ""} onChange={(e) => setForm({ ...form, max_usd: e.target.value || null })} className="bg-white" /></Field>
          <div className="sm:col-span-2">
            <Field label={L("Roles that approve", "الأدوار التي تعتمد")}>
              <div className="flex flex-wrap gap-1.5">
                {(roles.data?.roles ?? []).map((r) => {
                  const on = (form.roles ?? []).includes(r.code);
                  return <button type="button" key={r.code} onClick={() => setForm({ ...form, roles: on ? (form.roles ?? []).filter((x) => x !== r.code) : [...(form.roles ?? []), r.code] })}
                    className={on ? "rounded-full border border-cc-green-500 bg-cc-green-100 px-2.5 py-1 text-[12px] font-medium text-cc-green-800" : "rounded-full border border-cc-mist-200 bg-white px-2.5 py-1 text-[12px] text-cc-mist-600"}>{lang === "ar" ? r.name_ar || r.name_en : r.name_en}</button>;
                })}
              </div>
            </Field>
          </div>
          <label className="inline-flex items-center gap-2 text-[13px] sm:col-span-2"><input type="checkbox" checked={!!form.separate_maker} onChange={(e) => setForm({ ...form, separate_maker: e.target.checked })} />{L("Whoever entered or requested the expense cannot approve it", "من أدخل المصروف أو طلبه لا يعتمده")}</label>
          <div className="flex gap-2 sm:col-span-2">
            <Btn variant="primary" disabled={busy} onClick={save}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{L("Save", "حفظ")}</Btn>
            <Btn variant="ghost" onClick={() => setForm(null)}>{L("Cancel", "إلغاء")}</Btn>
          </div>
        </div>
      )}
    </Card>
  );
}

function Permissions() {
  const { L, lang, m } = useReg();
  const inv = useInvalidate();
  const q = useRoles(true);
  const [draft, setDraft] = useState<Record<string, Record<string, string[]>>>({});
  const [busy, setBusy] = useState("");
  if (q.isLoading) return <Loading />;
  if (q.isError) return <ErrorBox error={q.error} />;
  return (
    <Card title={L("Who may do what in each register", "من يحق له ماذا في كل سجل")}
      subtitle={L("View: open the records. Preview: see a document in the browser. Download: save a document. Edit: add and change records and upload documents. Approve: approve expenses, documents and rights records. The general manager always has everything.",
        "العرض: فتح السجلات. المعاينة: رؤية المستند في المتصفح. التنزيل: حفظ المستند. التعديل: إضافة السجلات وتغييرها ورفع المستندات. الاعتماد: اعتماد المصروفات والمستندات وسجلات الحقوق. للمدير العام كل الصلاحيات دائماً.")}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-[12.5px]">
          <thead>
            <tr className="text-cc-mist-500">
              <th className="py-2 text-start font-semibold">{L("Role", "الدور")}</th>
              {SECTIONS.map((s) => <th key={s} className="px-2 text-start font-semibold">{m ? (lang === "ar" ? m.sections[s].ar : m.sections[s].en) : s}</th>)}
              <th />
            </tr>
          </thead>
          <tbody>
            {(q.data?.roles ?? []).map((r) => {
              const cur = draft[r.code] ?? (r.matrix as Record<string, string[]>);
              const locked = r.code === "general_manager";
              return (
                <tr key={r.code} className="border-t border-cc-mist-100 align-top">
                  <td className="py-2 font-semibold text-cc-ink-900">{lang === "ar" ? r.name_ar || r.name_en : r.name_en}{r.custom && <div className="text-[11px] font-normal text-cc-mist-400">{L("customised", "مخصص")}</div>}</td>
                  {SECTIONS.map((s) => (
                    <td key={s} className="px-2 py-2">
                      <div className="flex flex-wrap gap-1">
                        {ACTIONS.map(([a, en, ar]) => {
                          const on = (cur[s] ?? []).includes(a);
                          return (
                            <button key={a} type="button" disabled={locked} onClick={() => {
                              const next = { ...cur, [s]: on ? (cur[s] ?? []).filter((x) => x !== a) : [...(cur[s] ?? []), a] };
                              setDraft({ ...draft, [r.code]: next });
                            }} className={on ? "rounded-md bg-cc-green-100 px-1.5 py-0.5 text-[11px] font-semibold text-cc-green-800 disabled:opacity-70" : "rounded-md bg-cc-mist-100 px-1.5 py-0.5 text-[11px] text-cc-mist-400 disabled:opacity-70"}>
                              {L(en, ar)}
                            </button>
                          );
                        })}
                      </div>
                    </td>
                  ))}
                  <td className="py-2 text-end">{draft[r.code] && <Btn size="sm" variant="primary" disabled={!!busy} onClick={async () => {
                    setBusy(r.code);
                    try {
                      await capi("/registers/permissions/", { method: "PUT", body: { role: r.code, matrix: draft[r.code] } });
                      const d = { ...draft }; delete d[r.code]; setDraft(d);
                      void q.refetch(); inv();
                      toast.success(L("Saved — the role's users see it on their next page.", "تم الحفظ — يظهر لمستخدمي الدور في الصفحة التالية."));
                    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(""); }
                  }}>{busy === r.code && <Loader2 className="h-3.5 w-3.5 animate-spin" />}{L("Save", "حفظ")}</Btn>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[12px] text-cc-mist-500">{L("Approving needs viewing; download and preview need viewing. The server applies the same rules to every request.", "الاعتماد يتطلب العرض؛ والتنزيل والمعاينة يتطلبان العرض. الخادم يطبق القواعد نفسها على كل طلب.")}</p>
    </Card>
  );
}

interface SettingsRec { alert_days: number[]; operating_basis: string; definition_en: string; definition_ar: string; definition_approved_at: string | null; definition_approved_by_label: string; updated_at: string }

function General({ gm }: { gm: boolean }) {
  const { L } = useReg();
  const inv = useInvalidate();
  const q = useQuery({ queryKey: ["control", "registers", "settings"], queryFn: () => capi<SettingsRec>("/registers/settings/") });
  const [f, setF] = useState<Partial<SettingsRec> & { days?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (q.isLoading) return <Loading />;
  if (q.isError || !q.data) return <ErrorBox error={q.error} />;
  const s = q.data;
  const v = f ?? { ...s, days: s.alert_days.join(", ") };
  const save = async (extra: Record<string, unknown> = {}) => {
    setBusy(true);
    try {
      const body: Record<string, unknown> = { ...extra };
      if (f) {
        body.alert_days = (v.days ?? "").split(/[,\s،]+/).filter(Boolean).map(Number);
        body.operating_basis = v.operating_basis;
        body.definition_en = v.definition_en;
        body.definition_ar = v.definition_ar;
      }
      await capi("/registers/settings/", { method: "PATCH", body });
      setF(null);
      void q.refetch();
      inv();
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title={L("Default reminders", "مواعيد التذكير الافتراضية")} subtitle={L("Days before a renewal, an end date, a document expiry or an expense due date. A record can set its own.", "أيام قبل التجديد أو تاريخ الانتهاء أو انتهاء المستند أو استحقاق المصروف. يمكن لكل سجل تحديد مواعيده.")}>
        <Field label={L("Days before", "أيام قبل")}><Input dir="ltr" disabled={!gm} value={v.days ?? ""} onChange={(e) => setF({ ...v, days: e.target.value })} className="bg-white" /></Field>
      </Card>
      <Card title={L("Operating result", "النتيجة التشغيلية")}
        subtitle={L("Platform revenue − approved operating expenses − provider costs not already booked as expenses, in USD. A changed definition needs approving again; until then the dashboard marks it as proposed.",
          "إيرادات المنصة − المصروفات التشغيلية المعتمدة − تكاليف المزودين غير المسجلة كمصروفات، بالدولار. التعريف المعدَّل يحتاج اعتماداً من جديد؛ وحتى ذلك تعرضه اللوحة كمقترح.")}>
        <div className="mb-3 flex flex-wrap items-center gap-2 text-[12.5px]">
          {s.definition_approved_at
            ? <><StatusBadge value="approved" label={L("Approved", "معتمد")} /> {s.definition_approved_by_label} · {fmtDateTime(s.definition_approved_at)}</>
            : <StatusBadge value="pending" label={L("Proposed — not approved yet", "مقترح — لم يُعتمد بعد")} />}
        </div>
        <div className="grid gap-3">
          <Field label={L("Basis", "الأساس")}>
            <select disabled={!gm} value={v.operating_basis} onChange={(e) => setF({ ...v, operating_basis: e.target.value })} className="h-10 rounded-md border border-cc-mist-200 bg-white px-2 text-[13px]">
              <option value="accrual">{L("Accrual — expenses by their date", "الاستحقاق — المصروفات بتاريخها")}</option>
              <option value="cash">{L("Cash — expenses by the date paid", "النقدي — المصروفات بتاريخ سدادها")}</option>
            </select>
          </Field>
          <Field label={L("Definition (English)", "التعريف (إنجليزي)")}><Textarea rows={4} disabled={!gm} value={v.definition_en ?? ""} onChange={(e) => setF({ ...v, definition_en: e.target.value })} className="bg-white" /></Field>
          <Field label={L("Definition (Arabic)", "التعريف (عربي)")}><Textarea rows={4} dir="rtl" disabled={!gm} value={v.definition_ar ?? ""} onChange={(e) => setF({ ...v, definition_ar: e.target.value })} className="bg-white" /></Field>
        </div>
      </Card>
      {gm && (
        <div className="flex flex-wrap gap-2 lg:col-span-2">
          <Btn variant="primary" disabled={busy || !f} onClick={() => save()}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{L("Save", "حفظ")}</Btn>
          {!s.definition_approved_at && !f && <Btn variant="accent" disabled={busy} onClick={() => save({ approve_definition: true })}><CheckCircle2 className="h-4 w-4" />{L("Approve the definition", "اعتماد التعريف")}</Btn>}
          {f && <Btn variant="ghost" onClick={() => setF(null)}>{L("Cancel", "إلغاء")}</Btn>}
        </div>
      )}
    </div>
  );
}
