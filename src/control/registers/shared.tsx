// The registers (provider fees, technical assets, expenses, ownership & rights): what the four
// sections share — the register meta, a field-spec form, a details grid, the documents panel and the
// workflow buttons. Every action is checked again by the server (the role's register matrix).
import { useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, Eye, FileUp, History, Link2, Loader2, Paperclip, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, cdownload, cpreview, cupload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { decimalInput, fmtDate, fmtDateTime, fmtMoneyIn } from "../format";
import { Btn, Card, Empty, Field } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";

export type Section = "fees" | "assets" | "expenses" | "rights";
export type Action = "view" | "preview" | "download" | "edit" | "approve";
export type RecordType = "provider" | "fee" | "asset" | "expense" | "right";
export const SECTION_OF: Record<RecordType, Section> = { provider: "fees", fee: "fees", asset: "assets", expense: "expenses", right: "rights" };

interface Named { en: string; ar: string }
export interface OptionItem { id: string; code: string; name_en: string; name_ar: string; is_active: boolean }
export interface RegMeta {
  matrix: Record<Section, Action[]>;
  sections: Record<Section, Named>;
  labels: Record<string, Record<string, Named>>;
  options: Record<string, OptionItem[]>;
  providers: { id: string; name: string; name_ar: string; integration: string; is_active: boolean;
    services: { id: string; name: string; name_ar: string; basis: string; is_active: boolean }[] }[];
  staff: { id: string; email: string }[];
  accounts: { id: string; label: string }[];
  assets: { id: string; name: string; name_ar: string }[];
  properties: { id: string; name: string; name_ar: string }[];
  projects: { id: string; name: string; name_ar: string }[];
  alert_days: number[];
  upload: { max_mb: number; extensions: string[] };
  import_columns: string[];
  is_gm: boolean;
}

export type Rec = Record<string, unknown> & { id: string };

export function useRegMeta() {
  return useQuery({ queryKey: ["control", "registers", "meta"], queryFn: () => capi<RegMeta>("/registers/meta/"), staleTime: 60_000 });
}

/** The register helpers of a screen: labels in the reader's language and the role's actions. */
export function useReg() {
  const ctx = useControl();
  const meta = useRegMeta();
  const m = meta.data;
  const tbl = (table: string) => m?.labels?.[table.toLowerCase()] ?? {};
  const lab = (table: string, v: unknown) => {
    const x = tbl(table)[String(v ?? "")];
    return x ? ctx.pick(x) : String(v ?? "");
  };
  const may = (s: Section, a: Action = "view") => !!m?.matrix?.[s]?.includes(a);
  const optName = (kind: string, id: unknown) => {
    const o = m?.options?.[kind]?.find((x) => x.id === id);
    return o ? (ctx.lang === "ar" ? o.name_ar || o.name_en : o.name_en) : "";
  };
  return { ...ctx, meta, m, lab, tbl, may, optName };
}

export function useInvalidate() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["control"] });
}

// --------------------------------------------------------------------------- //
// Field specs: one description drives the form and the details grid
// --------------------------------------------------------------------------- //
export type FieldType =
  | "text" | "textarea" | "money" | "number" | "date" | "bool" | "currency" | "url"
  | { choice: string }            // a label table (FEE_KIND, BASIS…)
  | { option: string }            // an editable list (legal_entity, expense_category…)
  | { options: string }           // several entries of an editable list
  | "provider" | "service" | "staff" | "days" | "doctypes" | "asset" | "property" | "project";

export interface FieldSpec {
  key: string;
  en: string;
  ar: string;
  type: FieldType;
  required?: boolean;
  hint?: [string, string];
  /** Shown only when the condition on the values holds (e.g. a reversal needs the fee it reverses). */
  when?: (v: Rec) => boolean;
  wide?: boolean;
  /** Display only (computed by the server). */
  readOnly?: boolean;
}

export const f = (key: string, en: string, ar: string, type: FieldType, extra: Partial<FieldSpec> = {}): FieldSpec => ({ key, en, ar, type, ...extra });

function asStr(v: unknown) {
  return v === null || v === undefined ? "" : String(v);
}

export function FieldInput({ spec, values, set }: { spec: FieldSpec; values: Rec; set: (k: string, v: unknown) => void }) {
  const { L, lang, m, lab, tbl } = useReg();
  const v = values[spec.key];
  const t = spec.type;
  const label = L(spec.en, spec.ar) + (spec.required ? " *" : "");
  const hint = spec.hint ? L(spec.hint[0], spec.hint[1]) : undefined;
  let input: React.ReactNode;
  const sel = (items: { value: string; label: string }[], allowEmpty = true) => (
    <Select value={asStr(v) || "__none"} onValueChange={(x) => set(spec.key, x === "__none" ? "" : x)}>
      <SelectTrigger className="h-10 bg-white"><SelectValue placeholder="—" /></SelectTrigger>
      <SelectContent>
        {allowEmpty && <SelectItem value="__none">—</SelectItem>}
        {items.map((i) => <SelectItem key={i.value} value={i.value}>{i.label}</SelectItem>)}
      </SelectContent>
    </Select>
  );
  if (t === "textarea") input = <Textarea value={asStr(v)} onChange={(e) => set(spec.key, e.target.value)} rows={3} className="bg-white" />;
  else if (t === "money" || t === "number")
    input = <Input inputMode="decimal" dir="ltr" value={asStr(v)} onChange={(e) => set(spec.key, decimalInput(e.target.value))} className="bg-white" />;
  else if (t === "date") input = <Input type="date" dir="ltr" value={asStr(v).slice(0, 10)} onChange={(e) => set(spec.key, e.target.value)} className="bg-white" />;
  else if (t === "bool")
    input = <div className="flex h-10 items-center"><Switch checked={!!v && v !== "false"} onCheckedChange={(x) => set(spec.key, x)} /></div>;
  else if (t === "currency")
    input = <Input dir="ltr" maxLength={8} value={asStr(v) || ""} placeholder="USD" onChange={(e) => set(spec.key, e.target.value.toUpperCase())} className="bg-white uppercase" />;
  else if (t === "url") input = <Input dir="ltr" value={asStr(v)} onChange={(e) => set(spec.key, e.target.value)} className="bg-white" />;
  else if (t === "provider") input = sel((m?.providers ?? []).map((p) => ({ value: p.id, label: lang === "ar" ? p.name_ar || p.name : p.name })));
  else if (t === "service") {
    const p = (m?.providers ?? []).find((x) => x.id === values.provider);
    input = sel((p?.services ?? []).map((s) => ({ value: s.id, label: lang === "ar" ? s.name_ar || s.name : s.name })));
  } else if (t === "staff") input = sel((m?.staff ?? []).map((s) => ({ value: s.id, label: s.email })));
  else if (t === "asset" || t === "property" || t === "project") {
    const list = (t === "asset" ? m?.assets : t === "property" ? m?.properties : m?.projects) ?? [];
    input = sel(list.map((x) => ({ value: x.id, label: lang === "ar" ? x.name_ar || x.name : x.name })));
  }
  else if (t === "days") {
    const arr = Array.isArray(v) ? (v as unknown[]).join(", ") : asStr(v);
    input = <Input dir="ltr" value={arr} placeholder={(m?.alert_days ?? [30, 15, 7]).join(", ")}
      onChange={(e) => set(spec.key, e.target.value.split(/[,\s،]+/).filter(Boolean).map((x) => Number(x)).filter((x) => !Number.isNaN(x)))} className="bg-white" />;
  } else if (t === "doctypes") {
    const cur = new Set((Array.isArray(v) ? v : []) as string[]);
    input = (
      <div className="flex flex-wrap gap-1.5">
        {Object.keys(tbl("DOC_TYPE")).map((k) => (
          <button type="button" key={k} onClick={() => { const n = new Set(cur); if (n.has(k)) n.delete(k); else n.add(k); set(spec.key, [...n]); }}
            className={cn("rounded-full border px-2.5 py-1 text-[12px] font-medium transition", cur.has(k) ? "border-cc-green-500 bg-cc-green-100 text-cc-green-800" : "border-cc-mist-200 bg-white text-cc-mist-600 hover:border-cc-green-300")}>
            {lab("DOC_TYPE", k)}
          </button>
        ))}
      </div>
    );
  } else if (typeof t === "object" && "choice" in t)
    input = sel(Object.keys(tbl(t.choice)).map((k) => ({ value: k, label: lab(t.choice, k) })));
  else if (typeof t === "object" && "option" in t)
    input = sel((m?.options?.[t.option] ?? []).filter((o) => o.is_active || o.id === v).map((o) => ({ value: o.id, label: lang === "ar" ? o.name_ar || o.name_en : o.name_en })));
  else if (typeof t === "object" && "options" in t) {
    const cur = new Set((Array.isArray(v) ? v : []) as string[]);
    input = (
      <div className="flex flex-wrap gap-1.5">
        {(m?.options?.[t.options] ?? []).filter((o) => o.is_active || cur.has(o.id)).map((o) => (
          <button type="button" key={o.id} onClick={() => { const n = new Set(cur); if (n.has(o.id)) n.delete(o.id); else n.add(o.id); set(spec.key, [...n]); }}
            className={cn("rounded-full border px-2.5 py-1 text-[12px] font-medium transition", cur.has(o.id) ? "border-cc-green-500 bg-cc-green-100 text-cc-green-800" : "border-cc-mist-200 bg-white text-cc-mist-600 hover:border-cc-green-300")}>
            {lang === "ar" ? o.name_ar || o.name_en : o.name_en}
          </button>
        ))}
      </div>
    );
  } else input = <Input value={asStr(v)} onChange={(e) => set(spec.key, e.target.value)} className="bg-white" />;
  return <div className={cn(spec.wide || t === "textarea" || t === "doctypes" || (typeof t === "object" && "options" in t) ? "sm:col-span-2" : "")}><Field label={label} hint={hint}>{input}</Field></div>;
}

/** A field's value as text for the details grid. */
export function useShow() {
  const { L, lang, lab, optName, m } = useReg();
  return (spec: FieldSpec, r: Rec): React.ReactNode => {
    const v = r[spec.key];
    const t = spec.type;
    if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return <span className="text-cc-mist-300">—</span>;
    if (t === "money") return <span className="cc-num" dir="ltr">{fmtMoneyIn(v, asStr(r.currency) || "USD")}</span>;
    if (t === "date") return fmtDate(v);
    if (t === "number") return <span className="cc-num" dir="ltr">{String(v).includes(".") ? String(v).replace(/\.?0+$/, "") : String(v)}</span>;
    if (t === "bool") return v ? L("Yes", "نعم") : L("No", "لا");
    if (t === "days") return <span dir="ltr">{(v as number[]).join(" · ")}</span>;
    if (t === "doctypes") return (v as string[]).map((x) => lab("DOC_TYPE", x)).join(lang === "ar" ? "، " : ", ");
    if (t === "url") return <a href={asStr(v)} target="_blank" rel="noreferrer noopener" className="text-cc-green-700 underline" dir="ltr">{asStr(v)}</a>;
    if (t === "provider") { const p = m?.providers.find((x) => x.id === v); return p ? (lang === "ar" ? p.name_ar || p.name : p.name) : asStr(r[`${spec.key}_label`]); }
    if (t === "asset" || t === "property" || t === "project") {
      const list = (t === "asset" ? m?.assets : t === "property" ? m?.properties : m?.projects) ?? [];
      const x = list.find((i) => i.id === v);
      return x ? (lang === "ar" ? x.name_ar || x.name : x.name) : asStr(r[`${spec.key}_label${lang === "ar" && r[`${spec.key}_label_ar`] ? "_ar" : ""}`]) || asStr(v);
    }
    if (t === "service" || t === "staff") return asStr(r[`${spec.key}_label${lang === "ar" && r[`${spec.key}_label_ar`] ? "_ar" : ""}`]) || asStr(v);
    if (typeof t === "object" && "choice" in t) return <StatusBadge value={asStr(v)} label={lab(t.choice, v)} />;
    if (typeof t === "object" && "option" in t) return optName(t.option, v) || asStr(r[`${spec.key}_label`]);
    if (typeof t === "object" && "options" in t) return (v as string[]).map((x) => optName(t.options, x)).join(lang === "ar" ? "، " : ", ");
    return <span className="whitespace-pre-wrap break-words">{asStr(v)}</span>;
  };
}

export function DetailsGrid({ specs, record }: { specs: FieldSpec[]; record: Rec }) {
  const { L } = useReg();
  const show = useShow();
  return (
    <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
      {specs.filter((s) => !s.when || s.when(record)).map((s) => (
        <div key={s.key} className={cn("min-w-0", s.type === "textarea" ? "sm:col-span-2 lg:col-span-3" : "")}>
          <dt className="text-[11.5px] font-semibold text-cc-mist-500">{L(s.en, s.ar)}</dt>
          <dd className="mt-0.5 text-[13.5px] text-cc-ink-900">{show(s, record)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A dialog that edits (or creates) a record from its field specs and sends what changed. */
export function RecordForm({
  open, onClose, title, specs, initial, submit, extra, wide,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  specs: FieldSpec[];
  initial?: Rec | null;
  submit: (body: Record<string, unknown>) => Promise<unknown>;
  extra?: (values: Rec, set: (k: string, v: unknown) => void) => React.ReactNode;
  wide?: boolean;
}) {
  const { L } = useReg();
  const [values, setValues] = useState<Rec>(() => ({ id: "", ...(initial ?? {}) }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Record<string, string>>({});
  const set = (k: string, v: unknown) => setValues((x) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    setErr({});
    try {
      const body: Record<string, unknown> = {};
      for (const s of specs) {
        if (s.readOnly || (s.when && !s.when(values))) continue;
        const v = values[s.key];
        // editing sends what changed; a new record sends every value, its defaults included
        if (initial?.id && JSON.stringify(v ?? "") === JSON.stringify(initial[s.key] ?? "")) continue;
        if (!initial?.id && (v === undefined || v === "")) continue;
        body[s.key] = v === "" ? null : v;
      }
      for (const k of Object.keys(values)) if (k.startsWith("_") && values[k] !== undefined) body[k.slice(1)] = values[k];
      await submit(body);
      onClose();
    } catch (e) {
      const data = (e as { data?: Record<string, unknown> })?.data;
      if (data && typeof data === "object") {
        const m: Record<string, string> = {};
        for (const [k, v] of Object.entries(data)) m[k] = Array.isArray(v) ? String(v[0]) : String(v);
        setErr(m);
      }
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className={cn("max-h-[90vh] overflow-y-auto", wide ? "sm:max-w-3xl" : "sm:max-w-2xl")}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{L("Fields marked * are required. Every change is kept in the audit trail.", "الحقول المعلّمة * مطلوبة. كل تعديل محفوظ في سجل التدقيق.")}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 sm:grid-cols-2">
          {specs.filter((s) => !s.readOnly && (!s.when || s.when(values))).map((s) => (
            <div key={s.key} className={cn(s.wide || s.type === "textarea" || s.type === "doctypes" || (typeof s.type === "object" && "options" in s.type) ? "sm:col-span-2" : "")}>
              <FieldInput spec={s} values={values} set={set} />
              {err[s.key] && <p className="mt-1 text-[12px] text-cc-red-600">{err[s.key]}</p>}
            </div>
          ))}
          {extra?.(values, set)}
        </div>
        {err.detail && <p className="text-[12.5px] text-cc-red-600">{err.detail}</p>}
        <DialogFooter className="gap-2">
          <Btn variant="ghost" onClick={onClose}>{L("Cancel", "إلغاء")}</Btn>
          <Btn variant="primary" onClick={save} disabled={busy}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{L("Save", "حفظ")}</Btn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Ask for a note / reason, then run the action (approve, reject, cancel, withdraw…). */
export function ReasonDialog({ open, onClose, title, label, required, run, confirm = ["Confirm", "تأكيد"], danger }: {
  open: boolean; onClose: () => void; title: string; label: string; required?: boolean;
  run: (note: string) => Promise<unknown>; confirm?: [string, string]; danger?: boolean;
}) {
  const { L } = useReg();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader><DialogTitle>{title}</DialogTitle></DialogHeader>
        <Field label={label + (required ? " *" : "")}><Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} className="bg-white" /></Field>
        <DialogFooter className="gap-2">
          <Btn variant="ghost" onClick={onClose}>{L("Cancel", "إلغاء")}</Btn>
          <Btn variant={danger ? "danger" : "primary"} disabled={busy || (required && !note.trim())} onClick={async () => {
            setBusy(true);
            try { await run(note); setNote(""); onClose(); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
          }}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{L(confirm[0], confirm[1])}</Btn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// --------------------------------------------------------------------------- //
// Documents: upload (type, size and content checked, scanned), versions, review, preview, download
// --------------------------------------------------------------------------- //
interface Doc extends Rec {
  doc_type: string; title: string; number: string; doc_date: string | null; expires_on: string | null; version: number;
  status: string; file_name: string; size: number; scan_status: string; uploaded_by_label: string; uploaded_at: string;
  approved_by_label: string; approved_at: string | null; review_note: string; linked: boolean;
  versions: { id: string; version: number; status: string; file_name: string; uploaded_at: string; approved_at: string | null; uploaded_by_label: string }[];
}

export function DocumentsPanel({ recordType, recordId, docs, refresh, suggested }: {
  recordType: RecordType; recordId: string; docs: { items: Doc[]; withdrawn: number } | undefined; refresh: () => void; suggested?: string;
}) {
  const { L, may, lab, tbl, m } = useReg();
  const sec = SECTION_OF[recordType];
  const canEdit = may(sec, "edit");
  const fileRef = useRef<HTMLInputElement>(null);
  const [form, setForm] = useState<{ doc_type: string; title: string; number: string; doc_date: string; expires_on: string; replaces?: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [reason, setReason] = useState<{ id: string; kind: "reject" | "withdraw" } | null>(null);
  const items = docs?.items ?? [];
  const upload = async (file: File) => {
    if (!form) return;
    const fd = new FormData();
    fd.append("record_type", recordType);
    fd.append("record_id", recordId);
    fd.append("file", file);
    for (const [k, v] of Object.entries(form)) if (v) fd.append(k, v);
    setBusy("upload");
    try {
      await cupload("/registers/documents/", fd);
      toast.success(L("Document uploaded.", "تم رفع المستند."));
      setForm(null);
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const act = async (id: string, kind: string, body?: unknown) => {
    setBusy(id + kind);
    try {
      await capi(`/registers/documents/${id}/${kind}/`, { method: "POST", body: body ?? {} });
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const open = async (id: string, dl: boolean, name: string) => {
    setBusy(id + (dl ? "dl" : "pv"));
    try {
      if (dl) await cdownload(`/registers/documents/${id}/download/`, name);
      else await cpreview(`/registers/documents/${id}/preview/`);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <Card
      title={<span className="inline-flex items-center gap-2"><Paperclip className="h-4 w-4 text-cc-green-600" />{L("Documents", "المستندات")}</span>}
      subtitle={L(`Up to ${m?.upload.max_mb ?? 20} MB each — PDF, images, Word, Excel, CSV. Every file is checked and scanned on upload; every preview and download is logged.`,
        `حتى ${m?.upload.max_mb ?? 20} ميجابايت لكل ملف — PDF وصور وWord وExcel وCSV. كل ملف يُفحص عند الرفع، وكل معاينة وتنزيل يُسجَّل.`)}
      actions={canEdit && <Btn size="sm" variant="accent" onClick={() => setForm({ doc_type: suggested ?? "invoice", title: "", number: "", doc_date: "", expires_on: "" })}><FileUp className="h-4 w-4" />{L("Upload", "رفع مستند")}</Btn>}
    >
      {form && (
        <div className="mb-4 grid gap-3 rounded-2xl border border-cc-green-200 bg-cc-green-50/40 p-4 sm:grid-cols-2">
          {form.replaces ? (
            <div className="text-[13px] text-cc-ink-900 sm:col-span-2">{L("New version of the document — its type and title are kept unless you change them.", "إصدار جديد من المستند — يبقى نوعه وعنوانه ما لم تغيّرهما.")}</div>
          ) : (
            <Field label={L("Document type", "نوع المستند")}>
              <Select value={form.doc_type} onValueChange={(x) => setForm({ ...form, doc_type: x })}>
                <SelectTrigger className="h-10 bg-white"><SelectValue /></SelectTrigger>
                <SelectContent>{Object.keys(tbl("DOC_TYPE")).map((k) => <SelectItem key={k} value={k}>{lab("DOC_TYPE", k)}</SelectItem>)}</SelectContent>
              </Select>
            </Field>
          )}
          <Field label={L("Title", "العنوان")}><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="bg-white" /></Field>
          <Field label={L("Document number", "رقم المستند")}><Input value={form.number} onChange={(e) => setForm({ ...form, number: e.target.value })} className="bg-white" /></Field>
          <Field label={L("Document date", "تاريخ المستند")}><Input type="date" dir="ltr" value={form.doc_date} onChange={(e) => setForm({ ...form, doc_date: e.target.value })} className="bg-white" /></Field>
          <Field label={L("Expires on (if it does)", "ينتهي في (إن وُجد)")}><Input type="date" dir="ltr" value={form.expires_on} onChange={(e) => setForm({ ...form, expires_on: e.target.value })} className="bg-white" /></Field>
          <div className="flex items-end gap-2 sm:col-span-2">
            <input ref={fileRef} type="file" className="hidden" accept={(m?.upload.extensions ?? []).join(",")} onChange={(e) => { const x = e.target.files?.[0]; if (x) void upload(x); e.target.value = ""; }} />
            <Btn variant="primary" disabled={busy === "upload"} onClick={() => fileRef.current?.click()}>{busy === "upload" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}{L("Choose the file", "اختر الملف")}</Btn>
            <Btn variant="ghost" onClick={() => setForm(null)}>{L("Cancel", "إلغاء")}</Btn>
          </div>
        </div>
      )}
      {!items.length ? (
        <Empty>{L("No document yet.", "لا توجد مستندات بعد.")}</Empty>
      ) : (
        <ul className="divide-y divide-cc-mist-100">
          {items.map((d) => (
            <li key={d.id} className="py-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-semibold text-cc-ink-900">
                    {d.title || d.file_name}
                    <span className="rounded-md bg-cc-mist-100 px-1.5 py-px text-[11px] font-semibold text-cc-mist-600">{lab("DOC_TYPE", d.doc_type)}</span>
                    <span className="rounded-md bg-cc-mist-100 px-1.5 py-px text-[11px] font-semibold text-cc-mist-600" dir="ltr">v{d.version}</span>
                    <StatusBadge value={d.status} label={lab("DOC_STATUS", d.status)} />
                    {d.linked && <span className="inline-flex items-center gap-1 text-[11px] text-cc-mist-500"><Link2 className="h-3 w-3" />{L("linked", "مرتبط")}</span>}
                  </div>
                  <div className="mt-1 text-[12px] text-cc-mist-500">
                    {[d.number && `${L("No.", "رقم")} ${d.number}`, d.doc_date && fmtDate(d.doc_date), d.expires_on && `${L("expires", "ينتهي")} ${fmtDate(d.expires_on)}`,
                      `${L("uploaded by", "رفعه")} ${d.uploaded_by_label || "—"} · ${fmtDateTime(d.uploaded_at)}`,
                      d.approved_at && `${L(d.status === "rejected" ? "reviewed by" : "approved by", d.status === "rejected" ? "راجعه" : "اعتمده")} ${d.approved_by_label} · ${fmtDate(d.approved_at)}`,
                      lab("SCAN", d.scan_status)].filter(Boolean).join(" · ")}
                  </div>
                  {d.review_note && <div className="mt-1 text-[12px] text-cc-mist-600">“{d.review_note}”</div>}
                  {d.versions.length > 0 && (
                    <details className="mt-1.5 text-[12px] text-cc-mist-500">
                      <summary className="inline-flex cursor-pointer items-center gap-1"><History className="h-3.5 w-3.5" />{L(`${d.versions.length} earlier version(s)`, `${d.versions.length} إصدار سابق`)}</summary>
                      <ul className="mt-1 space-y-1 ps-5">
                        {d.versions.map((x) => (
                          <li key={x.id} className="flex flex-wrap items-center gap-2">
                            <span dir="ltr">v{x.version}</span> {x.file_name} · {fmtDate(x.uploaded_at)} · {lab("DOC_STATUS", x.status)}{x.approved_at ? ` · ${L("approved", "اعتُمد")} ${fmtDate(x.approved_at)}` : ""}
                            {may(sec, "preview") && <button className="text-cc-green-700 underline" onClick={() => open(x.id, false, x.file_name)}>{L("Preview", "معاينة")}</button>}
                            {may(sec, "download") && <button className="text-cc-green-700 underline" onClick={() => open(x.id, true, x.file_name)}>{L("Download", "تنزيل")}</button>}
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {may(sec, "preview") && <Btn size="sm" onClick={() => open(d.id, false, d.file_name)} disabled={!!busy}><Eye className="h-3.5 w-3.5" />{L("Preview", "معاينة")}</Btn>}
                  {may(sec, "download") && <Btn size="sm" onClick={() => open(d.id, true, d.file_name)} disabled={!!busy}><Download className="h-3.5 w-3.5" />{L("Download", "تنزيل")}</Btn>}
                  {may(sec, "approve") && d.status === "pending" && (
                    <>
                      <Btn size="sm" variant="accent" disabled={!!busy} onClick={() => act(d.id, "approve")}><CheckCircle2 className="h-3.5 w-3.5" />{L("Approve", "اعتماد")}</Btn>
                      <Btn size="sm" variant="ghost" disabled={!!busy} onClick={() => setReason({ id: d.id, kind: "reject" })}><XCircle className="h-3.5 w-3.5" />{L("Reject", "رفض")}</Btn>
                    </>
                  )}
                  {canEdit && !d.linked && (
                    <>
                      <Btn size="sm" variant="ghost" onClick={() => setForm({ doc_type: d.doc_type, title: "", number: "", doc_date: "", expires_on: "", replaces: d.id })}>{L("New version", "إصدار جديد")}</Btn>
                      <Btn size="sm" variant="ghost" onClick={() => setReason({ id: d.id, kind: "withdraw" })}>{L("Withdraw", "سحب")}</Btn>
                    </>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {!!docs?.withdrawn && <p className="mt-2 text-[12px] text-cc-mist-400">{L(`${docs.withdrawn} withdrawn document(s) kept in the history.`, `${docs.withdrawn} مستند مسحوب محفوظ في السجل.`)}</p>}
      <ReasonDialog open={!!reason} onClose={() => setReason(null)} required
        title={reason?.kind === "reject" ? L("Reject the document", "رفض المستند") : L("Withdraw the document", "سحب المستند")}
        label={reason?.kind === "reject" ? L("Why it is rejected", "سبب الرفض") : L("Why it is withdrawn (it is kept, never deleted)", "سبب السحب (يُحتفظ به ولا يُحذف)")}
        run={(note) => act(reason!.id, reason!.kind, reason!.kind === "reject" ? { note } : { reason: note })} danger />
    </Card>
  );
}

/** A small figure card for the register screens. */
export function Figure({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "bad" | "wait" }) {
  return (
    <div className="cc-card px-5 py-4">
      <div className="text-[12px] font-semibold text-cc-mist-500">{label}</div>
      <div className={cn("cc-num mt-1 text-[22px] font-extrabold", tone === "bad" ? "text-cc-red-600" : tone === "wait" ? "text-amber-600" : "text-cc-ink-900")} dir="ltr">{value}</div>
      {hint && <div className="mt-0.5 text-[11.5px] text-cc-mist-400">{hint}</div>}
    </div>
  );
}

export function useRecord<T = Rec>(path: string, enabled = true) {
  return useQuery({ queryKey: ["control", "registers", "record", path], queryFn: () => capi<T>(path), enabled });
}

export function NoAccess() {
  const { L } = useReg();
  return <Empty>{L("Your role has no access to this register.", "دورك لا يملك صلاحية على هذا السجل.")}</Empty>;
}

export const money = (v: unknown, ccy = "USD") => fmtMoneyIn(v, ccy);
export const useMemoSpecs = (fn: () => FieldSpec[], deps: unknown[]) => useMemo(fn, deps); // eslint-disable-line react-hooks/exhaustive-deps
