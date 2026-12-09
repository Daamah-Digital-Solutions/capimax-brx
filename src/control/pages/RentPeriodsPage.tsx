import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { dataPath, recordPath } from "../drill";
import { fmtDate, fmtMoney, fmtNumber, toNum, decimalInput } from "../format";
import { DataTable } from "../components/DataTable";
import { Card, Field, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import type { GroupResult, QueryResult, Row } from "../types";

interface RentPeriod {
  id: string;
  property: string;
  property_name: string;
  period_start: string;
  period_end: string;
  label: string;
  rent_collected_usd: string;
  expenses_usd: string;
  expected_yield_percent: string | null;
  entitlement_start: string | null;
  entitlement_end: string | null;
  distribution: string | null;
  distributed: string | null;
  notes: string;
}

interface PropOpt {
  pk: string;
  slug: string;
  name: string;
}

/** Property names come in the language in use (the list is fetched again when it changes). */
function useProperties(lang: string) {
  return useQuery({
    queryKey: ["control", "property-options", lang],
    queryFn: () => capi<QueryResult>("/datasets/properties/query/", { body: { page_size: 500, include_test: true, columns: ["name", "slug"], sort: "name" } }),
    staleTime: 5 * 60_000,
    select: (d): PropOpt[] => d.rows.map((r) => ({ pk: r._id, slug: String(r.slug ?? ""), name: String(r.name ?? r.slug ?? r._id) })),
  });
}

const MEASURES = [
  { fn: "sum", column: "collected", as: "collected" },
  { fn: "sum", column: "expenses", as: "expenses" },
  { fn: "sum", column: "distributed", as: "distributed" },
  { fn: "sum", column: "remaining", as: "remaining" },
  { fn: "count", as: "n" },
];

/** M04-S5 — rental returns by period: rent collected, expenses, what was distributed and what remains, per property. */
export default function RentPeriodsPage() {
  const { L, can, lang } = useControl();
  const qc = useQueryClient();
  const editable = can("edit", "full") && can("numbers", "full");
  const props = useProperties(lang);
  const [prop, setProp] = useState<string>("");
  const [editing, setEditing] = useState<RentPeriod | "new" | null>(null);
  const [tableKey, setTableKey] = useState(0);
  const selected = props.data?.find((p) => p.pk === prop);

  const filters = prop ? { property: prop } : {};
  const summary = useQuery({
    queryKey: ["control", "rent-summary", prop, tableKey],
    queryFn: () => capi<GroupResult>("/datasets/rent_periods/group/", { body: { filters, measures: MEASURES } }),
  });
  const perProp = useQuery({
    queryKey: ["control", "rent-by-property", tableKey],
    queryFn: () => capi<GroupResult>("/datasets/rent_periods/group/", { body: { group_by: ["property"], measures: MEASURES } }),
    enabled: !prop,
  });
  const all = useQuery({
    queryKey: ["control", "rent-periods", tableKey],
    queryFn: () => capi<RentPeriod[]>("/rent-periods/"),
    enabled: editable,
  });

  const refresh = () => {
    setTableKey((k) => k + 1);
    qc.invalidateQueries({ queryKey: ["control", "group"] });
  };

  const t = summary.data?.totals ?? {};
  const collected = toNum(t.collected) ?? 0;
  const expenses = toNum(t.expenses) ?? 0;
  const net = collected - expenses;
  const distributed = toNum(t.distributed) ?? 0;
  const remaining = toNum(t.remaining) ?? 0;
  const rows = useMemo(
    () =>
      ((perProp.data?.groups ?? []) as Record<string, unknown>[])
        .map((g) => ({
          name: (perProp.data?.labels?.property?.[String(g.property ?? "")]?.[lang === "ar" ? 1 : 0]) ?? String(g.property ?? ""),
          collected: toNum(g.collected) ?? 0,
          expenses: toNum(g.expenses) ?? 0,
          distributed: toNum(g.distributed) ?? 0,
          remaining: toNum(g.remaining) ?? 0,
          n: toNum(g.n) ?? 0,
        }))
        .sort((a, b) => b.collected - a.collected),
    [perProp.data, lang],
  );
  const maxCollected = Math.max(1, ...rows.map((r) => r.collected));

  const remove = async (id: string, refreshRow: () => void) => {
    if (!window.confirm(L("Delete this rent period? This cannot be undone.", "حذف فترة الإيجار هذه؟ لا يمكن التراجع عن ذلك."))) return;
    try {
      await capi(`/rent-periods/${id}/`, { method: "DELETE" });
      toast.success(L("Rent period deleted", "حُذفت فترة الإيجار"));
      refreshRow();
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const tiles: [string, number, string, string?][] = [
    [L("Rent collected", "الإيجار المحصل"), collected, "text-cc-ink-900"],
    [L("Expenses", "المصروفات"), expenses, "text-cc-red-600"],
    [L("Net income", "صافي الدخل"), net, "text-cc-ink-900"],
    [L("Distributed to investors", "الموزع على المستثمرين"), distributed, "text-cc-green-700"],
    [L("Not distributed yet", "لم يُوزع بعد"), remaining, remaining > 0 ? "text-cc-amber-600" : "text-cc-mist-500", L("Net income not yet paid out in a distribution.", "صافي الدخل الذي لم يُصرف بعد في توزيع.")],
  ];

  return (
    <div>
      <PageHeader
        code="M04-S5"
        title={L("Rental returns by period", "العوائد الإيجارية حسب الفترة")}
        intro={L(
          "For each property and period: the rent collected, the expenses, the amount distributed to investors and what is left. The realised yield is measured against the property's approved value; the entitlement dates say which holders share the period.",
          "لكل عقار وفترة: الإيجار المحصل والمصروفات والمبلغ الموزع على المستثمرين والمتبقي. يُقاس العائد المحقق مقابل القيمة المعتمدة للعقار، وتحدد تواريخ الاستحقاق الحاملين المشاركين في الفترة.",
        )}
        actions={
          <>
            <Select value={prop || "_all"} onValueChange={(v) => setProp(v === "_all" ? "" : v)}>
              <SelectTrigger className="h-9 w-56 bg-white">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="_all">{L("All properties", "كل العقارات")}</SelectItem>
                {(props.data ?? []).map((p) => (
                  <SelectItem key={p.pk} value={p.pk}>
                    {p.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {editable && (
              <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setEditing("new")}>
                <Plus className="h-4 w-4" />
                {L("Add a period", "إضافة فترة")}
              </Button>
            )}
          </>
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {tiles.map(([label, v, color, hint]) => (
          <div key={label} className="cc-card p-3 shadow-sm" title={hint}>
            <div className="text-[11px] text-cc-mist-500">{label}</div>
            <div className={cn("mt-1 text-xl font-semibold tabular-nums", color)} dir="ltr">
              {summary.isLoading ? <Loader2 className="h-4 w-4 animate-spin text-cc-mist-300" /> : fmtMoney(v)}
            </div>
          </div>
        ))}
      </div>

      {!prop && rows.length > 0 && (
        <Card title={L("By property", "حسب العقار")} className="mb-5">
          <div className="space-y-2.5">
            {rows.map((r) => {
              const p = props.data?.find((x) => x.name === r.name);
              const net = r.collected - r.expenses;
              return (
                <div key={r.name} className="grid items-center gap-2 sm:grid-cols-[14rem_1fr_auto]">
                  <button className="truncate text-start text-sm text-cc-green-700 hover:underline" onClick={() => p && setProp(p.pk)} title={r.name}>
                    {r.name}
                    <span className="ms-1 text-[11px] text-cc-mist-400">· {fmtNumber(r.n)} {L("periods", "فترة")}</span>
                  </button>
                  <div className="flex h-3 overflow-hidden rounded-full bg-cc-mist-100" style={{ width: `${(r.collected / maxCollected) * 100}%`, minWidth: "2rem" }}>
                    {r.collected > 0 && (
                      <>
                        <div className="h-full bg-cc-red-600" style={{ width: `${(r.expenses / r.collected) * 100}%` }} title={`${L("Expenses", "المصروفات")} ${fmtMoney(r.expenses)}`} />
                        <div className="h-full bg-cc-green-500" style={{ width: `${(Math.max(0, r.distributed) / r.collected) * 100}%` }} title={`${L("Distributed", "الموزع")} ${fmtMoney(r.distributed)}`} />
                        <div className="h-full bg-cc-amber-600" style={{ width: `${(Math.max(0, r.remaining) / r.collected) * 100}%` }} title={`${L("Not distributed yet", "لم يُوزع بعد")} ${fmtMoney(r.remaining)}`} />
                      </>
                    )}
                  </div>
                  <div className="text-end text-xs tabular-nums text-cc-mist-600" dir="ltr">
                    {fmtMoney(r.collected, true)} <span className="text-cc-mist-400">· {L("net", "صافي")} {fmtMoney(net, true)}</span>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-3 flex flex-wrap gap-4 text-[11px] text-cc-mist-500">
            {(
              [
                ["bg-cc-red-600", L("Expenses", "المصروفات")],
                ["bg-cc-green-500", L("Distributed", "الموزع")],
                ["bg-cc-amber-600", L("Not distributed yet", "لم يُوزع بعد")],
              ] as const
            ).map(([c, t]) => (
              <span key={t} className="inline-flex items-center gap-1.5">
                <span className={cn("h-2 w-2 rounded-full", c)} />
                {t}
              </span>
            ))}
          </div>
        </Card>
      )}

      {selected && (
        <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-cc-mist-500">
          <Link to={recordPath("property", selected.pk)} className="text-cc-green-700 hover:underline">
            {L("Open the property profile", "فتح ملف العقار")}
          </Link>
          {selected.slug && (
            <Link
              to={dataPath("distributions", { pin: { property_id: selected.slug } }, `${L("Distributions", "التوزيعات")} · ${selected.name}`)}
              className="text-cc-green-700 hover:underline"
            >
              {L("Its distributions", "توزيعاته")}
            </Link>
          )}
        </div>
      )}

      <DataTable
        key={`${prop}:${tableKey}`}
        dataset="rent_periods"
        title=""
        initial={prop ? { filters: { property: prop } } : undefined}
        rowActions={
          editable
            ? (r: Row, refreshRow) => {
                const rec = all.data?.find((x) => x.id === r._id);
                return (
                  <div className="flex gap-1">
                    <Button size="sm" variant="outline" className="h-7 px-2" disabled={!rec} title={L("Edit", "تعديل")} onClick={() => rec && setEditing(rec)}>
                      <Pencil className="h-3 w-3" />
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 px-2 text-cc-red-600 hover:bg-cc-red-100"
                      disabled={!rec || !!rec.distribution}
                      title={rec?.distribution ? L("Linked to a distribution — unlink it first.", "مرتبطة بتوزيع — افصلها أولاً.") : L("Delete", "حذف")}
                      onClick={() => remove(r._id, refreshRow)}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  </div>
                );
              }
            : undefined
        }
      />

      {editing && (
        <RentDialog
          period={editing === "new" ? null : editing}
          properties={props.data ?? []}
          defaultProperty={selected?.slug}
          onClose={() => setEditing(null)}
          onSaved={refresh}
        />
      )}
    </div>
  );
}

function RentDialog({
  period,
  properties,
  defaultProperty,
  onClose,
  onSaved,
}: {
  period: RentPeriod | null;
  properties: PropOpt[];
  defaultProperty?: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { L } = useControl();
  const [f, setF] = useState({
    property: period?.property ?? defaultProperty ?? "",
    label: period?.label ?? "",
    period_start: period?.period_start ?? "",
    period_end: period?.period_end ?? "",
    rent_collected_usd: period?.rent_collected_usd ?? "",
    expenses_usd: period?.expenses_usd ?? "0",
    expected_yield_percent: period?.expected_yield_percent ?? "",
    entitlement_start: period?.entitlement_start ?? "",
    entitlement_end: period?.entitlement_end ?? "",
    distribution: period?.distribution ?? "",
    notes: period?.notes ?? "",
  });
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((s) => ({ ...s, [k]: v }));

  const dists = useQuery({
    queryKey: ["control", "rent-dists", f.property],
    queryFn: () =>
      capi<QueryResult>("/datasets/distributions/query/", {
        body: { page_size: 100, include_test: true, pin: { property_id: f.property }, columns: ["ref", "period", "pool", "pay_date", "status"] },
      }),
    enabled: !!f.property,
  });

  const nums = [f.rent_collected_usd, f.expenses_usd].map((v) => Number(v));
  const valid =
    !!f.property &&
    !!f.period_start &&
    !!f.period_end &&
    f.period_start <= f.period_end &&
    f.rent_collected_usd !== "" &&
    nums.every((n) => Number.isFinite(n) && n >= 0) &&
    (!f.entitlement_start || !f.entitlement_end || f.entitlement_start <= f.entitlement_end);
  const net = (Number(f.rent_collected_usd) || 0) - (Number(f.expenses_usd) || 0);

  const save = async () => {
    setBusy(true);
    try {
      const body = {
        label: f.label.trim(),
        period_start: f.period_start,
        period_end: f.period_end,
        rent_collected_usd: f.rent_collected_usd,
        expenses_usd: f.expenses_usd || "0",
        expected_yield_percent: f.expected_yield_percent === "" ? null : f.expected_yield_percent,
        entitlement_start: f.entitlement_start || null,
        entitlement_end: f.entitlement_end || null,
        distribution: f.distribution || null,
        notes: f.notes,
      };
      if (period) await capi(`/rent-periods/${period.id}/`, { method: "PATCH", body });
      else await capi("/rent-periods/", { body: { ...body, property: f.property } });
      toast.success(period ? L("Rent period updated", "حُدّثت فترة الإيجار") : L("Rent period added", "أُضيفت فترة الإيجار"));
      onSaved();
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{period ? L("Edit rent period", "تعديل فترة الإيجار") : L("Add a rent period", "إضافة فترة إيجار")}</DialogTitle>
          <DialogDescription>{L("All amounts in US dollars. Every change is recorded in the audit trail.", "كل المبالغ بالدولار الأمريكي. كل تغيير يُسجَّل في سجل التدقيق.")}</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={L("Property", "العقار")}>
            {period ? (
              <Input value={period.property_name} disabled />
            ) : (
              <Select value={f.property} onValueChange={(v) => setF((s) => ({ ...s, property: v, distribution: "" }))}>
                <SelectTrigger>
                  <SelectValue placeholder={L("Choose the property", "اختر العقار")} />
                </SelectTrigger>
                <SelectContent>
                  {properties.filter((p) => p.slug).map((p) => (
                    <SelectItem key={p.pk} value={p.slug}>
                      {p.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          </Field>
          <Field label={L("Period label", "اسم الفترة")} hint={L("e.g. Q1 2026", "مثل الربع الأول 2026")}>
            <Input value={f.label} onChange={(e) => set("label", e.target.value)} maxLength={40} />
          </Field>
          <Field label={L("From", "من")}>
            <Input type="date" value={f.period_start} onChange={(e) => set("period_start", e.target.value)} dir="ltr" />
          </Field>
          <Field label={L("To", "إلى")}>
            <Input type="date" value={f.period_end} min={f.period_start || undefined} onChange={(e) => set("period_end", e.target.value)} dir="ltr" />
          </Field>
          <Field label={L("Rent collected (USD)", "الإيجار المحصل (دولار)")}>
            <Input value={f.rent_collected_usd} onChange={(e) => set("rent_collected_usd", decimalInput(e.target.value))} inputMode="decimal" dir="ltr" />
          </Field>
          <Field label={L("Expenses (USD)", "المصروفات (دولار)")} hint={`${L("Net income", "صافي الدخل")}: ${fmtMoney(net)}`}>
            <Input value={f.expenses_usd} onChange={(e) => set("expenses_usd", decimalInput(e.target.value))} inputMode="decimal" dir="ltr" />
          </Field>
          <Field label={L("Expected yield % (annual)", "العائد المتوقع % (سنوي)")}>
            <Input value={f.expected_yield_percent} onChange={(e) => set("expected_yield_percent", decimalInput(e.target.value))} inputMode="decimal" dir="ltr" />
          </Field>
          <Field label={L("Distribution paid for this period", "التوزيع المصروف لهذه الفترة")}>
            <Select value={f.distribution || "_none"} onValueChange={(v) => set("distribution", v === "_none" ? "" : v)} disabled={!f.property}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="_none">{L("— Not distributed yet —", "— لم يُوزع بعد —")}</SelectItem>
                {(dists.data?.rows ?? []).map((d) => (
                  <SelectItem key={d._id} value={d._id}>
                    {String(d.ref ?? d._id.slice(0, 8))} · {String(d.period ?? "")} · {fmtMoney(d.pool)} · {fmtDate(d.pay_date)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </Field>
          <Field label={L("Entitlement from", "الاستحقاق من")} hint={L("Holders between these dates share the period.", "الحاملون بين هذين التاريخين يشاركون في الفترة.")}>
            <Input type="date" value={f.entitlement_start} onChange={(e) => set("entitlement_start", e.target.value)} dir="ltr" />
          </Field>
          <Field label={L("Entitlement to", "الاستحقاق إلى")}>
            <Input type="date" value={f.entitlement_end} min={f.entitlement_start || undefined} onChange={(e) => set("entitlement_end", e.target.value)} dir="ltr" />
          </Field>
          <div className="sm:col-span-2">
            <Field label={L("Notes", "ملاحظات")}>
              <Input value={f.notes} onChange={(e) => set("notes", e.target.value)} maxLength={255} />
            </Field>
          </div>
        </div>
        {f.distribution && (
          <div className="flex items-center gap-2 text-xs text-cc-mist-500">
            {(() => {
              const d = dists.data?.rows.find((x) => x._id === f.distribution);
              return d?.status ? <StatusBadge value={String(d.status)} /> : null;
            })()}
            {L("The distributed amount is read from the linked distribution.", "يُقرأ المبلغ الموزع من التوزيع المرتبط.")}
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button disabled={!valid || busy} onClick={save} className="bg-cc-ink-900 hover:bg-cc-ink-800">
            {busy && <Loader2 className="me-2 h-4 w-4 animate-spin" />}
            {period ? L("Save changes", "حفظ التغييرات") : L("Add period", "إضافة الفترة")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
