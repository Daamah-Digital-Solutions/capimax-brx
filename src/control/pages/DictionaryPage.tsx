import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, BookOpen, Database, Gauge, Pencil, RefreshCw, ShieldCheck, Users } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { dataPath } from "../drill";
import { countLabel, fmtDateTime, fmtNumber } from "../format";
import { DataTable } from "../components/DataTable";
import { ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import type { QueryParams, Row } from "../types";

interface Summary {
  total: number;
  kpis: number;
  fields: number;
  datasets: number;
  approved: number;
  without_owner: number;
  last_update: string | null;
  teams: Team[];
}

interface Team {
  code: string;
  en: string;
  ar: string;
}

interface Entry {
  id: number;
  kind: string;
  key: string;
  name_en: string;
  name_ar: string;
  definition_en: string;
  definition_ar: string;
  source: string;
  source_ar: string;
  method: string;
  method_ar: string;
  refresh: string;
  refresh_ar: string;
  module: string;
  dataset: string;
  data_category: string;
  owner_team: string;
  owner_team_en: string | null;
  owner_team_ar: string | null;
  approved: boolean;
  definition_edited: boolean;
  approved_by: string | null;
  approved_at: string | null;
  /** M15-C5: you changed it — a different staff member approves it */
  edited_by_me?: boolean;
  updated_at: string;
}

const KIND: Record<string, [string, string]> = {
  kpi: ["KPI", "مؤشر"],
  field: ["Field", "حقل"],
  dataset: ["Data source", "مصدر بيانات"],
};
const CATEGORY: Record<string, [string, string]> = {
  general: ["General", "عام"],
  numbers: ["Numbers", "أرقام"],
  personal: ["Personal data", "بيانات شخصية"],
  id_documents: ["Identity documents", "مستندات تعريفية"],
  bank: ["Bank data", "بيانات بنكية"],
};

type View = "all" | "kpi" | "dataset" | "field" | "pending";

/** M14-S1 / DF-20: the approved meaning, source and calculation of every data source, field and KPI. */
export default function DictionaryPage() {
  const { L, can, lang } = useControl();
  const qc = useQueryClient();
  const [view, setView] = useState<View>("all");
  const [open, setOpen] = useState<{ id: string; refresh: () => void } | null>(null);
  const [seeding, setSeeding] = useState(false);
  const s = useQuery({ queryKey: ["control", "dictionary-summary"], queryFn: () => capi<Summary>("/dictionary/") });
  const canEdit = can("edit", "full") && can("numbers", "view");
  const canApprove = can("approve", "full");
  const [tableKey, setTableKey] = useState(0);
  const [bulk, setBulk] = useState<{ params: QueryParams; count: number; selected: string[]; done: () => void } | null>(null);

  // M14-C1/D: each entry opens with its meaning, source, calculation, update and owning team in the reader's
  // language — the columns the dictionary download carries (others can be added from the column picker).
  const columns =
    lang === "ar"
      ? ["kind", "key", "module", "name_ar", "definition_ar", "source_ar", "method_ar", "refresh_ar", "owner_team", "approved"]
      : ["kind", "key", "module", "name_en", "definition_en", "source", "method", "refresh", "owner_team", "approved"];
  const initial: QueryParams =
    view === "kpi" || view === "dataset" || view === "field"
      ? { filters: { kind: [view] }, columns }
      : view === "pending"
        ? { filters: { approved: false }, columns }
        : { columns };

  const seed = async () => {
    setSeeding(true);
    try {
      const r = await capi<{ created: number; updated: number; removed: number; total: number }>("/dictionary/seed/", { body: {} });
      toast.success(L("Dictionary refreshed from the system", "تم تحديث القاموس من النظام"), {
        description: L(
          `${fmtNumber(r.created)} added · ${fmtNumber(r.updated)} updated · ${fmtNumber(r.removed)} removed · ${fmtNumber(r.total)} entries`,
          `${fmtNumber(r.created)} أضيف · ${fmtNumber(r.updated)} حُدّث · ${fmtNumber(r.removed)} حُذف · ${countLabel(r.total, ["entry", "entries"], ["بند واحد", "بندان", "بنود", "بنداً", "بند"])}`,
        ),
      });
      qc.invalidateQueries({ queryKey: ["control", "dictionary-summary"] });
      setTableKey((k) => k + 1);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setSeeding(false);
    }
  };

  const d = s.data;
  const pct = d && d.total ? Math.round((d.approved / d.total) * 100) : 0;

  return (
    <div>
      <PageHeader
        code="M14-S1"
        title={L("Data dictionary", "دليل البيانات")}
        intro={L(
          "One approved meaning for every data source, field and KPI: what it is, where it comes from, how it is calculated, when it updates and which team owns it. Changing a definition or its team sends it back for approval.",
          "معنى معتمد واحد لكل مصدر بيانات وحقل ومؤشر: ما هو، ومن أين يأتي، وكيف يُحسب، ومتى يتحدث، وأي فريق مسؤول عنه. تغيير التعريف أو فريقه يعيده للاعتماد.",
        )}
        actions={
          <>
            <Button size="sm" variant="outline" className="gap-1.5" asChild>
              <Link to="/control/quality">
                <ShieldCheck className="h-4 w-4" />
                {L("Data quality dashboard", "لوحة جودة البيانات")}
              </Link>
            </Button>
            {canEdit && (
              <Button size="sm" variant="outline" className="gap-1.5" onClick={seed} disabled={seeding}>
                <RefreshCw className={cn("h-4 w-4", seeding && "animate-spin")} />
                {L("Refresh from the system", "تحديث من النظام")}
              </Button>
            )}
          </>
        }
      />

      {s.isLoading && <Loading />}
      {s.error && <ErrorBox error={s.error} />}
      {d && (
        <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <div className="rounded-2xl bg-gradient-to-br from-cc-ink-900 to-cc-ink-700 p-4 text-white shadow-sm sm:col-span-2 xl:col-span-1">
            <div className="flex items-center justify-between text-[12px] text-white/60">
              {L("Approved definitions", "التعريفات المعتمدة")}
              <BadgeCheck className="h-4 w-4 text-cc-green-500" />
            </div>
            <div className="mt-2 text-3xl font-semibold tabular-nums" dir="ltr" style={{ textAlign: "start" }}>
              {pct}%
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full bg-cc-green-500" style={{ width: `${pct}%` }} />
            </div>
            <div className="mt-1.5 text-[11px] text-white/50">
              {L(`${fmtNumber(d.approved)} of ${fmtNumber(d.total)} entries`, `${fmtNumber(d.approved)} من ${countLabel(d.total, ["entry", "entries"], ["بند واحد", "بندين", "بنود", "بنداً", "بند"])}`)}
            </div>
          </div>
          <Tile icon={Gauge} label={L("KPIs", "المؤشرات")} value={d.kpis} active={view === "kpi"} onClick={() => setView(view === "kpi" ? "all" : "kpi")} />
          <Tile icon={Database} label={L("Data sources", "مصادر البيانات")} value={d.datasets} active={view === "dataset"} onClick={() => setView(view === "dataset" ? "all" : "dataset")} />
          <Tile icon={BookOpen} label={L("Fields", "الحقول")} value={d.fields} active={view === "field"} onClick={() => setView(view === "field" ? "all" : "field")} />
          <Tile
            icon={Users}
            label={L("Awaiting approval", "بانتظار الاعتماد")}
            value={d.total - d.approved}
            sub={L(`${fmtNumber(d.without_owner)} without an owning team`, `${fmtNumber(d.without_owner)} بدون فريق مسؤول`)}
            active={view === "pending"}
            onClick={() => setView(view === "pending" ? "all" : "pending")}
            warn
          />
        </div>
      )}
      {d?.last_update && (
        <div className="mb-3 text-[11px] text-cc-mist-400">
          {L("Last change", "آخر تعديل")} <span>{fmtDateTime(d.last_update)}</span>
        </div>
      )}

      <DataTable
        key={`${view}:${tableKey}:${lang}`}
        dataset="dictionary"
        initial={initial}
        title={L("Dictionary entries", "بنود القاموس")}
        onRowClick={(r) => setOpen({ id: String(r._id), refresh: () => setTableKey((k) => k + 1) })}
        rowActions={(r: Row, refresh) => (
          <Button
            size="sm"
            variant="ghost"
            className="h-7 gap-1 px-2 text-xs text-cc-green-700"
            onClick={(e) => {
              e.stopPropagation();
              setOpen({ id: String(r._id), refresh });
            }}
          >
            <Pencil className="h-3 w-3" />
            {canEdit || canApprove ? L("Open", "فتح") : L("View", "عرض")}
          </Button>
        )}
        bulkActions={
          canApprove
            ? ({ params, total, selected, clear }) =>
                total > 0 ? (
                  <Button
                    size="sm"
                    className="h-9 gap-1.5 bg-cc-green-700 hover:bg-cc-green-700"
                    onClick={() =>
                      setBulk({
                        params,
                        count: selected.length || total,
                        selected,
                        done: () => {
                          clear();
                          setTableKey((k) => k + 1);
                        },
                      })
                    }
                  >
                    <BadgeCheck className="h-4 w-4" />
                    <span className="hidden md:inline">
                      {selected.length
                        ? L(`Approve selected (${fmtNumber(selected.length)})`, `اعتماد المحدد (${fmtNumber(selected.length)})`)
                        : L(`Approve all shown (${fmtNumber(total)})`, `اعتماد كل المعروض (${fmtNumber(total)})`)}
                    </span>
                  </Button>
                ) : null
            : undefined
        }
      />

      {bulk && (
        <BulkApproveDialog
          bulk={bulk}
          onDone={() => {
            bulk.done();
            qc.invalidateQueries({ queryKey: ["control", "dictionary-summary"] });
          }}
          onClose={() => setBulk(null)}
        />
      )}

      {open && (
        <EntryDialog
          id={open.id}
          teams={d?.teams ?? []}
          canEdit={canEdit}
          canApprove={canApprove}
          onChanged={() => {
            open.refresh();
            qc.invalidateQueries({ queryKey: ["control", "dictionary-summary"] });
          }}
          onClose={() => setOpen(null)}
        />
      )}
    </div>
  );
}

function Tile({
  icon: Icon,
  label,
  value,
  sub,
  active,
  onClick,
  warn,
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: number;
  sub?: string;
  active?: boolean;
  onClick: () => void;
  warn?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "rounded-2xl border bg-white p-4 text-start shadow-sm transition hover:-translate-y-0.5 hover:shadow-md",
        active ? "border-cc-green-500 ring-2 ring-cc-green-500/20" : "border-cc-mist-200",
      )}
    >
      <div className="flex items-center justify-between text-[12px] text-cc-mist-500">
        {label}
        <Icon className="h-4 w-4 text-cc-mist-300" />
      </div>
      <div className={cn("mt-2 text-2xl font-semibold tabular-nums", warn && value ? "text-cc-amber-600" : "text-cc-ink-900")} dir="ltr" style={{ textAlign: "start" }}>
        {fmtNumber(value)}
      </div>
      {sub && <div className="mt-1 text-[11px] text-cc-mist-400">{sub}</div>}
    </button>
  );
}

function BulkApproveDialog({
  bulk,
  onDone,
  onClose,
}: {
  bulk: { params: QueryParams; count: number; selected: string[] };
  onDone: () => void;
  onClose: () => void;
}) {
  const { L } = useControl();
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try {
      const body: Record<string, unknown> = {};
      if (bulk.selected.length) body.ids = bulk.selected;
      else {
        if (bulk.params.filters) body.filters = bulk.params.filters;
        if (bulk.params.q) body.q = bulk.params.q;
      }
      const r = await capi<{ approved: number; skipped_own?: number }>("/dictionary/approve/", { body });
      toast.success(
        L(
          `${fmtNumber(r.approved)} definitions approved`,
          `تم اعتماد ${countLabel(r.approved, ["definition", "definitions"], ["تعريف واحد", "تعريفين", "تعريفات", "تعريفاً", "تعريف"])}`,
        ),
      );
      // M15-C5: definitions you changed yourself wait for a different staff member
      if (r.skipped_own)
        toast.info(
          L(
            `${fmtNumber(r.skipped_own)} you changed yourself were left for a different staff member to approve`,
            `تُرك ${countLabel(r.skipped_own, ["definition", "definitions"], ["تعريف واحد", "تعريفان", "تعريفات", "تعريفاً", "تعريف"])} عدّلته بنفسك ليعتمده موظف آخر`,
          ),
        );
      onDone();
      onClose();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{L("Approve definitions", "اعتماد التعريفات")}</DialogTitle>
        </DialogHeader>
        <p className="text-sm text-cc-ink-900">
          {bulk.selected.length
            ? L(
                `You are approving the ${fmtNumber(bulk.count)} entries you selected.`,
                `ستعتمد ${countLabel(bulk.count, ["entry", "entries"], ["البند المحدد", "البندين المحددين", "بنود محددة", "بنداً محدداً", "بند محدد"])}.`,
              )
            : L(
                `You are approving every entry in this list as filtered (${fmtNumber(bulk.count)}).`,
                `ستعتمد كل بنود هذه القائمة كما هي مصفّاة (${fmtNumber(bulk.count)}).`,
              )}
        </p>
        <div className="rounded-lg border border-cc-amber-600/25 bg-cc-amber-100 px-3 py-2 text-xs text-cc-amber-600">
          {L(
            "Each approval records you and the time, in the audit log. Entries already approved, or without an owning team, are left as they are. A later change to a definition or its team withdraws its approval.",
            "يُسجَّل كل اعتماد باسمك ووقته في سجل التدقيق. البنود المعتمدة سابقاً أو التي بلا فريق مسؤول تبقى كما هي. وأي تغيير لاحق في التعريف أو فريقه يسحب اعتماده.",
          )}
        </div>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button className="gap-1.5 bg-cc-green-700 hover:bg-cc-green-700" onClick={go} disabled={busy}>
            <BadgeCheck className="h-4 w-4" />
            {L("Approve", "اعتماد")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function EntryDialog({
  id,
  teams,
  canEdit,
  canApprove,
  onChanged,
  onClose,
}: {
  id: string;
  teams: Team[];
  canEdit: boolean;
  canApprove: boolean;
  onChanged: () => void;
  onClose: () => void;
}) {
  const { L, lang } = useControl();
  const q = useQuery({ queryKey: ["control", "dictionary-entry", id], queryFn: () => capi<Entry>(`/dictionary/${encodeURIComponent(id)}/`) });
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ definition_en: "", definition_ar: "", owner_team: "" });
  const [busy, setBusy] = useState(false);
  const e = q.data;

  const startEdit = () => {
    if (!e) return;
    setForm({ definition_en: e.definition_en, definition_ar: e.definition_ar, owner_team: e.owner_team });
    setEditing(true);
  };

  const save = async () => {
    if (!e) return;
    const patch: Record<string, string> = {};
    if (form.owner_team !== e.owner_team) patch.owner_team = form.owner_team;
    if (form.definition_en.trim() !== e.definition_en) patch.definition_en = form.definition_en.trim();
    if (form.definition_ar.trim() !== e.definition_ar) patch.definition_ar = form.definition_ar.trim();
    if (!Object.keys(patch).length) {
      setEditing(false);
      return;
    }
    setBusy(true);
    try {
      await capi<Entry>(`/dictionary/${encodeURIComponent(id)}/`, { method: "PATCH", body: patch });
      toast.success(
        e.approved
          ? L("Saved — the changed entry now needs a fresh approval", "تم الحفظ — البند المعدّل يحتاج اعتماداً جديداً")
          : L("Saved", "تم الحفظ"),
      );
      setEditing(false);
      await q.refetch();
      onChanged();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const approve = async (approved: boolean) => {
    setBusy(true);
    try {
      await capi<Entry>(`/dictionary/${encodeURIComponent(id)}/approve/`, { body: { approved } });
      toast.success(approved ? L("Definition approved", "تم اعتماد التعريف") : L("Approval withdrawn", "تم سحب الاعتماد"));
      await q.refetch();
      onChanged();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const tooShort = editing && (form.definition_en.trim().length < 5 || form.definition_ar.trim().length < 5);
  const kind = e ? KIND[e.kind] : undefined;
  const cat = e ? CATEGORY[e.data_category] : undefined;

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">
            {e ? (lang === "ar" ? e.name_ar || e.name_en : e.name_en || e.name_ar) : L("Dictionary entry", "بند القاموس")}
            {e && <span className="rounded-md bg-cc-mist-100 px-1.5 py-0.5 font-mono text-[11px] font-medium text-cc-mist-500">{e.key}</span>}
          </DialogTitle>
        </DialogHeader>
        {q.isLoading && <Loading />}
        {q.error && <ErrorBox error={q.error} />}
        {e && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              {kind && <StatusBadge value="neutral" label={L(kind[0], kind[1])} />}
              {e.approved ? (
                <StatusBadge value="approved" label={L("Approved", "معتمد")} />
              ) : (
                <StatusBadge value="pending" label={L("Awaiting approval", "بانتظار الاعتماد")} />
              )}
              {e.definition_edited && <StatusBadge value="neutral" label={L("Definition edited by staff", "تعريف معدّل من الفريق")} />}
              {e.module && <span className="font-mono text-[11px] text-cc-mist-400">{e.module}</span>}
              {cat && <span className="text-[11px] text-cc-mist-400">· {L(cat[0], cat[1])}</span>}
            </div>

            {editing ? (
              <div className="space-y-3">
                <Field label={L("Definition (English)", "التعريف (إنجليزي)")}>
                  <Textarea dir="ltr" rows={3} value={form.definition_en} onChange={(ev) => setForm({ ...form, definition_en: ev.target.value })} />
                </Field>
                <Field label={L("Definition (Arabic)", "التعريف (عربي)")}>
                  <Textarea dir="rtl" rows={3} value={form.definition_ar} onChange={(ev) => setForm({ ...form, definition_ar: ev.target.value })} />
                </Field>
                <Field label={L("Owning team", "الفريق المسؤول")}>
                  <Select value={form.owner_team || undefined} onValueChange={(v) => setForm({ ...form, owner_team: v })}>
                    <SelectTrigger>
                      <SelectValue placeholder={L("Choose a team…", "اختر فريقاً…")} />
                    </SelectTrigger>
                    <SelectContent>
                      {teams.map((t) => (
                        <SelectItem key={t.code} value={t.code}>
                          {L(t.en, t.ar)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </Field>
                {e.approved && (
                  <div className="rounded-lg border border-cc-amber-600/25 bg-cc-amber-100 px-3 py-2 text-xs text-cc-amber-600">
                    {L("Changing the definition or its team withdraws its approval until it is approved again.", "تغيير التعريف أو فريقه يسحب اعتماده إلى أن يُعتمد من جديد.")}
                  </div>
                )}
                {tooShort && <div className="text-xs text-cc-red-600">{L("Each definition needs at least a few words.", "كل تعريف يحتاج بضع كلمات على الأقل.")}</div>}
              </div>
            ) : (
              <dl className="grid gap-3 sm:grid-cols-2">
                <Item label={L("Definition", "التعريف")} wide>
                  {(lang === "ar" ? e.definition_ar : e.definition_en) || "—"}
                </Item>
                <Item label={L("Source", "المصدر")}>{(lang === "ar" ? e.source_ar || e.source : e.source) || "—"}</Item>
                <Item label={L("Calculation", "طريقة الحساب")}>{(lang === "ar" ? e.method_ar || e.method : e.method) || "—"}</Item>
                <Item label={L("Update", "التحديث")}>{(lang === "ar" ? e.refresh_ar || e.refresh : e.refresh) || "—"}</Item>
                <Item label={L("Owning team", "الفريق المسؤول")}>
                  {e.owner_team ? (
                    L(e.owner_team_en || e.owner_team, e.owner_team_ar || e.owner_team)
                  ) : (
                    <span className="text-cc-amber-600">{L("Not assigned yet", "لم يُحدد بعد")}</span>
                  )}
                </Item>
                {e.dataset && (
                  <Item label={L("Data source", "مصدر البيانات")}>
                    <Link className="font-mono text-cc-green-700 hover:underline" to={dataPath(e.dataset)} onClick={onClose}>
                      {e.dataset}
                    </Link>
                  </Item>
                )}
                <Item label={L("Approval", "الاعتماد")}>
                  {e.approved ? (
                    <span>
                      {e.approved_by ?? "—"} · <span>{fmtDateTime(e.approved_at)}</span>
                    </span>
                  ) : (
                    "—"
                  )}
                </Item>
                <Item label={L("Last change", "آخر تعديل")}>
                  <span>{fmtDateTime(e.updated_at)}</span>
                </Item>
              </dl>
            )}
          </div>
        )}
        <DialogFooter className="gap-2 sm:justify-between">
          <div className="flex gap-2">
            {e && canEdit && !editing && (
              <Button variant="outline" className="gap-1.5" onClick={startEdit} disabled={busy}>
                <Pencil className="h-4 w-4" />
                {L("Edit definition or team", "تعديل التعريف أو الفريق")}
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            {editing ? (
              <>
                <Button variant="outline" onClick={() => setEditing(false)} disabled={busy}>
                  {L("Cancel", "إلغاء")}
                </Button>
                <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" onClick={save} disabled={busy || tooShort}>
                  {L("Save", "حفظ")}
                </Button>
              </>
            ) : (
              <>
                {e && canApprove && (
                  e.approved ? (
                    <Button variant="outline" onClick={() => approve(false)} disabled={busy}>
                      {L("Withdraw approval", "سحب الاعتماد")}
                    </Button>
                  ) : e.edited_by_me ? (
                    <span className="self-center text-xs text-cc-mist-500">
                      {L("You changed this definition — a different staff member approves it.", "أنت من عدّل هذا التعريف — يعتمده موظف آخر.")}
                    </span>
                  ) : (
                    <Button className="gap-1.5 bg-cc-green-700 hover:bg-cc-green-700" onClick={() => approve(true)} disabled={busy}>
                      <BadgeCheck className="h-4 w-4" />
                      {L("Approve definition", "اعتماد التعريف")}
                    </Button>
                  )
                )}
                <Button variant="outline" onClick={onClose}>
                  {L("Close", "إغلاق")}
                </Button>
              </>
            )}
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Item({ label, children, wide }: { label: string; children: React.ReactNode; wide?: boolean }) {
  return (
    <div className={cn("min-w-0", wide && "sm:col-span-2")}>
      <dt className="text-[11px] text-cc-mist-400">{label}</dt>
      <dd className="mt-0.5 whitespace-pre-line text-cc-ink-900">{children}</dd>
    </div>
  );
}
