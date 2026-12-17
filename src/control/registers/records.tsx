// The register record pages: one record with its details, its workflow, its history and its documents.
// Opened from any list row, search result, alert or reference (/control/record/<entity>/<id>).
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Ban, CheckCircle2, Eye, Pencil, Plus, Receipt, RotateCcw, Send, Trash2, Undo2, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { capi, errorMessage } from "../api";
import { recordPath } from "../drill";
import { fmtDate, fmtDateTime, fmtMoneyIn } from "../format";
import { Btn, Card, Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import { DetailsGrid, DocumentsPanel, NoAccess, ReasonDialog, RecordForm, useInvalidate, useReg, useRecord, type Rec, type RecordType, type Section } from "./shared";
import { ASSET, EVENT, EXPENSE, FEE, PROVIDER, RATE, RIGHT, SERVICE } from "./specs";
import { ExpenseForm } from "./pages";

type Docs = { items: never[]; withdrawn: number };

function Shell({ section, path, children }: { section: Section; path: string; children: (r: Rec & { documents?: Docs }, reload: () => void) => React.ReactNode }) {
  const { meta, may } = useReg();
  const q = useRecord<Rec & { documents?: Docs }>(path, may(section));
  if (meta.isLoading) return <Loading />;
  if (!may(section)) return <NoAccess />;
  if (q.isLoading) return <Loading />;
  if (q.isError || !q.data) return <ErrorBox error={q.error} />;
  return <>{children(q.data, () => void q.refetch())}</>;
}

function RefChip({ v }: { v: unknown }) {
  return v ? <span className="rounded-md bg-cc-mist-100 px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-cc-ink-900" dir="ltr">{String(v)}</span> : null;
}

function Back({ to, label }: { to: string; label: string }) {
  return <Link to={to} className="mb-3 inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-cc-mist-500 hover:text-cc-green-700"><ArrowLeft className="h-3.5 w-3.5 rtl:rotate-180" />{label}</Link>;
}

function Timeline({ items }: { items: { at: string; who: string; what: React.ReactNode; note?: string }[] }) {
  const { L } = useReg();
  if (!items.length) return <Empty>{L("Nothing yet.", "لا شيء بعد.")}</Empty>;
  return (
    <ol className="space-y-3">
      {items.map((x, i) => (
        <li key={i} className="flex gap-3 text-[13px]">
          <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-cc-green-500" />
          <div className="min-w-0">
            <div className="font-semibold text-cc-ink-900">{x.what}</div>
            <div className="text-[12px] text-cc-mist-500">{[x.who, fmtDateTime(x.at)].filter(Boolean).join(" · ")}</div>
            {x.note && <div className="mt-0.5 whitespace-pre-wrap text-[12.5px] text-cc-mist-600">{x.note}</div>}
          </div>
        </li>
      ))}
    </ol>
  );
}

// --------------------------------------------------------------------------- //
// Provider (services and the agreed prices)
// --------------------------------------------------------------------------- //
interface RateRow extends Rec { price: string; percent: string | null; currency: string; effective_from: string; note: string }
interface ServiceRow extends Rec { name: string; name_ar: string; basis: string; rates: RateRow[]; current_rate: string | null; is_active: boolean }

export function ProviderRecord({ id }: { id: string }) {
  const { L, lang, may, lab } = useReg();
  const inv = useInvalidate();
  const [edit, setEdit] = useState(false);
  const [svc, setSvc] = useState<Rec | null>(null);
  const [rateFor, setRateFor] = useState<string | null>(null);
  const [est, setEst] = useState<{ sid: string; from: string; to: string; res?: { count: number; estimate: string | null; currency: string | null } }>({ sid: "", from: "", to: "" });
  const canEdit = may("fees", "edit");
  return (
    <Shell section="fees" path={`/registers/providers/${id}/`}>
      {(p, reload) => {
        const services = (p.services as ServiceRow[]) ?? [];
        const done = () => { reload(); inv(); };
        return (
          <div>
            <Back to="/control/registers/providers" label={L("Providers", "المزودون")} />
            <PageHeader code="M17-S2" title={lang === "ar" ? String(p.name_ar || p.name) : String(p.name)}
              intro={<span className="inline-flex flex-wrap items-center gap-2"><RefChip v={p.ref} />{L("The provider, its services, how each is charged and the agreed prices over time.", "المزود وخدماته وأساس احتساب كل خدمة والأسعار المتفق عليها عبر الزمن.")}</span>}
              actions={canEdit && <Btn onClick={() => setEdit(true)}><Pencil className="h-4 w-4" />{L("Edit", "تعديل")}</Btn>} />
            <Card className="mb-5"><DetailsGrid specs={PROVIDER} record={p} /></Card>
            <Card title={L("Services & agreed prices", "الخدمات والأسعار المتفق عليها")}
              actions={canEdit && <Btn size="sm" variant="accent" onClick={() => setSvc({ id: "", basis: "per_transaction", is_active: true })}><Plus className="h-4 w-4" />{L("Service", "خدمة")}</Btn>}>
              {!services.length ? <Empty>{L("No service yet.", "لا توجد خدمات بعد.")}</Empty> : (
                <div className="space-y-4">
                  {services.map((s) => (
                    <div key={s.id} className="rounded-2xl border border-cc-mist-100 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 text-[14px] font-semibold text-cc-ink-900">
                          {lang === "ar" ? s.name_ar || s.name : s.name}
                          <span className="rounded-md bg-cc-mist-100 px-1.5 py-px text-[11px] text-cc-mist-600">{lab("BASIS", s.basis)}</span>
                          {!s.is_active && <StatusBadge value="inactive" label={L("Inactive", "غير فعالة")} />}
                        </div>
                        {canEdit && <div className="flex gap-1.5">
                          <Btn size="sm" variant="ghost" onClick={() => setSvc(s)}><Pencil className="h-3.5 w-3.5" />{L("Edit", "تعديل")}</Btn>
                          <Btn size="sm" onClick={() => setRateFor(s.id)}><Plus className="h-3.5 w-3.5" />{L("Price", "سعر")}</Btn>
                        </div>}
                      </div>
                      {s.rates.length ? (
                        <table className="mt-3 w-full text-[12.5px]">
                          <thead><tr className="text-start text-cc-mist-500"><th className="py-1 text-start font-semibold">{L("Effective from", "ساري من")}</th><th className="text-start font-semibold">{L("Price", "السعر")}</th><th className="text-start font-semibold">%</th><th className="text-start font-semibold">{L("Note", "ملاحظة")}</th><th /></tr></thead>
                          <tbody>
                            {s.rates.map((r) => (
                              <tr key={r.id} className="border-t border-cc-mist-100">
                                <td className="py-1.5">{fmtDate(r.effective_from)} {r.id === s.current_rate && <StatusBadge value="active" label={L("Current", "الحالي")} />}</td>
                                <td className="cc-num" dir="ltr">{fmtMoneyIn(r.price, r.currency)}</td>
                                <td dir="ltr">{r.percent ? `${Number(r.percent)}%` : "—"}</td>
                                <td className="text-cc-mist-600">{r.note || "—"}</td>
                                <td className="text-end">{canEdit && <button className="text-cc-mist-400 hover:text-cc-red-600" title={L("Delete", "حذف")} onClick={async () => {
                                  try { await capi(`/registers/rates/${r.id}/`, { method: "DELETE" }); done(); } catch (e) { toast.error(errorMessage(e)); }
                                }}><Trash2 className="h-3.5 w-3.5" /></button>}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : <p className="mt-2 text-[12.5px] text-cc-mist-400">{L("No agreed price recorded yet.", "لم يُسجل سعر متفق عليه بعد.")}</p>}
                    </div>
                  ))}
                </div>
              )}
            </Card>
            {services.some((s) => s.basis === "per_verification" || s.basis === "per_transaction") && (
              <Card className="mt-5" title={L("Estimate from our own records", "تقدير من سجلاتنا")}
                subtitle={L("Counts the identity checks (or payments) in a period and prices them at the agreed price — to compare with the provider's invoice.", "يعدّ عمليات التحقق من الهوية (أو المدفوعات) في فترة ويسعّرها بالسعر المتفق عليه — للمقارنة بفاتورة المزود.")}>
                <div className="flex flex-wrap items-end gap-2">
                  <Field label={L("Service", "الخدمة")}>
                    <select value={est.sid} onChange={(e) => setEst({ ...est, sid: e.target.value, res: undefined })} className="h-10 rounded-md border border-cc-mist-200 bg-white px-2 text-[13px]">
                      <option value="">—</option>
                      {services.filter((s) => s.basis === "per_verification" || s.basis === "per_transaction").map((s) => <option key={s.id} value={s.id}>{lang === "ar" ? s.name_ar || s.name : s.name}</option>)}
                    </select>
                  </Field>
                  <Field label={L("From", "من")}><Input type="date" dir="ltr" value={est.from} onChange={(e) => setEst({ ...est, from: e.target.value })} className="w-40 bg-white" /></Field>
                  <Field label={L("To", "إلى")}><Input type="date" dir="ltr" value={est.to} onChange={(e) => setEst({ ...est, to: e.target.value })} className="w-40 bg-white" /></Field>
                  <Btn disabled={!est.sid || !est.from || !est.to} onClick={async () => {
                    try { const res = await capi<{ count: number; estimate: string | null; currency: string | null }>(`/registers/services/${est.sid}/usage/?from=${est.from}&to=${est.to}`); setEst({ ...est, res }); } catch (e) { toast.error(errorMessage(e)); }
                  }}>{L("Estimate", "تقدير")}</Btn>
                  {est.res && <span className="text-[13px] text-cc-ink-900">{L(`${est.res.count} operation(s)`, `${est.res.count} عملية`)} · <b dir="ltr">{est.res.estimate ? fmtMoneyIn(est.res.estimate, est.res.currency ?? "USD") : L("no agreed price", "لا يوجد سعر متفق عليه")}</b></span>}
                </div>
              </Card>
            )}
            <div className="mt-5"><DocumentsPanel recordType="provider" recordId={id} docs={p.documents as never} refresh={reload} suggested="contract" /></div>
            {edit && <RecordForm open onClose={() => setEdit(false)} title={L("Edit provider", "تعديل المزود")} specs={PROVIDER} initial={p}
              submit={async (b) => { await capi(`/registers/providers/${id}/`, { method: "PATCH", body: b }); done(); }} />}
            {svc && <RecordForm open onClose={() => setSvc(null)} title={svc.id ? L("Edit service", "تعديل الخدمة") : L("New service", "خدمة جديدة")} specs={SERVICE} initial={svc}
              submit={async (b) => { await capi(svc.id ? `/registers/services/${svc.id}/` : `/registers/providers/${id}/services/`, { method: svc.id ? "PATCH" : "POST", body: b }); done(); }} />}
            {rateFor && <RecordForm open onClose={() => setRateFor(null)} title={L("New agreed price", "سعر متفق عليه جديد")} specs={RATE} initial={{ id: "", currency: "USD" }}
              submit={async (b) => { await capi(`/registers/services/${rateFor}/rates/`, { body: b }); done(); }} />}
          </div>
        );
      }}
    </Shell>
  );
}

// --------------------------------------------------------------------------- //
// Provider fee
// --------------------------------------------------------------------------- //
export function FeeRecord({ id }: { id: string }) {
  const { L, lang, may, lab, m } = useReg();
  const inv = useInvalidate();
  const navigate = useNavigate();
  const [edit, setEdit] = useState(false);
  const [rev, setRev] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Shell section="fees" path={`/registers/fees/${id}/`}>
      {(f, reload) => {
        const done = () => { reload(); inv(); };
        const auto = f.origin === "auto";
        const prov = m?.providers.find((x) => x.id === f.provider);
        return (
          <div>
            <Back to="/control/registers/fees" label={L("Provider fees", "رسوم المزودين")} />
            <PageHeader code="M17-S1"
              title={`${prov ? (lang === "ar" ? prov.name_ar || prov.name : prov.name) : ""} · ${fmtMoneyIn(f.total, String(f.currency))}`}
              intro={<span className="inline-flex flex-wrap items-center gap-2"><RefChip v={f.ref} /><StatusBadge value={String(f.kind)} label={lab("FEE_KIND", f.kind)} /><StatusBadge value={String(f.payment_status)} label={lab("FEE_PAYMENT", f.payment_status)} />{fmtDate(f.occurred_on)}{auto && <span className="text-[12px] text-cc-mist-500">· {L("read from the gateway — amounts are fixed", "مقروء من البوابة — المبالغ ثابتة")}</span>}</span>}
              actions={may("fees", "edit") && <>
                {!f.expense && f.kind === "charge" && may("expenses", "edit") && <Btn disabled={busy} onClick={async () => {
                  setBusy(true);
                  try { const r = await capi<Rec>(`/registers/fees/${id}/book-expense/`, { body: {} }); done(); toast.success(L("Booked as a draft expense.", "سُجل كمصروف (مسودة).")); if (r.expense) navigate(recordPath("expense", String(r.expense))); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
                }}><Receipt className="h-4 w-4" />{L("Book as expense", "تسجيل كمصروف")}</Btn>}
                {f.kind === "charge" && <Btn onClick={() => setRev("refund")}><Undo2 className="h-4 w-4" />{L("Refund / reversal", "استرداد / عكس")}</Btn>}
                <Btn onClick={() => setEdit(true)}><Pencil className="h-4 w-4" />{L("Edit", "تعديل")}</Btn>
              </>} />
            <Card className="mb-5"><DetailsGrid specs={FEE} record={f} /></Card>
            {(f.expense || f.reverses_ref || ((f.reversed_by as unknown[]) ?? []).length > 0 || f.source_record_ref) ? (
              <Card className="mb-5" title={L("Linked", "المرتبط")}>
                <ul className="space-y-1.5 text-[13px]">
                  {f.expense ? <li>{L("Counted through the expense", "يُحتسب من خلال المصروف")} <Link className="font-semibold text-cc-green-700 underline" to={recordPath("expense", String(f.expense))}>{String(f.expense_label || "")}</Link></li> : null}
                  {f.reverses_ref ? <li>{L("Reverses", "يعكس")} <Link className="font-semibold text-cc-green-700 underline" to={recordPath("provider_fee", String(f.reverses))}>{String(f.reverses_ref)}</Link></li> : null}
                  {((f.reversed_by as { id: string; ref: string; total: string; kind: string }[]) ?? []).map((x) => (
                    <li key={x.id}>{lab("FEE_KIND", x.kind)} <Link className="font-semibold text-cc-green-700 underline" to={recordPath("provider_fee", x.id)}>{x.ref}</Link> <span dir="ltr">{fmtMoneyIn(x.total, String(f.currency))}</span></li>
                  ))}
                  {f.investor_label ? <li>{L("Investor", "المستثمر")}: {String(f.investor_label)}</li> : null}
                  {f.property_label ? <li>{L("Property", "العقار")}: {String(lang === "ar" ? f.property_label_ar || f.property_label : f.property_label)}</li> : null}
                </ul>
              </Card>
            ) : null}
            <DocumentsPanel recordType="fee" recordId={id} docs={f.documents as never} refresh={reload} suggested="invoice" />
            {edit && <RecordForm open onClose={() => setEdit(false)} wide title={L("Edit fee", "تعديل الرسم")} initial={f}
              specs={auto ? FEE.filter((s) => ["invoice_no", "invoice_date", "due_date", "paid_date", "payment_status", "payment_reference", "platform", "legal_entity", "notes", "borne_by"].includes(s.key)) : FEE}
              submit={async (b) => { await capi(`/registers/fees/${id}/`, { method: "PATCH", body: b }); done(); }} />}
            {rev && <RecordForm open onClose={() => setRev(null)} title={L("Refund, settlement or reversal of this fee", "استرداد أو تسوية أو عكس لهذا الرسم")}
              specs={FEE.filter((s) => ["kind", "occurred_on", "amount", "tax", "currency", "description", "source_ref", "notes"].includes(s.key))}
              initial={{ id: "", kind: "refund", currency: f.currency, occurred_on: new Date().toISOString().slice(0, 10), _provider: f.provider, _service: f.service, _reverses: id }}
              submit={async (b) => { const r = await capi<{ id: string }>("/registers/fees/", { body: b }); done(); navigate(recordPath("provider_fee", r.id)); }} />}
          </div>
        );
      }}
    </Shell>
  );
}

// --------------------------------------------------------------------------- //
// Technical asset
// --------------------------------------------------------------------------- //
export function AssetRecord({ id }: { id: string }) {
  const { L, lang, may, lab } = useReg();
  const inv = useInvalidate();
  const [reveal, setReveal] = useState(false);
  const [edit, setEdit] = useState(false);
  const [ev, setEv] = useState<string | null>(null);
  const path = `/registers/assets/${id}/${reveal ? "?reveal=1" : ""}`;
  return (
    <Shell section="assets" path={path}>
      {(a, reload) => {
        const done = () => { reload(); inv(); };
        const events = (a.events as Rec[]) ?? [];
        const rights = (a.rights as { id: string; title: string; title_ar: string; status: string }[]) ?? [];
        const alerts = (a.alerts as Rec[]) ?? [];
        return (
          <div>
            <Back to="/control/registers/assets" label={L("Technical assets", "الأصول التقنية")} />
            <PageHeader code="M18-S1" title={lang === "ar" ? String(a.name_ar || a.name) : String(a.name)}
              intro={<span className="inline-flex flex-wrap items-center gap-2"><RefChip v={a.ref} /><StatusBadge value={String(a.status)} label={lab("ASSET_STATUS", a.status)} /><StatusBadge value={String(a.renewal_state)} label={lab("RENEWAL_STATE", a.renewal_state)} />{a.monthly_usd ? <span dir="ltr" className="text-[12.5px] text-cc-mist-500">{fmtMoneyIn(a.monthly_usd, "USD")} / {L("month", "شهر")}</span> : null}</span>}
              actions={may("assets", "edit") && <>
                <Btn onClick={() => setEv("renewed")}><RotateCcw className="h-4 w-4" />{L("Record renewal / change", "تسجيل تجديد / تغيير")}</Btn>
                <Btn onClick={() => { if (!reveal) setReveal(true); setEdit(true); }}><Pencil className="h-4 w-4" />{L("Edit", "تعديل")}</Btn>
              </>} />
            <Card className="mb-5"><DetailsGrid specs={ASSET} record={a} />
              {may("assets", "edit") && !reveal && (
                <button className="mt-3 inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-cc-green-700" onClick={() => setReveal(true)}>
                  <Eye className="h-3.5 w-3.5" />{L("Show where the secrets are kept (logged)", "إظهار مكان حفظ الأسرار (يُسجَّل)")}
                </button>
              )}
            </Card>
            {alerts.length > 0 && (
              <Card className="mb-5" title={L("Open alerts", "تنبيهات مفتوحة")}>
                <ul className="space-y-1 text-[13px]">{alerts.map((x) => <li key={x.id}><StatusBadge value={Number(x.days_before) < 0 ? "overdue" : "due"} label={lab("ALERT_KIND", x.kind)} /> {fmtDate(x.due_on)}{Number(x.days_before) >= 0 ? ` · ${L(`${x.days_before} days before`, `قبل ${x.days_before} يوماً`)}` : ` · ${L("overdue", "متأخر")}`}</li>)}</ul>
              </Card>
            )}
            <div className="mb-5 grid gap-5 lg:grid-cols-2">
              <Card title={L("Changes, renewals & tests", "التغييرات والتجديدات والاختبارات")}>
                <Timeline items={events.map((e) => ({
                  at: String(e.created_at ?? e.happened_on), who: String(e.created_by_label ?? ""),
                  what: <>{lab("EVENT", e.kind)} · {fmtDate(e.happened_on)}{e.amount ? <span dir="ltr"> · {fmtMoneyIn(e.amount, String(e.currency))}</span> : null}{e.expense ? <> · <Link className="text-cc-green-700 underline" to={recordPath("expense", String(e.expense))}>{String(e.expense_label)}</Link></> : null}</>,
                  note: [e.new_renewal_date && `${L("next renewal", "التجديد القادم")} ${fmtDate(e.new_renewal_date)}`, e.restore_result && lab("RESTORE", e.restore_result), e.note].filter(Boolean).join(" · "),
                }))} />
              </Card>
              <Card title={L("Rights over this asset", "الحقوق على هذا الأصل")}>
                {!rights.length ? <Empty>{L("No rights record yet.", "لا يوجد سجل حق بعد.")}</Empty> : (
                  <ul className="space-y-1.5 text-[13px]">{rights.map((r) => <li key={r.id}><Link className="font-semibold text-cc-green-700 underline" to={recordPath("right_record", r.id)}>{lang === "ar" ? r.title_ar || r.title : r.title}</Link> <StatusBadge value={r.status} label={lab("RIGHT_STATUS", r.status)} /></li>)}</ul>
                )}
              </Card>
            </div>
            <DocumentsPanel recordType="asset" recordId={id} docs={a.documents as never} refresh={reload} suggested="contract" />
            {edit && reveal && <RecordForm open onClose={() => setEdit(false)} wide title={L("Edit asset", "تعديل الأصل")} specs={ASSET} initial={a}
              submit={async (b) => { await capi(`/registers/assets/${id}/`, { method: "PATCH", body: b }); done(); }} />}
            {ev && <RecordForm open onClose={() => setEv(null)} title={L("Record a renewal, change or test", "تسجيل تجديد أو تغيير أو اختبار")} specs={EVENT}
              initial={{ id: "", kind: ev, currency: a.currency || "USD", happened_on: new Date().toISOString().slice(0, 10), amount: a.cost }}
              submit={async (b) => { await capi(`/registers/assets/${id}/events/`, { body: b }); done(); }} />}
          </div>
        );
      }}
    </Shell>
  );
}

// --------------------------------------------------------------------------- //
// Expense
// --------------------------------------------------------------------------- //
const show = (v: unknown): string => (v === null || v === undefined || v === "" ? "—" : typeof v === "object" ? Object.values(v as object).filter(Boolean).join(" · ") : String(v));

interface Allocation { platform_label: string; platform_label_ar: string; legal_entity_label: string; legal_entity_label_ar: string; percent: string; amount: string }

export function ExpenseRecord({ id }: { id: string }) {
  const { L, lang, may, lab, m } = useReg();
  const inv = useInvalidate();
  const [edit, setEdit] = useState(false);
  const [act, setAct] = useState<null | "approve" | "reject" | "return" | "cancel">(null);
  const [pay, setPay] = useState(false);
  const [revPay, setRevPay] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Shell section="expenses" path={`/registers/expenses/${id}/`}>
      {(e, reload) => {
        const done = () => { reload(); inv(); };
        const st = String(e.status);
        const ccy = String(e.currency || "USD");
        const allocations = (e.allocations as Allocation[]) ?? [];
        const payments = (e.payments as Rec[]) ?? [];
        const run = async (action: string, note = "") => {
          setBusy(true);
          try { await capi(`/registers/expenses/${id}/${action}/`, { body: { note, reason: note } }); done(); } catch (err) { toast.error(errorMessage(err)); throw err; } finally { setBusy(false); }
        };
        const history = [
          ...((e.decisions as Rec[]) ?? []).map((d) => ({ at: String(d.at), who: String(d.by_label ?? ""), what: lab("DECISION", d.action), note: String(d.note ?? "") })),
          ...((e.corrections as Rec[]) ?? []).map((c) => ({ at: String(c.at), who: String(c.by_label ?? ""), what: L("Corrected", "تصحيح"), note: `${String(c.reason ?? "")}${c.changes ? `\n${Object.entries(c.changes as Record<string, { before: unknown; after: unknown }>).map(([k, v]) => `${k}: ${show(v?.before)} → ${show(v?.after)}`).join("\n")}` : ""}` })),
        ].sort((a, b) => a.at.localeCompare(b.at));
        const rule = e.approval_rule as { roles: string[]; roles_ar: string[]; separate_maker: boolean } | null;
        return (
          <div>
            <Back to="/control/registers/expenses" label={L("Expenses", "المصروفات")} />
            <PageHeader code="M19-S1" title={String(e.description ?? "")}
              intro={<span className="inline-flex flex-wrap items-center gap-2"><RefChip v={e.number} /><StatusBadge value={st} label={lab("EXPENSE_STATUS", st)} /><b dir="ltr" className="cc-num">{fmtMoneyIn(e.total, ccy)}</b>{Number(e.remaining) > 0 && ["approved", "partly_paid"].includes(st) && <span className="text-[12.5px] text-cc-mist-500">{L("remaining", "المتبقي")} <span dir="ltr">{fmtMoneyIn(e.remaining, ccy)}</span>{e.due_date ? ` · ${L("due", "يستحق")} ${fmtDate(e.due_date)}` : ""}</span>}</span>}
              actions={<>
                {may("expenses", "edit") && st === "draft" && <Btn variant="primary" disabled={busy} onClick={() => run("submit").catch(() => {})}><Send className="h-4 w-4" />{L("Submit for approval", "إرسال للاعتماد")}</Btn>}
                {may("expenses", "approve") && st === "in_review" && <>
                  <Btn variant="accent" disabled={busy || !e.can_approve} title={String(e.approve_blocked || "")} onClick={() => setAct("approve")}><CheckCircle2 className="h-4 w-4" />{L("Approve", "اعتماد")}</Btn>
                  <Btn disabled={busy} onClick={() => setAct("return")}><Undo2 className="h-4 w-4" />{L("Return", "إعادة للتعديل")}</Btn>
                  <Btn disabled={busy} onClick={() => setAct("reject")}><XCircle className="h-4 w-4" />{L("Reject", "رفض")}</Btn>
                </>}
                {may("expenses", "edit") && ["approved", "partly_paid"].includes(st) && Number(e.remaining) > 0 && <Btn variant="primary" onClick={() => setPay(true)}><Plus className="h-4 w-4" />{L("Record payment", "تسجيل دفعة")}</Btn>}
                {may("expenses", "edit") && !["cancelled", "rejected"].includes(st) && <Btn onClick={() => setEdit(true)}><Pencil className="h-4 w-4" />{["draft", "in_review"].includes(st) ? L("Edit", "تعديل") : L("Correct", "تصحيح")}</Btn>}
                {!["cancelled", "rejected", "paid"].includes(st) && !payments.length && (may("expenses", ["draft", "in_review"].includes(st) ? "edit" : "approve")) && <Btn variant="ghost" onClick={() => setAct("cancel")}><Ban className="h-4 w-4" />{L("Cancel", "إلغاء")}</Btn>}
              </>} />
            {st === "in_review" && may("expenses", "approve") && !e.can_approve && e.approve_blocked ? (
              <div className="mb-4 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-[13px] text-amber-800">{String(e.approve_blocked)}</div>
            ) : null}
            {rule && st === "in_review" && <p className="mb-4 text-[12.5px] text-cc-mist-500">{L(`Approved by: ${rule.roles.join(", ") || "any approver"}${rule.separate_maker ? " — not by whoever entered or requested it" : ""}.`, `يعتمده: ${(rule.roles_ar.length ? rule.roles_ar : rule.roles).join("، ") || "أي معتمد"}${rule.separate_maker ? " — وليس من أدخله أو طلبه" : ""}.`)}</p>}
            <Card className="mb-5"><DetailsGrid specs={EXPENSE} record={e} /></Card>
            <div className="mb-5 grid gap-5 lg:grid-cols-2">
              <Card title={L("Split across platforms & entities", "التوزيع على المنصات والكيانات")} subtitle={e.allocation_basis ? `${L("Basis", "الأساس")}: ${String(e.allocation_basis)}` : undefined}>
                {!allocations.length ? <Empty>{L("Not split.", "غير موزع.")}</Empty> : (
                  <table className="w-full text-[13px]"><tbody>
                    {allocations.map((a, i) => (
                      <tr key={i} className="border-b border-cc-mist-100 last:border-0">
                        <td className="py-1.5">{(lang === "ar" ? a.platform_label_ar : a.platform_label) || "—"}</td>
                        <td>{(lang === "ar" ? a.legal_entity_label_ar : a.legal_entity_label) || "—"}</td>
                        <td dir="ltr" className="text-end">{Number(a.percent)}%</td>
                        <td dir="ltr" className="cc-num text-end">{fmtMoneyIn(a.amount, ccy)}</td>
                      </tr>
                    ))}
                  </tbody></table>
                )}
              </Card>
              <Card title={L("Payments", "الدفعات")}>
                {!payments.length ? <Empty>{L("No payment yet.", "لا توجد دفعات بعد.")}</Empty> : (
                  <ul className="divide-y divide-cc-mist-100 text-[13px]">
                    {payments.map((p) => (
                      <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                        <div>
                          <b dir="ltr" className="cc-num">{fmtMoneyIn(p.amount, ccy)}</b> · {fmtDate(p.paid_on)} · {lab("METHOD", p.method)}{p.reference ? ` · ${String(p.reference)}` : ""}
                        </div>
                        {may("expenses", "approve") && <Btn size="sm" variant="ghost" onClick={() => setRevPay(p.id)}><Undo2 className="h-3.5 w-3.5" />{L("Reverse", "عكس")}</Btn>}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
            {(((e.fees as unknown[]) ?? []).length > 0 || ((e.asset_events as unknown[]) ?? []).length > 0) && (
              <Card className="mb-5" title={L("Where it comes from", "مصدره")}>
                <ul className="space-y-1 text-[13px]">
                  {((e.fees as { id: string; ref: string; provider: string; total: string; currency: string }[]) ?? []).map((x) => <li key={x.id}>{L("Provider fee", "رسم مزود")} <Link className="font-semibold text-cc-green-700 underline" to={recordPath("provider_fee", x.id)}>{x.ref}</Link> · {x.provider} · <span dir="ltr">{fmtMoneyIn(x.total, x.currency)}</span></li>)}
                  {((e.asset_events as { id: string; asset: string; kind: string; happened_on: string }[]) ?? []).map((x, i) => <li key={i}>{lab("EVENT", x.kind)} · <Link className="font-semibold text-cc-green-700 underline" to={recordPath("tech_asset", x.id)}>{x.asset}</Link> · {fmtDate(x.happened_on)}</li>)}
                </ul>
              </Card>
            )}
            <div className="mb-5"><DocumentsPanel recordType="expense" recordId={id} docs={e.documents as never} refresh={reload} suggested="invoice" /></div>
            <Card title={L("Decisions & corrections", "القرارات والتصحيحات")}><Timeline items={history} /></Card>
            {edit && <ExpenseForm initial={e} path={`/registers/expenses/${id}/`} reason={!["draft", "in_review"].includes(st)} onClose={() => setEdit(false)} onSaved={() => done()} />}
            <ReasonDialog open={!!act} onClose={() => setAct(null)} required={act !== "approve"} danger={act === "reject" || act === "cancel"}
              title={act === "approve" ? L("Approve the expense", "اعتماد المصروف") : act === "reject" ? L("Reject the expense", "رفض المصروف") : act === "return" ? L("Return for changes", "إعادة للتعديل") : L("Cancel the expense", "إلغاء المصروف")}
              label={act === "approve" ? L("Note (optional)", "ملاحظة (اختيارية)") : L("Reason", "السبب")}
              confirm={act === "approve" ? ["Approve", "اعتماد"] : act === "reject" ? ["Reject", "رفض"] : act === "return" ? ["Return", "إعادة"] : ["Cancel the expense", "إلغاء المصروف"]}
              run={(note) => run(act!, note)} />
            <ReasonDialog open={!!revPay} onClose={() => setRevPay(null)} required danger title={L("Reverse the payment", "عكس الدفعة")} label={L("Reason", "السبب")}
              run={async (reason) => { await capi(`/registers/expenses/${id}/payments/${revPay}/reverse/`, { body: { reason } }); done(); }} />
            {pay && <RecordForm open onClose={() => setPay(false)} title={L("Record a payment", "تسجيل دفعة")}
              specs={[
                { key: "amount", en: "Amount", ar: "المبلغ", type: "money", required: true, hint: [`Remaining ${fmtMoneyIn(e.remaining, ccy)}`, `المتبقي ${fmtMoneyIn(e.remaining, ccy)}`] },
                { key: "paid_on", en: "Paid on", ar: "تاريخ الدفع", type: "date", required: true },
                { key: "method", en: "Method", ar: "الوسيلة", type: { choice: "METHOD" } },
                { key: "reference", en: "Reference", ar: "المرجع", type: "text" },
                { key: "account_text", en: "Paid from (account)", ar: "مدفوع من (الحساب)", type: "text" },
                { key: "note", en: "Note", ar: "ملاحظة", type: "text", wide: true },
              ]}
              initial={{ id: "", amount: e.remaining, paid_on: new Date().toISOString().slice(0, 10), method: e.payment_method || "bank_transfer", currency: ccy }}
              submit={async (b) => { await capi(`/registers/expenses/${id}/payments/`, { body: b }); done(); toast.success(L("Payment recorded — attach the proof of payment below.", "تم تسجيل الدفعة — أرفق إثبات السداد بالأسفل.")); }} />}
            <span className="hidden">{m?.accounts.length}</span>
          </div>
        );
      }}
    </Shell>
  );
}

// --------------------------------------------------------------------------- //
// Rights record
// --------------------------------------------------------------------------- //
export function RightRecordPage({ id }: { id: string }) {
  const { L, lang, may, lab } = useReg();
  const inv = useInvalidate();
  const [edit, setEdit] = useState(false);
  const [act, setAct] = useState<null | "approve" | "return">(null);
  return (
    <Shell section="rights" path={`/registers/rights/${id}/`}>
      {(r, reload) => {
        const done = () => { reload(); inv(); };
        const st = String(r.status);
        const comp = r.completeness as { state: string; items: { doc_type: string; state: string }[] };
        const run = async (action: string, note = "") => { await capi(`/registers/rights/${id}/${action}/`, { body: { note } }); done(); };
        return (
          <div>
            <Back to="/control/registers/rights" label={L("Ownership & rights", "الملكية والحقوق")} />
            <PageHeader code="M20-S1" title={lang === "ar" ? String(r.title_ar || r.title) : String(r.title)}
              intro={<span className="inline-flex flex-wrap items-center gap-2"><RefChip v={r.ref} /><StatusBadge value={st} label={lab("RIGHT_STATUS", st)} /><StatusBadge value={comp.state === "complete" ? "complete" : comp.state === "no_list" ? "neutral" : "missing"} label={lab("COMPLETENESS", comp.state)} />{lab("RIGHT_TYPE", r.right_type)}</span>}
              actions={<>
                {may("rights", "edit") && ["draft", "rejected", "expired"].includes(st) && <Btn variant="primary" onClick={() => run("submit").catch((e) => toast.error(errorMessage(e)))}><Send className="h-4 w-4" />{L("Send for review", "إرسال للمراجعة")}</Btn>}
                {may("rights", "approve") && st === "pending_review" && <>
                  <Btn variant="accent" onClick={() => setAct("approve")}><CheckCircle2 className="h-4 w-4" />{L("Approve", "اعتماد")}</Btn>
                  <Btn onClick={() => setAct("return")}><Undo2 className="h-4 w-4" />{L("Return", "إعادة")}</Btn>
                </>}
                {may("rights", "edit") && <Btn onClick={() => setEdit(true)}><Pencil className="h-4 w-4" />{L("Edit", "تعديل")}</Btn>}
              </>} />
            <Card className="mb-5" title={L("File completeness", "اكتمال الملف")}
              subtitle={L("Each required document must be uploaded, approved by a reviewer and in force. A new version of a document needs approving again.", "كل مستند مطلوب يجب أن يُرفع ويعتمده مراجع ويكون سارياً. الإصدار الجديد من المستند يحتاج اعتماداً من جديد.")}>
              {!comp.items.length ? <Empty>{L("No required documents are set for this record — edit it to list them.", "لم تُحدد مستندات مطلوبة لهذا السجل — عدّله لتحديدها.")}</Empty> : (
                <div className="flex flex-wrap gap-2">
                  {comp.items.map((i) => (
                    <span key={i.doc_type} className="inline-flex items-center gap-1.5 rounded-xl border border-cc-mist-200 bg-white px-3 py-1.5 text-[12.5px]">
                      {lab("DOC_TYPE", i.doc_type)} <StatusBadge value={i.state === "ok" ? "approved" : i.state} label={lab("COMPLETENESS", i.state)} />
                    </span>
                  ))}
                </div>
              )}
            </Card>
            <Card className="mb-5"><DetailsGrid specs={RIGHT} record={r} /></Card>
            <DocumentsPanel recordType="right" recordId={id} docs={r.documents as never} refresh={reload} suggested={(r.required_documents as string[] | undefined)?.[0] ?? "ownership_proof"} />
            {r.asset_documents && ((r.asset_documents as Docs).items ?? []).length > 0 ? (
              <p className="mt-3 text-[12.5px] text-cc-mist-500">{L(`The linked asset holds ${(r.asset_documents as Docs).items.length} more document(s).`, `الأصل المرتبط يحمل ${(r.asset_documents as Docs).items.length} مستند آخر.`)} <Link className="text-cc-green-700 underline" to={recordPath("tech_asset", String(r.asset))}>{L("Open the asset", "فتح الأصل")}</Link></p>
            ) : null}
            {edit && <RecordForm open onClose={() => setEdit(false)} wide title={L("Edit rights record", "تعديل سجل الحق")} specs={RIGHT} initial={r}
              submit={async (b) => { await capi(`/registers/rights/${id}/`, { method: "PATCH", body: b }); done(); }} />}
            <ReasonDialog open={!!act} onClose={() => setAct(null)} required={act === "return"}
              title={act === "approve" ? L("Approve the record", "اعتماد السجل") : L("Return for completion", "إعادة للاستكمال")}
              label={act === "approve" ? L("Note (optional)", "ملاحظة (اختيارية)") : L("What is missing", "ما الناقص")}
              run={(note) => run(act!, note)} />
          </div>
        );
      }}
    </Shell>
  );
}

const PAGES: Record<string, (p: { id: string }) => JSX.Element> = {
  provider: ProviderRecord, provider_fee: FeeRecord, tech_asset: AssetRecord, expense: ExpenseRecord, right_record: RightRecordPage,
};

/** The register record for an entity, or null when the entity is not a register's. */
export function registerRecord(entity: string | undefined, id: string | undefined) {
  const P = entity ? PAGES[entity] : undefined;
  return P && id ? <P id={id} /> : null;
}
export const REGISTER_ENTITIES = Object.keys(PAGES);
export type { RecordType };
