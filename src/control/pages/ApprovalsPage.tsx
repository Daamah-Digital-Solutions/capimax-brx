import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Loader2, Plus, ShieldCheck, XCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { recordPath } from "../drill";
import { fmtDateTime, fmtMoney, fmtNumber } from "../format";
import { DataTable } from "../components/DataTable";
import { Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { RecordPicker } from "../components/RecordPicker";
import { StatusBadge } from "../components/StatusBadge";
import type { QueryResult, Row } from "../types";

interface Approval {
  id: string;
  ref: string;
  kind: string;
  status: string;
  kind_en: string;
  kind_ar: string;
  target: { type: string; id: string; ref: string; label: string };
  reason: string;
  decision_note: string;
  maker: string;
  checker: string;
  created_at: string;
  decided_at: string | null;
  is_mine: boolean;
  can_decide: boolean;
  can_cancel: boolean;
  payload?: Record<string, unknown>;
  before?: Record<string, unknown>;
  after?: Record<string, unknown>;
  split?: { email?: string; tokens: number; percent: string; amount: string }[] | null;
  result?: Record<string, unknown> | null;
}

const VALUE_LABELS: Record<string, [string, string]> = {
  status: ["Status", "الحالة"],
  balance: ["Wallet balance", "رصيد المحفظة"],
  credited: ["Credited to the wallet", "أُضيف للمحفظة"],
  distributed: ["Amount distributed", "المبلغ الموزع"],
  holders: ["Holders", "الحاملون"],
  count: ["Number of commissions", "عدد العمولات"],
  total: ["Total", "الإجمالي"],
  amount: ["Amount", "المبلغ"],
  balance_before: ["Balance before (at execution)", "الرصيد قبل (عند التنفيذ)"],
  balance_after: ["Balance after", "الرصيد بعد"],
  entry_ref: ["Ledger entry", "قيد الدفتر"],
  distribution_ref: ["Distribution", "التوزيع"],
  payout_reference: ["Transfer reference", "مرجع التحويل"],
  error: ["Error", "الخطأ"],
  code: ["Error code", "رمز الخطأ"],
  reference: ["Reference", "المرجع"],
  updated: ["Records updated", "السجلات المحدّثة"],
  lp_balance: ["Liquidity provider balance", "رصيد مزوّد السيولة"],
  returned_to: ["Returned to", "يُعاد إلى"],
  beneficiaries: ["Beneficiaries", "المستفيدون"],
};

const STATUS_LABELS: Record<string, [string, string]> = {
  pending: ["Waiting for approval", "بانتظار الاعتماد"],
  approved: ["Approved & executed", "اعتُمد ونُفّذ"],
  rejected: ["Rejected", "مرفوض"],
  cancelled: ["Withdrawn", "مسحوب"],
  failed: ["Approved — execution failed", "اعتُمد — فشل التنفيذ"],
};
const STATUS_VALUE: Record<string, [string, string]> = {
  pending: ["Pending", "معلق"],
  processing: ["Processing", "قيد التنفيذ"],
  completed: ["Completed", "مكتمل"],
  failed: ["Failed", "فاشل"],
  accrued: ["Accrued", "مستحقة"],
  approved: ["Approved", "معتمدة"],
  paid: ["Paid", "مدفوعة"],
  cancelled: ["Cancelled — returned", "ملغى — أُعيد"],
  submitted: ["Submitted", "مقدَّم"],
  rejected: ["Rejected", "مرفوض"],
  scheduled: ["Scheduled", "مجدول"],
  waiting: ["Waiting for recipient", "بانتظار المستلم"],
  delivered: ["Delivered", "تم التسليم"],
  expired: ["Expired — returned", "منتهي — أُعيد"],
  sender: ["The sender", "المرسل"],
  "paid through Stripe (sent on approval)": ["Paid through Stripe (sent on approval)", "يُدفع عبر Stripe (يُرسل عند الاعتماد)"],
  "sending through Stripe": ["Sending through Stripe", "جارٍ الإرسال عبر Stripe"],
};
const MONEY_KEYS = new Set(["balance", "distributed", "total", "amount", "balance_before", "balance_after", "lp_balance"]);

const TARGET_ENTITY: Record<string, string> = {
  "wallets.deposit": "deposit",
  "wallets.withdrawal": "withdrawal",
  "core.user": "investor",
  "broker.brokercommission": "commission",
  "properties.property": "property",
};

/** M15-S5: maker–checker — sensitive operations wait for a second staff member (MC-01..03). */
export default function ApprovalsPage() {
  const { L, can } = useControl();
  const [tab, setTab] = useState<"pending" | "mine" | "history">("pending");
  const [newOpen, setNewOpen] = useState(false);
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["control", "approvals", tab],
    queryFn: () => capi<Approval[]>(tab === "pending" ? "/approvals/?status=pending" : "/approvals/?mine=1"),
    enabled: tab !== "history",
  });
  const kinds = useQuery({ queryKey: ["control", "approval-kinds"], queryFn: () => capi<{ maker_checker: boolean }>("/approvals/kinds/") });
  // M15-C5: filing a request is making — full edit and the figures it moves, exactly as the server checks
  const canRequest = can("edit", "full") && can("numbers", "view");
  return (
    <div>
      <PageHeader
        code="M15-S5"
        title={L("Approvals queue", "قائمة الاعتمادات")}
        intro={L(
          "Manual settlements, balance adjustments, distributions and commission approvals are filed by one staff member and executed only after a second one approves. Values before and after are recorded.",
          "التسويات اليدوية وتعديلات الأرصدة والتوزيعات واعتماد العمولات يقدمها موظف ولا تُنفذ إلا بعد اعتماد موظف ثانٍ. وتُسجَّل القيم قبل وبعد.",
        )}
        actions={
          canRequest && (
            <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setNewOpen(true)}>
              <Plus className="h-4 w-4" />
              {L("New request", "طلب جديد")}
            </Button>
          )
        }
      />
      {kinds.data && !kinds.data.maker_checker && (
        <div className="mb-4 rounded-xl border border-cc-amber-600/25 bg-cc-amber-100 px-4 py-2 text-sm text-cc-amber-600">
          {L(
            "Maker–checker is switched off in the server settings: money actions taken in the back office run immediately without a second approval.",
            "مبدأ المقدِّم والمعتمِد متوقف في إعدادات الخادم: عمليات الأموال من لوحة الإدارة تُنفذ فوراً دون اعتماد ثانٍ.",
          )}
        </div>
      )}
      <div className="mb-4 flex gap-1 rounded-xl border border-cc-mist-200 bg-white p-1">
        {(
          [
            ["pending", L("Waiting for approval", "بانتظار الاعتماد")],
            ["mine", L("My requests", "طلباتي")],
            ["history", L("Full history", "السجل الكامل")],
          ] as const
        ).map(([k, t]) => (
          <button key={k} onClick={() => setTab(k)} className={cn("rounded-lg px-3 py-1.5 text-sm", tab === k ? "bg-cc-ink-900 font-medium text-white" : "text-cc-mist-600 hover:bg-cc-mist-50")}>
            {t}
            {k === "pending" && list.data && tab === "pending" ? ` (${list.data.length})` : ""}
          </button>
        ))}
      </div>
      {tab === "history" ? (
        <DataTable dataset="approvals" title="" />
      ) : list.isLoading ? (
        <Loading />
      ) : list.error ? (
        <ErrorBox error={list.error} />
      ) : !list.data?.length ? (
        <Empty>
          <ShieldCheck className="mx-auto mb-2 h-6 w-6 text-cc-green-400" />
          {tab === "pending" ? L("Nothing is waiting for approval.", "لا يوجد ما ينتظر الاعتماد.") : L("You have not filed any request.", "لم تقدّم أي طلب.")}
        </Empty>
      ) : (
        <div className="space-y-3">
          {list.data.map((a) => (
            <ApprovalCard key={a.id} a={a} onDone={() => qc.invalidateQueries({ queryKey: ["control", "approvals"] })} />
          ))}
        </div>
      )}
      {newOpen && <NewRequestDialog onClose={() => setNewOpen(false)} onDone={() => { qc.invalidateQueries({ queryKey: ["control", "approvals"] }); setTab("mine"); }} />}
    </div>
  );
}

function ApprovalCard({ a, onDone }: { a: Approval; onDone: () => void }) {
  const { L, lang } = useControl();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const decide = async (action: "approve" | "reject" | "cancel") => {
    if (action === "reject" && !note.trim()) {
      toast.error(L("Write why it is rejected.", "اكتب سبب الرفض."));
      return;
    }
    setBusy(action);
    try {
      const r = await capi<Approval>(`/approvals/${a.id}/${action}/`, { body: { note } });
      toast.success(
        r.status === "approved"
          ? L("Approved and executed.", "اعتُمد ونُفّذ.")
          : r.status === "failed"
            ? L("Approved, but execution failed — see the result.", "اعتُمد لكن فشل التنفيذ — راجع النتيجة.")
            : L("Done.", "تم."),
      );
      onDone();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  const ent = TARGET_ENTITY[a.target.type];
  const keys = Array.from(new Set([...Object.keys(a.before ?? {}), ...Object.keys(a.after ?? {})]));
  return (
    <section className="cc-card p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-sm font-semibold text-cc-ink-900">{a.ref}</span>
            <span className="rounded-md bg-cc-green-500/15 px-2 py-0.5 text-xs font-medium text-cc-green-700">{lang === "ar" ? a.kind_ar : a.kind_en}</span>
            <StatusBadge value={a.status} label={STATUS_LABELS[a.status] ? L(STATUS_LABELS[a.status][0], STATUS_LABELS[a.status][1]) : a.status} />
          </div>
          <div className="mt-1 text-sm text-cc-mist-600">
            {ent && a.target.id ? (
              <Link className="font-mono text-cc-green-700 hover:underline" to={recordPath(ent, a.target.id)}>
                {a.target.ref || a.target.id}
              </Link>
            ) : (
              <span className="font-mono">{a.target.ref}</span>
            )}{" "}
            {a.target.label && <span className="text-cc-mist-500">· {a.target.label}</span>}
          </div>
          {a.reason && <p className="mt-1 text-sm text-cc-mist-700">“{a.reason}”</p>}
        </div>
        <div className="text-end text-[11px] text-cc-mist-400">
          <div>
            {L("Filed by", "قدّمه")} <span className="text-cc-mist-600">{a.maker || "•••"}</span>
          </div>
          <div>{fmtDateTime(a.created_at)}</div>
          {a.checker && (
            <div className="mt-1">
              {L("Decided by", "قرّره")} <span className="text-cc-mist-600">{a.checker}</span> · {fmtDateTime(a.decided_at)}
            </div>
          )}
        </div>
      </div>

      {keys.length > 0 && (
        <div className="mt-3 overflow-x-auto rounded-xl border border-cc-mist-100">
          <table className="w-full text-sm">
            <thead className="bg-cc-mist-50 text-[11px] uppercase text-cc-mist-500">
              <tr>
                <th className="px-3 py-1.5 text-start">{L("Value", "القيمة")}</th>
                <th className="px-3 py-1.5 text-start">{L("Before", "قبل")}</th>
                <th className="px-3 py-1.5" />
                <th className="px-3 py-1.5 text-start">{L("After", "بعد")}</th>
              </tr>
            </thead>
            <tbody>
              {keys.map((k) => {
                const b = a.before?.[k];
                const af = a.after?.[k];
                const changed = JSON.stringify(b) !== JSON.stringify(af);
                return (
                  <tr key={k} className="border-t border-cc-mist-50">
                    <td className="px-3 py-1.5 text-cc-mist-500">{VALUE_LABELS[k] ? L(VALUE_LABELS[k][0], VALUE_LABELS[k][1]) : k.replace(/_/g, " ")}</td>
                    <td className="px-3 py-1.5 tabular-nums">{show(b, k, L)}</td>
                    <td className="px-1 text-cc-mist-300">
                      <ArrowRight className="h-3.5 w-3.5 rtl:rotate-180" />
                    </td>
                    <td className={cn("px-3 py-1.5 tabular-nums", changed && "font-semibold text-cc-ink-900")}>{show(af, k, L)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {a.split && a.split.length > 0 && (
        <details className="mt-3 rounded-xl border border-cc-mist-100 p-3 text-sm">
          <summary className="cursor-pointer text-xs font-semibold text-cc-mist-600">
            {L(`Split across ${a.split.length} holders`, `التوزيع على ${a.split.length} من الحاملين`)}
          </summary>
          <table className="mt-2 w-full text-xs">
            <tbody>
              {a.split.map((r, i) => (
                <tr key={i} className="border-t border-cc-mist-50">
                  <td className="py-1">{r.email ?? "•••"}</td>
                  <td className="py-1 text-end tabular-nums">{fmtNumber(r.tokens)}</td>
                  <td className="py-1 text-end tabular-nums">{r.percent}%</td>
                  <td className="py-1 text-end tabular-nums">{fmtMoney(r.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {a.result && Object.keys(a.result).length > 0 && (
        <div className="mt-3 rounded-xl bg-cc-mist-50 p-3 text-xs text-cc-mist-600">
          <span className="font-semibold">{L("Result", "النتيجة")}:</span> {Object.entries(a.result).filter(([k]) => !k.endsWith("_id") && !k.endsWith("_ids")).map(([k, v]) => `${VALUE_LABELS[k] ? L(VALUE_LABELS[k][0], VALUE_LABELS[k][1]) : k.replace(/_/g, " ")}: ${show(v, k, L)}`).join(" · ")}
        </div>
      )}
      {a.decision_note && <div className="mt-2 text-xs text-cc-mist-500">{L("Decision note", "ملاحظة القرار")}: {a.decision_note}</div>}

      {(a.can_decide || a.can_cancel || (a.status === "pending" && a.is_mine)) && (
        <div className="mt-4 flex flex-wrap items-end gap-2 border-t border-cc-mist-100 pt-3">
          {a.can_decide && (
            <>
              <Input className="h-9 max-w-md flex-1 text-sm" value={note} onChange={(e) => setNote(e.target.value)} placeholder={L("Note (required to reject)", "ملاحظة (مطلوبة للرفض)")} />
              <Button variant="outline" className="gap-1.5 text-cc-red-600" disabled={!!busy} onClick={() => decide("reject")}>
                {busy === "reject" ? <Loader2 className="h-4 w-4 animate-spin" /> : <XCircle className="h-4 w-4" />}
                {L("Reject", "رفض")}
              </Button>
              <Button className="gap-1.5 bg-cc-green-600 hover:bg-cc-green-700" disabled={!!busy} onClick={() => decide("approve")}>
                {busy === "approve" ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                {L("Approve & execute", "اعتماد وتنفيذ")}
              </Button>
            </>
          )}
          {a.status === "pending" && a.is_mine && (
            <span className="text-xs text-cc-mist-400">{L("You filed this request — another staff member must approve it.", "أنت من قدّم هذا الطلب — يجب أن يعتمده موظف آخر.")}</span>
          )}
          {a.can_cancel && (
            <Button variant="ghost" className="ms-auto text-cc-mist-500" disabled={!!busy} onClick={() => decide("cancel")}>
              {L("Withdraw request", "سحب الطلب")}
            </Button>
          )}
        </div>
      )}
    </section>
  );
}

function show(v: unknown, key?: string, L?: (en: string, ar: string) => string): string {
  if (v === null || v === undefined || v === "") return "—";
  if (key && MONEY_KEYS.has(key) && (typeof v === "string" || typeof v === "number") && !Number.isNaN(Number(v))) return fmtMoney(v);
  if (typeof v === "boolean" && L) return v ? L("Yes", "نعم") : L("No", "لا");
  if ((key === "status" || key === "returned_to") && typeof v === "string" && STATUS_VALUE[v] && L) return L(STATUS_VALUE[v][0], STATUS_VALUE[v][1]);
  if (Array.isArray(v)) return v.map((x) => show(x, key, L)).join(", ");
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

// --------------------------------------------------------------------------- //
// Filing a request
// --------------------------------------------------------------------------- //
function NewRequestDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { L } = useControl();
  const [kind, setKind] = useState("balance_adjustment");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  // balance adjustment
  const [investor, setInvestor] = useState<Row | null>(null);
  const [direction, setDirection] = useState("credit");
  const [amount, setAmount] = useState("");
  const [memo, setMemo] = useState("");
  // manual settlement
  const [action, setAction] = useState("deposit_approve");
  const [target, setTarget] = useState<Row | null>(null);
  const [payoutRef, setPayoutRef] = useState("");
  const [failure, setFailure] = useState("");
  // C1: the platform bank account the money actually went through ("" = as recorded / the default)
  const [account, setAccount] = useState("");
  const accounts = useQuery({
    queryKey: ["control", "platform-accounts"],
    queryFn: () => capi<{ id: string; label: string; bank_name: string; currency: string; is_active: boolean }[]>("/finance/accounts/"),
    enabled: kind === "manual_settlement",
  });
  // distribution
  const [property, setProperty] = useState<Row | null>(null);
  const [pool, setPool] = useState("");
  const [payDate, setPayDate] = useState("");
  const [periodLabel, setPeriodLabel] = useState("");
  const [preview, setPreview] = useState<{ holders: number; total: string; rows: { email?: string; tokens: number; percent: string; amount: string }[] } | null>(null);
  // commissions
  const [cAction, setCAction] = useState("approve");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const comms = useQuery({
    queryKey: ["control", "comm-pick", cAction],
    queryFn: () =>
      capi<QueryResult>("/datasets/commissions/query/", {
        body: { filters: { status: [cAction === "approve" ? "accrued" : "approved"] }, columns: ["ref", "broker", "property", "commission", "status"], page_size: 200, include_test: true },
      }),
    enabled: kind === "commission_payout",
  });

  const isDeposit = action.startsWith("deposit");
  const isLp = action.startsWith("lp_withdrawal");
  const takesAccount = ["deposit_approve", "withdrawal_paid", "lp_withdrawal_paid"].includes(action) && target?.method === "bank";
  const payload = (): Record<string, unknown> => {
    switch (kind) {
      case "balance_adjustment":
        return { user_id: investor?._id, direction, amount, memo };
      case "manual_settlement":
        return { action, target_id: target?._id, payout_reference: payoutRef, failure_reason: failure, ...(takesAccount && account ? { platform_account: account } : {}) };
      case "distribution":
        return { property_slug: property?.slug, pool_amount_usd: pool, pay_date: payDate || undefined, period_label: periodLabel };
      default:
        return { action: cAction, commission_ids: [...picked], payout_reference: payoutRef };
    }
  };
  const submit = async () => {
    setBusy(true);
    try {
      await capi("/approvals/", { body: { kind, reason, payload: payload() } });
      toast.success(L("Request filed — it now waits for a second staff member.", "قُدّم الطلب — وينتظر الآن اعتماد موظف ثانٍ."));
      onDone();
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const runPreview = async () => {
    try {
      setPreview(await capi("/approvals/distribution-preview/", { body: { property_slug: property?.slug, pool_amount_usd: pool } }));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{L("New approval request", "طلب اعتماد جديد")}</DialogTitle>
          <DialogDescription>{L("Nothing is executed until a second staff member approves.", "لا يُنفذ شيء حتى يعتمده موظف ثانٍ.")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Field label={L("Operation", "العملية")}>
            <Select value={kind} onValueChange={(v) => { setKind(v); setPreview(null); }}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="balance_adjustment">{L("Balance adjustment", "تعديل رصيد")}</SelectItem>
                <SelectItem value="manual_settlement">{L("Manual settlement (deposit / withdrawal)", "تسوية يدوية (إيداع / سحب)")}</SelectItem>
                <SelectItem value="distribution">{L("Distribution approval", "اعتماد توزيع")}</SelectItem>
                <SelectItem value="commission_payout">{L("Commission approval / payout", "اعتماد / صرف عمولات")}</SelectItem>
              </SelectContent>
            </Select>
          </Field>

          {kind === "balance_adjustment" && (
            <>
              <Field label={L("Investor", "المستثمر")}>
                <RecordPicker dataset="investors" columns={["ref", "email", "balance"]} value={investor} onChange={setInvestor} label={(r) => `${r.ref} · ${r.email ?? ""} · ${fmtMoney(r.balance)}`} />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label={L("Direction", "الاتجاه")}>
                  <Select value={direction} onValueChange={setDirection}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="credit">{L("Credit (add)", "إضافة")}</SelectItem>
                      <SelectItem value="debit">{L("Debit (deduct)", "خصم")}</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
                <Field label={L("Amount (USD)", "المبلغ (دولار)")}>
                  <Input type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} />
                </Field>
              </div>
              <Field label={L("Memo shown on the investor's statement", "البيان الظاهر في كشف المستثمر")}>
                <Input value={memo} onChange={(e) => setMemo(e.target.value)} />
              </Field>
            </>
          )}

          {kind === "manual_settlement" && (
            <>
              <Field label={L("Settlement", "التسوية")}>
                <Select value={action} onValueChange={(v) => { setAction(v); setTarget(null); setAccount(""); }}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="deposit_approve">{L("Confirm a bank-transfer deposit", "تأكيد إيداع بتحويل بنكي")}</SelectItem>
                    <SelectItem value="deposit_reject">{L("Reject a bank-transfer deposit", "رفض إيداع بتحويل بنكي")}</SelectItem>
                    <SelectItem value="withdrawal_paid">{L("Mark a withdrawal as paid", "تسجيل سحب كمدفوع")}</SelectItem>
                    <SelectItem value="withdrawal_failed">{L("Mark a withdrawal as failed (refund)", "تسجيل سحب كفاشل (استرداد)")}</SelectItem>
                    <SelectItem value="withdrawal_pay_stripe">{L("Pay a withdrawal through Stripe", "دفع سحب عبر Stripe")}</SelectItem>
                    <SelectItem value="lp_withdrawal_paid">{L("Mark a liquidity provider's withdrawal as paid", "تسجيل سحب مزود سيولة كمدفوع")}</SelectItem>
                    <SelectItem value="lp_withdrawal_failed">{L("Mark a liquidity provider's withdrawal as failed (refund)", "تسجيل سحب مزود سيولة كفاشل (استرداد)")}</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label={isDeposit ? L("Pending bank deposit", "إيداع بنكي معلق") : isLp ? L("Pending liquidity provider withdrawal", "سحب مزود سيولة معلق") : L("Pending withdrawal", "سحب معلق")}>
                <RecordPicker
                  key={action}
                  dataset={isDeposit ? "deposits" : isLp ? "lp_transactions" : "withdrawals"}
                  columns={isDeposit ? ["ref", "party", "amount", "reference", "method", "status"] : isLp ? ["ref", "lp", "amount", "method", "status"] : ["ref", "party", "amount", "currency", "method", "status"]}
                  filters={isDeposit ? { status: ["pending"], method: ["bank"] } : isLp ? { type: ["withdrawal"], status: ["pending", "processing"] } : { status: ["pending", "processing"] }}
                  value={target}
                  onChange={(r) => { setTarget(r); setAccount(""); }}
                  label={(r) => `${r.ref} · ${r.party ?? r.lp ?? ""} · ${fmtMoney(r.amount)}${r.reference ? ` · ${r.reference}` : ""}`}
                />
              </Field>
              {takesAccount && (
                <Field label={isDeposit ? L("Platform account that received it", "حساب المنصة الذي استلمه") : L("Platform account it was paid from", "حساب المنصة الذي صُرف منه")}>
                  <Select value={account || "_recorded"} onValueChange={(v) => setAccount(v === "_recorded" ? "" : v)}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="_recorded">{L("As recorded (or the default account)", "كما هو مسجل (أو الحساب الافتراضي)")}</SelectItem>
                      {(accounts.data ?? []).filter((a) => a.is_active).map((a) => (
                        <SelectItem key={a.id} value={a.id}>{`${a.label} · ${a.bank_name} · ${a.currency}`}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </Field>
              )}
              {(action === "withdrawal_paid" || action === "lp_withdrawal_paid") && (
                <Field label={L("Bank transfer reference", "مرجع التحويل البنكي")}>
                  <Input value={payoutRef} onChange={(e) => setPayoutRef(e.target.value)} />
                </Field>
              )}
              {(action === "withdrawal_failed" || action === "deposit_reject" || action === "lp_withdrawal_failed") && (
                <Field label={L("Reason", "السبب")}>
                  <Input value={failure} onChange={(e) => setFailure(e.target.value)} />
                </Field>
              )}
            </>
          )}

          {kind === "distribution" && (
            <>
              <Field label={L("Property", "العقار")}>
                <RecordPicker dataset="properties" columns={["ref", "name", "slug", "holders"]} value={property} onChange={(r) => { setProperty(r); setPreview(null); }} label={(r) => `${r.name} · ${r.slug} · ${L("holders", "حاملون")}: ${r.holders ?? "—"}`} />
              </Field>
              <div className="grid grid-cols-3 gap-3">
                <Field label={L("Amount to distribute (USD)", "المبلغ الموزع (دولار)")}>
                  <Input type="number" min="0" step="0.01" value={pool} onChange={(e) => { setPool(e.target.value); setPreview(null); }} />
                </Field>
                <Field label={L("Pay date", "تاريخ الصرف")}>
                  <Input type="date" value={payDate} onChange={(e) => setPayDate(e.target.value)} />
                </Field>
                <Field label={L("Period label", "وصف الفترة")}>
                  <Input value={periodLabel} onChange={(e) => setPeriodLabel(e.target.value)} placeholder="Q4 2026" />
                </Field>
              </div>
              <Button variant="outline" size="sm" disabled={!property || !pool} onClick={runPreview}>
                {L("Preview the split (nothing moves)", "معاينة التوزيع (لا تتحرك أموال)")}
              </Button>
              {preview && (
                <div className="rounded-xl border border-cc-mist-100 p-3 text-xs">
                  <div className="mb-2 font-semibold">
                    {preview.holders} {L("holders", "حاملين")} · {fmtMoney(preview.total)}
                  </div>
                  <div className="max-h-40 overflow-y-auto">
                    {preview.rows.map((r, i) => (
                      <div key={i} className="flex justify-between border-t border-cc-mist-50 py-1">
                        <span>{r.email ?? "•••"}</span>
                        <span className="tabular-nums">
                          {r.percent}% · {fmtMoney(r.amount)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}

          {kind === "commission_payout" && (
            <>
              <Field label={L("Step", "المرحلة")}>
                <Select value={cAction} onValueChange={(v) => { setCAction(v); setPicked(new Set()); }}>
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="approve">{L("Approve accrued commissions", "اعتماد عمولات مستحقة")}</SelectItem>
                    <SelectItem value="mark_paid">{L("Mark approved commissions as paid", "تسجيل عمولات معتمدة كمدفوعة")}</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <div className="max-h-56 overflow-y-auto rounded-lg border border-cc-mist-200">
                {(comms.data?.rows ?? []).map((r) => (
                  <label key={r._id} className="flex items-center gap-2 border-b border-cc-mist-50 px-3 py-1.5 text-sm">
                    <Checkbox checked={picked.has(r._id)} onCheckedChange={(v) => { const s = new Set(picked); if (v) s.add(r._id); else s.delete(r._id); setPicked(s); }} />
                    <span className="font-mono text-xs">{String(r.ref)}</span>
                    <span className="flex-1 truncate text-cc-mist-500">{String(r.broker ?? "")} · {String(r.property ?? "")}</span>
                    <span className="tabular-nums">{fmtMoney(r.commission)}</span>
                  </label>
                ))}
                {comms.data && !comms.data.rows.length && <div className="p-3 text-xs text-cc-mist-400">{L("No commissions at this stage.", "لا توجد عمولات في هذه المرحلة.")}</div>}
              </div>
              {cAction === "mark_paid" && (
                <Field label={L("Reference of the broker's completed wallet withdrawal", "مرجع سحب الوسيط المكتمل من محفظته")}>
                  <Input value={payoutRef} onChange={(e) => setPayoutRef(e.target.value)} />
                </Field>
              )}
            </>
          )}

          <Field label={L("Reason for the request", "سبب الطلب")}>
            <Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{L("Cancel", "إلغاء")}</Button>
          <Button className="bg-cc-ink-900 hover:bg-cc-ink-800" disabled={busy} onClick={submit}>
            {busy && <Loader2 className="me-1.5 h-4 w-4 animate-spin" />}
            {L("File for approval", "تقديم للاعتماد")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
