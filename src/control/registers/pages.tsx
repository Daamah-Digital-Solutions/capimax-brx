// The registers' screens (M17 provider fees & subscriptions · M18 technical assets & renewals ·
// M19 expenses & documents · M20 ownership & rights): lists over the same datasets as every other
// Control Center list — search, filters, totals, grouping and export included.
import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BellRing, CheckCircle2, Download, FileSpreadsheet, FileUp, Loader2, PackageOpen, Plus, RefreshCw, Upload, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { capi, cdownload, cupload, errorMessage } from "../api";
import { recordPath } from "../drill";
import { fmtMoney, fmtNumber } from "../format";
import { DataTable } from "../components/DataTable";
import { Btn, BtnLink, Card, Empty, Field, Loading, PageHeader, Tabs } from "../components/Page";
import type { QueryParams, Row } from "../types";
import { Figure, NoAccess, ReasonDialog, RecordForm, useInvalidate, useReg, type Section } from "./shared";
import { ASSET, EXPENSE, FEE, PROVIDER, RECURRING, RIGHT } from "./specs";

interface TabDef { key: string; dataset: string; en: string; ar: string; params?: QueryParams; actions?: (row: Row, refresh: () => void) => React.ReactNode }

/** The record page of a document's or an alert's record. */
export const ENTITY_OF: Record<string, string> = { provider: "provider", fee: "provider_fee", asset: "tech_asset", expense: "expense", right: "right_record" };
const SECTION_OF_TYPE: Record<string, Section> = { provider: "fees", fee: "fees", asset: "assets", expense: "expenses", right: "rights" };

function useOpenRecord() {
  const navigate = useNavigate();
  return (row: Row) => {
    const e = ENTITY_OF[String(row.record_type ?? "")];
    if (e && row._open) navigate(recordPath(e, String(row._open)));
  };
}

function TabbedLists({ tabs, initialTab, onRowClick }: { tabs: TabDef[]; initialTab?: string; onRowClick?: (row: Row) => void }) {
  const { L } = useReg();
  const [tab, setTab] = useState(initialTab ?? tabs[0].key);
  const cur = tabs.find((t) => t.key === tab) ?? tabs[0];
  return (
    <>
      {tabs.length > 1 && <Tabs items={tabs.map((t) => ({ key: t.key, label: L(t.en, t.ar) }))} value={tab} onChange={setTab} />}
      <DataTable key={cur.key} dataset={cur.dataset} initial={cur.params} rowActions={cur.actions} onRowClick={onRowClick} />
    </>
  );
}

function Guard({ section, children }: { section: Section; children: React.ReactNode }) {
  const { meta, may } = useReg();
  if (meta.isLoading) return <Loading />;
  if (!may(section)) return <NoAccess />;
  return <>{children}</>;
}

// --------------------------------------------------------------------------- //
// M17 — provider fees & subscriptions
// --------------------------------------------------------------------------- //
export function FeesPage() {
  const { L, may } = useReg();
  const navigate = useNavigate();
  const inv = useInvalidate();
  const [form, setForm] = useState(false);
  return (
    <div>
      <PageHeader code="M17-S1" title={L("Provider fees", "رسوم مزودي الخدمات")}
        intro={L("Every fee, invoice line and subscription charge from a provider — and every refund, settlement and reversal of one — with its operation, its payment state and its documents. A fee booked as an expense is counted once, through the expense.",
          "كل رسم وبند فاتورة ورسم اشتراك من مزود — وكل استرداد أو تسوية أو عكس له — مع عمليته وحالة سداده ومستنداته. الرسم المسجل كمصروف يُحتسب مرة واحدة من خلال المصروف.")}
        actions={may("fees", "edit") && <>
          <BtnLink to="/control/registers/fees/import"><Upload className="h-4 w-4" />{L("Import", "استيراد")}</BtnLink>
          <Btn variant="primary" onClick={() => setForm(true)}><Plus className="h-4 w-4" />{L("New fee", "رسم جديد")}</Btn>
        </>} />
      <Guard section="fees">
        <TabbedLists tabs={[
          { key: "all", dataset: "provider_fees", en: "All fees", ar: "كل الرسوم" },
          { key: "unpaid", dataset: "provider_fees", en: "Not paid yet", ar: "غير مسددة", params: { filters: { unpaid: true } } },
          { key: "counted", dataset: "provider_fees", en: "Counted as provider costs", ar: "المحتسبة تكاليف مزودين", params: { filters: { counted: true } } },
          { key: "no_rate", dataset: "provider_fees", en: "Without a USD rate", ar: "بلا سعر صرف للدولار", params: { filters: { no_rate: true } } },
        ]} />
      </Guard>
      {form && <RecordForm open onClose={() => setForm(false)} title={L("New provider fee", "رسم مزود جديد")} wide
        specs={FEE} initial={{ id: "", kind: "charge", currency: "USD", payment_status: "unpaid", occurred_on: new Date().toISOString().slice(0, 10) }}
        submit={async (b) => { const r = await capi<{ id: string }>("/registers/fees/", { body: b }); inv(); navigate(recordPath("provider_fee", r.id)); }} />}
    </div>
  );
}

export function ProvidersPage() {
  const { L, may } = useReg();
  const navigate = useNavigate();
  const inv = useInvalidate();
  const [form, setForm] = useState(false);
  return (
    <div>
      <PageHeader code="M17-S2" title={L("Providers, services & agreed prices", "المزودون والخدمات والأسعار المتفق عليها")}
        intro={L("Payment gateways, identity checks, banks, hosting, software and AI — each provider with its services, how each is charged and the agreed price with the date it takes effect. Providers and categories can be added at any time.",
          "بوابات الدفع والتحقق من الهوية والبنوك والاستضافة والبرامج والذكاء الاصطناعي — كل مزود بخدماته وأساس احتساب كل خدمة والسعر المتفق عليه وتاريخ سريانه. يمكن إضافة مزودين وتصنيفات في أي وقت.")}
        actions={may("fees", "edit") && <Btn variant="primary" onClick={() => setForm(true)}><Plus className="h-4 w-4" />{L("New provider", "مزود جديد")}</Btn>} />
      <Guard section="fees">
        <TabbedLists tabs={[
          { key: "providers", dataset: "providers", en: "Providers", ar: "المزودون" },
          { key: "services", dataset: "provider_services", en: "Services & prices", ar: "الخدمات والأسعار" },
        ]} />
      </Guard>
      {form && <RecordForm open onClose={() => setForm(false)} title={L("New provider", "مزود جديد")} specs={PROVIDER} initial={{ id: "", is_active: true }}
        submit={async (b) => { const r = await capi<{ id: string }>("/registers/providers/", { body: b }); inv(); navigate(recordPath("provider", r.id)); }} />}
    </div>
  );
}

interface ImportResult { batch: string | null; created: number; skipped: { line: number; reference: string }[]; errors: { line: number; error: string }[]; dry_run: boolean }

export function FeeImportPage() {
  const { L, may, m } = useReg();
  const inv = useInvalidate();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [res, setRes] = useState<ImportResult | null>(null);
  const [busy, setBusy] = useState("");
  const [since, setSince] = useState("");
  const stripe = m?.providers.find((p) => p.integration === "stripe");
  const run = async (dry: boolean) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("dry_run", dry ? "true" : "false");
    setBusy(dry ? "check" : "import");
    try {
      const r = await cupload<ImportResult>("/registers/fees/import/", fd);
      setRes(r);
      if (!dry) { inv(); toast.success(L(`${r.created} fee(s) recorded.`, `تم تسجيل ${r.created} رسم.`)); }
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(""); }
  };
  const gateways = async () => {
    setBusy("gw");
    try {
      const r = await capi<{ created: number; skipped: number; errors?: string[]; note?: string }>("/registers/fees/import/gateways/", { body: { since: since || null } });
      inv();
      toast.success(L(`Read from the gateway: ${r.created} new, ${r.skipped} already recorded.`, `قُرئ من البوابة: ${r.created} جديد، و${r.skipped} مسجل من قبل.`));
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(""); }
  };
  return (
    <div>
      <PageHeader code="M17-S3" title={L("Import fees", "استيراد الرسوم")}
        intro={L("Automatically from the gateways that allow it (Stripe), or from a provider's statement as a CSV file. Each line's reference is recorded once — a line already imported is skipped, never counted twice.",
          "آلياً من البوابات التي تتيح ذلك (Stripe)، أو من كشف المزود كملف CSV. مرجع كل سطر يُسجل مرة واحدة — السطر المستورد من قبل يُتخطى ولا يُحتسب مرتين.")} />
      <Guard section="fees">
        {!may("fees", "edit") ? <NoAccess /> : (
          <div className="grid gap-5 lg:grid-cols-2">
            <Card title={L("From a file (CSV)", "من ملف (CSV)")} subtitle={L(`Columns: ${(m?.import_columns ?? []).join(", ")}`, `الأعمدة: ${(m?.import_columns ?? []).join("، ")}`)}
              actions={<Btn size="sm" onClick={() => cdownload("/registers/fees/import/template/", "provider-fees-template.csv")}><FileSpreadsheet className="h-4 w-4" />{L("Template", "النموذج")}</Btn>}>
              <input ref={fileRef} type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setRes(null); e.target.value = ""; }} />
              <div className="flex flex-wrap items-center gap-2">
                <Btn onClick={() => fileRef.current?.click()}><FileUp className="h-4 w-4" />{file ? file.name : L("Choose the file", "اختر الملف")}</Btn>
                <Btn disabled={!file || !!busy} onClick={() => run(true)}>{busy === "check" && <Loader2 className="h-4 w-4 animate-spin" />}{L("Check first", "فحص أولاً")}</Btn>
                <Btn variant="primary" disabled={!file || !!busy} onClick={() => run(false)}>{busy === "import" && <Loader2 className="h-4 w-4 animate-spin" />}{L("Import", "استيراد")}</Btn>
              </div>
              {res && (
                <div className="mt-4 space-y-2 text-[13px]">
                  <div className="flex flex-wrap gap-4">
                    <span className="inline-flex items-center gap-1 text-cc-green-700"><CheckCircle2 className="h-4 w-4" />{res.dry_run ? L(`${res.created} line(s) ready`, `${res.created} سطر جاهز`) : L(`${res.created} recorded`, `تم تسجيل ${res.created}`)}</span>
                    <span className="text-cc-mist-600">{L(`${res.skipped.length} already recorded (skipped)`, `${res.skipped.length} مسجل من قبل (تُخطّي)`)}</span>
                    <span className="inline-flex items-center gap-1 text-cc-red-600"><XCircle className="h-4 w-4" />{L(`${res.errors.length} refused`, `${res.errors.length} مرفوض`)}</span>
                  </div>
                  {res.errors.length > 0 && <ul className="max-h-56 overflow-y-auto rounded-xl bg-cc-red-100/50 p-3 text-[12.5px] text-cc-red-600">{res.errors.map((e, i) => <li key={i}>{L("Line", "السطر")} {e.line}: {e.error}</li>)}</ul>}
                </div>
              )}
            </Card>
            <Card title={L("From the gateways", "من البوابات")} subtitle={L("Stripe: the processing fee of each card payment is read from Stripe and recorded once, linked to its payment, investor and property. NOWPayments, PayPal, Sumsub and banks: import their statements as a file.",
              "Stripe: رسم معالجة كل دفعة بطاقة يُقرأ من Stripe ويُسجل مرة واحدة مربوطاً بدفعته ومستثمره وعقاره. NOWPayments وPayPal وSumsub والبنوك: استورد كشوفها كملف.")}>
              {stripe ? (
                <div className="flex flex-wrap items-end gap-2">
                  <Field label={L("Payments since (optional)", "المدفوعات منذ (اختياري)")}><Input type="date" dir="ltr" value={since} onChange={(e) => setSince(e.target.value)} className="w-44 bg-white" /></Field>
                  <Btn variant="primary" disabled={!!busy} onClick={gateways}>{busy === "gw" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}{L("Read Stripe fees", "قراءة رسوم Stripe")}</Btn>
                </div>
              ) : <Empty>{L("No provider is set to import from Stripe.", "لا يوجد مزود مضبوط للاستيراد من Stripe.")}</Empty>}
            </Card>
          </div>
        )}
      </Guard>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// M18 — technical assets & renewals
// --------------------------------------------------------------------------- //
interface Commitments { monthly_usd: string; annual_usd: string; assets: number; due_soon: number; overdue: number; without_rate: number }

function CommitmentCards() {
  const { L } = useReg();
  const q = useQuery({ queryKey: ["control", "registers", "commitments"], queryFn: () => capi<Commitments>("/registers/assets/commitments/") });
  if (!q.data) return null;
  const c = q.data;
  return (
    <div className="mb-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <Figure label={L("Monthly technical commitments", "الالتزامات التقنية الشهرية")} value={fmtMoney(c.monthly_usd)} hint={L("USD, subscriptions in force", "دولار، الاشتراكات السارية")} />
      <Figure label={L("Annual technical commitments", "الالتزامات التقنية السنوية")} value={fmtMoney(c.annual_usd)} hint={L("USD", "دولار")} />
      <Figure label={L("Renewals due within 30 days", "تجديدات تستحق خلال 30 يوماً")} value={fmtNumber(c.due_soon)} tone={c.due_soon ? "wait" : undefined} />
      <Figure label={L("Overdue renewals", "تجديدات متأخرة")} value={fmtNumber(c.overdue)} tone={c.overdue ? "bad" : undefined} />
    </div>
  );
}

export function AssetsPage() {
  const { L, may } = useReg();
  const navigate = useNavigate();
  const inv = useInvalidate();
  const [form, setForm] = useState(false);
  return (
    <div>
      <PageHeader code="M18-S1" title={L("Technical assets & services", "الأصول والخدمات التقنية")}
        intro={L("The central register of what the platforms run on — domains, servers, hosting, databases, storage, backups, e-mail, software, development, maintenance, AI, certificates and licences — with owner, admins, dates, cost, renewal and backup. Passwords and keys stay in the secrets vault: only where they are kept and who may access them is recorded here.",
          "السجل المركزي لما تعمل عليه المنصات — النطاقات والخوادم والاستضافة وقواعد البيانات والتخزين والنسخ الاحتياطي والبريد والبرامج والتطوير والصيانة والذكاء الاصطناعي والشهادات والتراخيص — بالمسؤول وأصحاب الصلاحيات والتواريخ والتكلفة والتجديد والنسخ الاحتياطي. كلمات المرور والمفاتيح تبقى في خزنة الأسرار: يُسجل هنا مكان حفظها ومن يحق له الوصول إليها فقط.")}
        actions={may("assets", "edit") && <Btn variant="primary" onClick={() => setForm(true)}><Plus className="h-4 w-4" />{L("New asset", "أصل جديد")}</Btn>} />
      <Guard section="assets">
        <CommitmentCards />
        <TabbedLists tabs={[
          { key: "all", dataset: "tech_assets", en: "All", ar: "الكل" },
          { key: "due", dataset: "tech_assets", en: "Due within 30 days", ar: "تستحق خلال 30 يوماً", params: { filters: { due_soon: true } } },
          { key: "overdue", dataset: "tech_assets", en: "Overdue", ar: "متأخرة", params: { filters: { overdue: true } } },
          { key: "backups", dataset: "tech_assets", en: "Backups never restore-tested", ar: "نسخ لم تُختبر استعادتها", params: { filters: { no_restore_test: true } } },
          { key: "events", dataset: "asset_events", en: "Changes & renewals log", ar: "سجل التغييرات والتجديدات" },
        ]} />
      </Guard>
      {form && <RecordForm open onClose={() => setForm(false)} title={L("New technical asset", "أصل تقني جديد")} wide specs={ASSET}
        initial={{ id: "", currency: "USD", status: "active", criticality: "medium", billing_cycle: "annual" }}
        submit={async (b) => { const r = await capi<{ id: string }>("/registers/assets/", { body: b }); inv(); navigate(recordPath("tech_asset", r.id)); }} />}
    </div>
  );
}

export function AlertsPage() {
  const { L, may } = useReg();
  const inv = useInvalidate();
  const openRecord = useOpenRecord();
  const [busy, setBusy] = useState(false);
  const [close, setClose] = useState<{ id: string; status: "done" | "dismissed" } | null>(null);
  const anyEdit = (["fees", "assets", "expenses", "rights"] as Section[]).some((s) => may(s, "edit"));
  const anyView = (["fees", "assets", "expenses", "rights"] as Section[]).some((s) => may(s));
  const actions = (row: Row) => {
    if (row.status !== "open") return null;
    const sec = SECTION_OF_TYPE[String(row.record_type ?? "")];
    if (sec && !may(sec, "edit")) return null;
    return (
      <div className="flex gap-1">
        <Btn size="sm" variant="accent" onClick={(e) => { e.stopPropagation(); setClose({ id: row._id, status: "done" }); }}>{L("Done", "تم")}</Btn>
        <Btn size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); setClose({ id: row._id, status: "dismissed" }); }}>{L("Dismiss", "استبعاد")}</Btn>
      </div>
    );
  };
  return (
    <div>
      <PageHeader code="M18-S2" title={L("Renewal & expiry alerts", "تنبيهات التجديد والانتهاء")}
        intro={L("Raised before each renewal, service end, right or document expiry and expense due date — at the reminders set for each record (30, 15 and 7 days by default) — and for incomplete rights files. Each alert is e-mailed once to its follow-up person; it closes itself when its reason goes (the renewal is recorded, the document replaced).",
          "تُطلق قبل كل تجديد وانتهاء خدمة وانتهاء حق أو مستند واستحقاق مصروف — في مواعيد التذكير المضبوطة لكل سجل (30 و15 و7 أيام افتراضياً) — ولملفات الحقوق غير المكتملة. كل تنبيه يُرسل مرة واحدة بالبريد لمسؤول متابعته، ويُغلق تلقائياً عند زوال سببه (تسجيل التجديد أو استبدال المستند).")}
        actions={anyEdit && <Btn disabled={busy} onClick={async () => {
          setBusy(true);
          try { const r = await capi<{ raised: number; closed: number; recurring_created: number }>("/registers/alerts/run/", { body: {} }); inv(); toast.success(L(`Checked: ${r.raised} new alert(s), ${r.closed} closed.`, `تم الفحص: ${r.raised} تنبيه جديد، و${r.closed} أُغلق.`)); }
          catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
        }}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <BellRing className="h-4 w-4" />}{L("Check now", "افحص الآن")}</Btn>} />
      {!anyView ? <NoAccess /> : (
        <TabbedLists onRowClick={openRecord} tabs={[
          { key: "open", dataset: "register_alerts", en: "Open", ar: "المفتوحة", params: { filters: { status: ["open"] } }, actions },
          { key: "overdue", dataset: "register_alerts", en: "Overdue", ar: "المتأخرة", params: { filters: { status: ["open"], overdue: true } }, actions },
          { key: "all", dataset: "register_alerts", en: "All", ar: "الكل" },
        ]} />
      )}
      <ReasonDialog open={!!close} onClose={() => setClose(null)} title={close?.status === "done" ? L("Mark the alert done", "إغلاق التنبيه كمنجز") : L("Dismiss the alert", "استبعاد التنبيه")}
        label={L("Note (what was done)", "ملاحظة (ما تم)")} run={async (note) => { await capi(`/registers/alerts/${close!.id}/`, { method: "PATCH", body: { status: close!.status, note } }); inv(); }} />
    </div>
  );
}

// --------------------------------------------------------------------------- //
// M19 — expenses
// --------------------------------------------------------------------------- //
export function ExpensesPage({ view = "all" }: { view?: "all" | "approvals" }) {
  const { L, may } = useReg();
  const navigate = useNavigate();
  const inv = useInvalidate();
  const [form, setForm] = useState(false);
  return (
    <div>
      <PageHeader code={view === "approvals" ? "M19-S2" : "M19-S1"} title={view === "approvals" ? L("Review, approval & payment", "المراجعة والاعتماد والسداد") : L("Expenses", "المصروفات")}
        intro={view === "approvals"
          ? L("Expenses waiting for approval, approved ones still to be paid and those overdue. Approval follows the limits by amount and role; whoever entered or requested an expense never approves it.",
            "المصروفات التي تنتظر الاعتماد، والمعتمدة التي لم تُسدد، والمتأخرة. الاعتماد يتبع الحدود حسب المبلغ والدور؛ ومن أدخل المصروف أو طلبه لا يعتمده أبداً.")
          : L("Every expense from draft to full payment, with its documents (invoices, receipts, contracts, proofs of payment). Shared expenses are split across platforms and legal entities with the basis stated; the parts always add up to the expense.",
            "كل مصروف من المسودة حتى السداد الكامل، مع مستنداته (الفواتير والإيصالات والعقود وإثباتات السداد). المصروف المشترك يُوزع على المنصات والكيانات القانونية مع ذكر أساس التوزيع؛ ومجموع الأجزاء يساوي المصروف دائماً.")}
        actions={may("expenses", "edit") && <Btn variant="primary" onClick={() => setForm(true)}><Plus className="h-4 w-4" />{L("New expense", "مصروف جديد")}</Btn>} />
      <Guard section="expenses">
        {view === "approvals" ? (
          <TabbedLists tabs={[
            { key: "awaiting", dataset: "expenses", en: "Awaiting approval", ar: "بانتظار الاعتماد", params: { filters: { awaiting: true } } },
            { key: "topay", dataset: "expenses", en: "Approved, to pay", ar: "معتمدة للسداد", params: { filters: { outstanding: true }, sort: "due_date" } },
            { key: "overdue", dataset: "expenses", en: "Payment overdue", ar: "متأخرة السداد", params: { filters: { overdue: true } } },
            { key: "payments", dataset: "expense_payments", en: "Payments made", ar: "الدفعات المسددة" },
          ]} />
        ) : (
          <TabbedLists tabs={[
            { key: "all", dataset: "expenses", en: "All", ar: "الكل" },
            { key: "drafts", dataset: "expenses", en: "Drafts", ar: "المسودات", params: { filters: { status: ["draft"] } } },
            { key: "counted", dataset: "expenses", en: "Approved", ar: "المعتمدة", params: { filters: { counted: true } } },
            { key: "closed", dataset: "expenses", en: "Rejected / cancelled", ar: "المرفوضة / الملغاة", params: { filters: { status: ["rejected", "cancelled"] } } },
            { key: "shares", dataset: "expense_shares", en: "By platform & entity", ar: "حسب المنصة والكيان" },
          ]} />
        )}
      </Guard>
      {form && <ExpenseForm onClose={() => setForm(false)} onSaved={(id) => { inv(); navigate(recordPath("expense", id)); }} />}
    </div>
  );
}

/** The expense form: the fields, and the split across platforms / entities (percent or amount). */
export function ExpenseForm({ onClose, onSaved, initial, path, reason }: { onClose: () => void; onSaved: (id: string) => void; initial?: Record<string, unknown> & { id: string }; path?: string; reason?: boolean }) {
  const { L, lang, m } = useReg();
  const [rows, setRows] = useState<{ platform: string; legal_entity: string; percent: string }[]>(
    () => ((initial?.allocations as { platform: string | null; legal_entity: string | null; percent: string }[] | undefined) ?? [])
      .filter(() => ((initial?.allocations as unknown[]) ?? []).length > 1)
      .map((a) => ({ platform: a.platform ?? "", legal_entity: a.legal_entity ?? "", percent: String(Number(a.percent)) })));
  const sum = rows.reduce((a, r) => a + (Number(r.percent) || 0), 0);
  return (
    <RecordForm open onClose={onClose} wide title={initial ? L("Edit expense", "تعديل المصروف") : L("New expense", "مصروف جديد")} specs={EXPENSE}
      initial={initial ?? { id: "", currency: "USD", expense_date: new Date().toISOString().slice(0, 10) }}
      submit={async (b) => {
        const body: Record<string, unknown> = { ...b };
        if (rows.length) {
          body.allocations = rows.map((r) => ({ platform: r.platform || null, legal_entity: r.legal_entity || null, percent: r.percent }));
        } else if (initial && ((initial.allocations as unknown[]) ?? []).length > 1) body.allocations = [];
        const r = await capi<{ id: string }>(path ?? "/registers/expenses/", { method: initial ? "PATCH" : "POST", body });
        onSaved(r.id);
      }}
      extra={(v, set) => (
        <div className="space-y-3 rounded-2xl border border-cc-mist-200 bg-cc-mist-50/50 p-4 sm:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[13px] font-semibold text-cc-ink-900">{L("Shared across platforms / entities", "موزع على منصات / كيانات")}</div>
            <Btn size="sm" onClick={() => setRows([...rows, { platform: "", legal_entity: "", percent: "" }])}><Plus className="h-3.5 w-3.5" />{L("Add a part", "إضافة جزء")}</Btn>
          </div>
          {rows.length > 0 && (
            <>
              {rows.map((r, i) => (
                <div key={i} className="grid gap-2 sm:grid-cols-[1fr_1fr_110px_auto]">
                  {(["platform", "legal_entity"] as const).map((k) => (
                    <select key={k} value={r[k]} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, [k]: e.target.value } : x)))} className="h-10 rounded-md border border-cc-mist-200 bg-white px-2 text-[13px]">
                      <option value="">{k === "platform" ? L("Platform…", "المنصة…") : L("Legal entity…", "الكيان القانوني…")}</option>
                      {(m?.options?.[k] ?? []).map((o) => <option key={o.id} value={o.id}>{lang === "ar" ? o.name_ar || o.name_en : o.name_en}</option>)}
                    </select>
                  ))}
                  <Input inputMode="decimal" dir="ltr" placeholder="%" value={r.percent} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, percent: e.target.value } : x)))} className="bg-white" />
                  <Btn size="sm" variant="ghost" onClick={() => setRows(rows.filter((_, j) => j !== i))}>×</Btn>
                </div>
              ))}
              <div className={sum === 100 ? "text-[12px] text-cc-green-700" : "text-[12px] text-cc-red-600"} dir="ltr">Σ {sum}% {sum === 100 ? "✓" : L("— must add up to 100 %", "— يجب أن يساوي 100٪")}</div>
              <Field label={L("Basis of the split *", "أساس التوزيع *")}><Input value={String(v._allocation_basis ?? v.allocation_basis ?? "")} onChange={(e) => set("_allocation_basis", e.target.value)} placeholder={L("e.g. by active users, by revenue, equally", "مثل: حسب المستخدمين النشطين، حسب الإيرادات، بالتساوي")} className="bg-white" /></Field>
            </>
          )}
          {reason && <Field label={L("Reason for the correction *", "سبب التصحيح *")}><Input value={String(v._reason ?? "")} onChange={(e) => set("_reason", e.target.value)} className="bg-white" /></Field>}
        </div>
      )}
    />
  );
}

export function RecurringPage() {
  const { L, may } = useReg();
  const inv = useInvalidate();
  const [form, setForm] = useState<Record<string, unknown> | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div>
      <PageHeader code="M19-S3" title={L("Recurring expenses", "المصروفات المتكررة")}
        intro={L("Rent, salaries, subscriptions: each schedule creates the same expense as a draft every month, quarter or year, to be reviewed and approved like any other.",
          "الإيجار والرواتب والاشتراكات: كل جدول ينشئ المصروف نفسه كمسودة كل شهر أو ربع سنة أو سنة، ليُراجع ويُعتمد كأي مصروف آخر.")}
        actions={may("expenses", "edit") && <>
          <Btn disabled={busy} onClick={async () => { setBusy(true); try { const r = await capi<{ created: string[] }>("/registers/recurring/run/", { body: {} }); inv(); toast.success(L(`${r.created.length} expense(s) created.`, `تم إنشاء ${r.created.length} مصروف.`)); } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); } }}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}{L("Create the ones due", "إنشاء المستحق")}</Btn>
          <Btn variant="primary" onClick={() => setForm({ id: "", currency: "USD", frequency: "monthly", is_active: true, due_after_days: 0 })}><Plus className="h-4 w-4" />{L("New schedule", "جدول جديد")}</Btn>
        </>} />
      <Guard section="expenses">
        <DataTable dataset="recurring_expenses" onRowClick={(r) => may("expenses", "edit") && capi<Record<string, unknown>[]>("/registers/recurring/").then((all) => setForm(all.find((x) => x.id === r._id) ?? null))} />
      </Guard>
      {form && <RecordForm open onClose={() => setForm(null)} title={form.id ? L("Edit schedule", "تعديل الجدول") : L("New schedule", "جدول جديد")} specs={RECURRING} initial={form as { id: string }}
        submit={async (b) => { await capi(form.id ? `/registers/recurring/${form.id}/` : "/registers/recurring/", { method: form.id ? "PATCH" : "POST", body: b }); inv(); }} />}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// M20 — ownership & rights
// --------------------------------------------------------------------------- //
export function RightsPage() {
  const { L, may } = useReg();
  const navigate = useNavigate();
  const inv = useInvalidate();
  const [form, setForm] = useState(false);
  const pack = async (ids: string[]) => {
    try {
      const res = await fetchPack(ids);
      if (!res) toast.error(L("Choose the records first.", "اختر السجلات أولاً."));
    } catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <div>
      <PageHeader code="M20-S1" title={L("Ownership & rights register", "سجل الملكية والحقوق")}
        intro={L("What right the company holds over each platform, site, app, code base, smart contract, database, design, trademark, domain and account — the exact right, its legal holder, the document that grants it, its scope and term — and whether its file of documents is complete.",
          "الحق الذي تملكه الشركة على كل منصة وموقع وتطبيق وكود وعقد ذكي وقاعدة بيانات وتصميم وعلامة تجارية ونطاق وحساب — نوع الحق بدقة وصاحبه القانوني والمستند الذي يمنحه ونطاقه ومدته — ومدى اكتمال ملف مستنداته.")}
        actions={<>
          <BtnLink to="/control/reports/run/R-64"><Download className="h-4 w-4" />{L("Statement", "البيان")}</BtnLink>
          {may("rights", "edit") && <Btn variant="primary" onClick={() => setForm(true)}><Plus className="h-4 w-4" />{L("New record", "سجل جديد")}</Btn>}
        </>} />
      <Guard section="rights">
        <TabbedLists tabs={[
          { key: "all", dataset: "rights", en: "Register", ar: "السجل" },
          { key: "incomplete", dataset: "rights", en: "Incomplete files", ar: "ملفات غير مكتملة", params: { filters: { incomplete: true } } },
          { key: "review", dataset: "rights", en: "Pending review", ar: "بانتظار المراجعة", params: { filters: { status: ["pending_review"] } } },
          { key: "expiring", dataset: "rights", en: "Ending within 30 days", ar: "تنتهي خلال 30 يوماً", params: { filters: { expiring: true } } },
        ]} />
        {may("rights", "download") && <PackPicker onPack={pack} />}
      </Guard>
      {form && <RecordForm open onClose={() => setForm(false)} title={L("New rights record", "سجل حق جديد")} wide specs={RIGHT} initial={{ id: "", can_modify: "unclear", can_operate: "unclear", can_transfer: "unclear" }}
        submit={async (b) => { const r = await capi<{ id: string }>("/registers/rights/", { body: b }); inv(); navigate(recordPath("right_record", r.id)); }} />}
    </div>
  );
}

async function fetchPack(ids: string[]) {
  if (!ids.length) return false;
  const { authedFetch } = await import("@/integrations/api/client");
  const res = await authedFetch(`/control/registers/rights/pack/`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `rights-documents-${new Date().toISOString().slice(0, 10)}.zip`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  return true;
}

function PackPicker({ onPack }: { onPack: (ids: string[]) => Promise<void> }) {
  const { L, lang } = useReg();
  const q = useQuery({ queryKey: ["control", "registers", "rights-statement"], queryFn: () => capi<{ id: string; title: string; title_ar: string; completeness: string; documents: number }[]>("/registers/rights/statement/") });
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  if (!q.data?.length) return null;
  return (
    <Card className="mt-6" title={<span className="inline-flex items-center gap-2"><PackageOpen className="h-4 w-4 text-cc-green-600" />{L("Document pack", "حزمة المستندات")}</span>}
      subtitle={L("Choose the records: their current documents (and their assets') are downloaded as one ZIP with an index — each file logged.", "اختر السجلات: تُنزّل مستنداتها الحالية (ومستندات أصولها) في ملف ZIP واحد مع فهرس — ويُسجَّل كل ملف.")}
      actions={<Btn variant="primary" size="sm" disabled={!sel.size || busy} onClick={async () => { setBusy(true); await onPack([...sel]); setBusy(false); }}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}{L(`Download (${sel.size})`, `تنزيل (${sel.size})`)}</Btn>}>
      <div className="flex flex-wrap gap-2">
        {q.data.map((r) => (
          <label key={r.id} className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-cc-mist-200 bg-white px-3 py-1.5 text-[12.5px]">
            <input type="checkbox" checked={sel.has(r.id)} onChange={() => { const n = new Set(sel); if (n.has(r.id)) n.delete(r.id); else n.add(r.id); setSel(n); }} />
            {lang === "ar" ? r.title_ar || r.title : r.title}
            <span className="text-cc-mist-400">({r.documents})</span>
          </label>
        ))}
      </div>
    </Card>
  );
}

export function RegisterDocumentsPage() {
  const { L, may } = useReg();
  const openRecord = useOpenRecord();
  const anyView = (["fees", "assets", "expenses", "rights"] as Section[]).some((s) => may(s));
  return (
    <div>
      <PageHeader code="M20-S2" title={L("Register documents", "مستندات السجلات")}
        intro={L("Every file kept with a register record — invoices, receipts, contracts, proofs of payment, licences, handover records — with its version and review status. Open the record to preview, download, approve or replace a document.",
          "كل ملف محفوظ مع سجل من السجلات — الفواتير والإيصالات والعقود وإثباتات السداد والتراخيص ومحاضر التسليم — بإصداره وحالة مراجعته. افتح السجل لمعاينة المستند أو تنزيله أو اعتماده أو استبداله.")} />
      {!anyView ? <NoAccess /> : (
        <TabbedLists onRowClick={openRecord} tabs={[
          { key: "current", dataset: "register_documents", en: "Current", ar: "الحالية", params: { filters: { current: true } } },
          { key: "pending", dataset: "register_documents", en: "Pending review", ar: "بانتظار المراجعة", params: { filters: { status: ["pending"], current: true } } },
          { key: "expiring", dataset: "register_documents", en: "Expiring within 30 days", ar: "تنتهي خلال 30 يوماً", params: { filters: { expiring: true } } },
          { key: "all", dataset: "register_documents", en: "All versions", ar: "كل الإصدارات" },
        ]} />
      )}
    </div>
  );
}
