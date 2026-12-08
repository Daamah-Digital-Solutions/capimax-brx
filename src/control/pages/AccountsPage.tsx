import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building, CalendarRange, Loader2, Pencil, Plus, Star } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { recordPath } from "../drill";
import { fmtDate, fmtNumber, rangeArrow } from "../format";
import { DataTable } from "../components/DataTable";
import { StatusBadge } from "../components/StatusBadge";
import { Empty, ErrorBox, Field, Loading, PageHeader } from "../components/Page";

export interface PlatformAccount {
  id: string;
  code: string;
  label: string;
  legal_entity: string;
  bank_name: string;
  account_holder: string | null;
  account_number: string | null;
  iban: string | null;
  swift: string | null;
  country: string;
  currency: string;
  purpose: string;
  purpose_label: string;
  is_active: boolean;
  is_default_deposit: boolean;
  is_default_payout: boolean;
  statement_from: string | null;
  statement_to: string | null;
  stats: { deposits: number; withdrawals: number; statement_lines: number; unmatched_lines: number };
}

export const PURPOSES: [string, string, string][] = [
  ["client_money", "Client money", "أموال العملاء"],
  ["operating", "Operating / revenue", "التشغيل / الإيرادات"],
  ["payouts", "Payouts", "المدفوعات الصادرة"],
  ["gateway", "Payment gateway settlement", "تسوية بوابات الدفع"],
];

export function usePlatformAccounts() {
  return useQuery({ queryKey: ["control", "platform-accounts"], queryFn: () => capi<PlatformAccount[]>("/finance/accounts/") });
}

/** M09-S1 — platform bank accounts (DF-05) and the parties' registered bank accounts (M09-C1). */
export default function AccountsPage() {
  const { L, can } = useControl();
  const navigate = useNavigate();
  const q = usePlatformAccounts();
  const [tab, setTab] = useState<"platform" | "parties">("platform");
  const [editing, setEditing] = useState<PlatformAccount | "new" | null>(null);
  const editable = can("edit", "full") && can("numbers", "full") && can("bank", "full");
  const purposeLabel = (p: string) => {
    const x = PURPOSES.find((r) => r[0] === p);
    return x ? L(x[1], x[2]) : p;
  };

  return (
    <div>
      <PageHeader
        code="M09-S1"
        title={L("Platform bank accounts", "حسابات المنصة البنكية")}
        intro={L(
          "The platform's own bank accounts — every deposit and withdrawal is linked to the account it actually went through. Account numbers are stored encrypted and shown according to your role.",
          "حسابات المنصة البنكية — كل إيداع وسحب مربوط بالحساب الذي مرّ به فعلياً. أرقام الحسابات مخزنة مشفّرة وتُعرض حسب صلاحيتك.",
        )}
        actions={
          editable && tab === "platform" ? (
            <Button size="sm" className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setEditing("new")}>
              <Plus className="h-4 w-4" />
              {L("Register an account", "تسجيل حساب")}
            </Button>
          ) : undefined
        }
      />
      <div className="mb-4 flex flex-wrap gap-1 rounded-xl border border-cc-mist-200 bg-white p-1">
        {(
          [
            ["platform", L("Platform accounts", "حسابات المنصة")],
            ["parties", L("Parties' registered accounts", "الحسابات المسجلة للأطراف")],
          ] as const
        ).map(([k, t]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={cn("rounded-lg px-3 py-1.5 text-sm transition", tab === k ? "bg-cc-ink-900 font-medium text-white shadow-sm" : "text-cc-mist-600 hover:bg-cc-mist-50")}
          >
            {t}
          </button>
        ))}
      </div>

      {tab === "parties" ? (
        <DataTable dataset="bank_accounts" title="" />
      ) : q.isLoading ? (
        <Loading />
      ) : q.error ? (
        <ErrorBox error={q.error} />
      ) : !q.data?.length ? (
        <Empty>
          <Building className="mx-auto mb-2 h-6 w-6 text-cc-mist-300" />
          {L("No platform bank account registered yet.", "لم يُسجَّل أي حساب بنكي للمنصة بعد.")}
        </Empty>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {q.data.map((a) => (
            <div
              key={a.id}
              onClick={() => navigate(recordPath("platform_account", a.id))}
              className={cn(
                "group cursor-pointer rounded-2xl border bg-white p-5 shadow-sm transition hover:-translate-y-0.5 hover:border-cc-green-500/60 hover:shadow-md",
                a.is_active ? "border-cc-mist-200" : "border-dashed border-cc-mist-300 opacity-70",
              )}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="truncate text-base font-semibold text-cc-ink-900">{a.label}</div>
                  <div className="mt-0.5 truncate text-xs text-cc-mist-500">
                    {[a.bank_name, a.legal_entity, a.country].filter(Boolean).join(" · ") || "—"}
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <span className="rounded-md bg-cc-green-500/15 px-2 py-0.5 font-mono text-xs font-semibold text-cc-green-700">{a.currency}</span>
                  {editable && (
                    <button
                      className="rounded p-1 text-cc-mist-300 hover:bg-cc-mist-100 hover:text-cc-mist-700"
                      title={L("Edit", "تعديل")}
                      onClick={(e) => {
                        e.stopPropagation();
                        setEditing(a);
                      }}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <StatusBadge value={a.is_active ? "active" : "inactive"} label={a.is_active ? L("Active", "نشط") : L("Inactive", "غير نشط")} />
                <span className="rounded-full border border-cc-mist-200 bg-cc-mist-50 px-2 py-0.5 text-[11px] text-cc-mist-600">{purposeLabel(a.purpose)}</span>
                {a.is_default_deposit && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-cc-green-500/40 bg-cc-green-50 px-2 py-0.5 text-[11px] text-cc-green-700">
                    <Star className="h-3 w-3" />
                    {L("Default for deposits", "الافتراضي للإيداعات")}
                  </span>
                )}
                {a.is_default_payout && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-cc-green-500/40 bg-cc-green-50 px-2 py-0.5 text-[11px] text-cc-green-700">
                    <Star className="h-3 w-3" />
                    {L("Default for payouts", "الافتراضي للمدفوعات")}
                  </span>
                )}
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
                <Mask label={L("Account holder", "صاحب الحساب")} value={a.account_holder} />
                <Mask label={L("Account number", "رقم الحساب")} value={a.account_number} mono />
                <Mask label="IBAN" value={a.iban} mono />
                <Mask label="SWIFT" value={a.swift} mono />
              </dl>
              <div className="mt-4 flex items-center gap-1.5 rounded-lg bg-cc-mist-50 px-3 py-2 text-[11px] text-cc-mist-500">
                <CalendarRange className="h-3.5 w-3.5 text-cc-green-500" />
                {a.statement_from
                  ? `${L("Statements cover", "الكشوف تغطي")} ${fmtDate(a.statement_from)} ${rangeArrow()} ${fmtDate(a.statement_to)}`
                  : L("No bank statement imported yet", "لم يُستورد كشف بنكي بعد")}
              </div>
              <div className="mt-3 grid grid-cols-4 gap-2 text-center">
                <Stat label={L("Deposits", "الإيداعات")} value={a.stats.deposits} />
                <Stat label={L("Withdrawals", "السحوبات")} value={a.stats.withdrawals} />
                <Stat label={L("Statement lines", "قيود الكشف")} value={a.stats.statement_lines} />
                <Stat label={L("Unmatched", "غير مطابقة")} value={a.stats.unmatched_lines} warn={a.stats.unmatched_lines > 0} />
              </div>
            </div>
          ))}
        </div>
      )}

      {editing && <AccountDialog account={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

function Mask({ label, value, mono }: { label: string; value: string | null; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] uppercase tracking-wide text-cc-mist-400">{label}</dt>
      <dd className={cn("truncate text-cc-mist-700", mono && "font-mono")} dir="ltr">
        {value === null ? <span className="text-cc-mist-300">—</span> : value || <span className="text-cc-mist-300">—</span>}
      </dd>
    </div>
  );
}

function Stat({ label, value, warn }: { label: string; value: number; warn?: boolean }) {
  return (
    <div className={cn("rounded-lg border px-1 py-1.5", warn ? "border-cc-amber-600/25 bg-cc-amber-100" : "border-cc-mist-100")}>
      <div className={cn("text-sm font-semibold tabular-nums", warn ? "text-cc-amber-600" : "text-cc-ink-900")}>{fmtNumber(value)}</div>
      <div className="truncate text-[10px] text-cc-mist-400">{label}</div>
    </div>
  );
}

function AccountDialog({ account, onClose }: { account: PlatformAccount | null; onClose: () => void }) {
  const { L } = useControl();
  const qc = useQueryClient();
  const [f, setF] = useState({
    label: account?.label ?? "",
    legal_entity: account?.legal_entity ?? "",
    bank_name: account?.bank_name ?? "",
    account_holder: account?.account_holder ?? "",
    account_number: "",
    iban: "",
    swift: account?.swift ?? "",
    country: account?.country ?? "",
    currency: account?.currency ?? "USD",
    purpose: account?.purpose ?? "client_money",
    is_active: account?.is_active ?? true,
    is_default_deposit: account?.is_default_deposit ?? false,
    is_default_payout: account?.is_default_payout ?? false,
  });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f, v: unknown) => setF((x) => ({ ...x, [k]: v }));

  const save = async () => {
    setBusy(true);
    try {
      const body: Record<string, unknown> = { ...f };
      // Numbers are only sent when typed — the stored (encrypted) ones are never shown back.
      if (!f.account_number) delete body.account_number;
      if (!f.iban) delete body.iban;
      if (account) await capi(`/finance/accounts/${account.id}/`, { method: "PATCH", body });
      else await capi("/finance/accounts/", { body });
      toast.success(L("Account saved — recorded in the audit trail.", "تم حفظ الحساب — وسُجّل في سجل التدقيق."));
      qc.invalidateQueries({ queryKey: ["control", "platform-accounts"] });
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
          <DialogTitle>{account ? L("Edit bank account", "تعديل الحساب البنكي") : L("Register a platform bank account", "تسجيل حساب بنكي للمنصة")}</DialogTitle>
          <DialogDescription>
            {L(
              "Account number and IBAN are encrypted at rest; only the last four digits are shown. Leave them empty to keep the stored ones.",
              "رقم الحساب والآيبان يُخزَّنان مشفّرين ولا يظهر منهما إلا آخر أربعة أرقام. اتركهما فارغين للإبقاء على المخزّن.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label={L("Account name", "اسم الحساب")}>
              <Input value={f.label} onChange={(e) => set("label", e.target.value)} placeholder={L("Client money — Emirates NBD USD", "أموال العملاء — بنك الإمارات دبي الوطني دولار")} />
            </Field>
          </div>
          <Field label={L("Legal entity", "الكيان القانوني")}>
            <Input value={f.legal_entity} onChange={(e) => set("legal_entity", e.target.value)} />
          </Field>
          <Field label={L("Bank", "البنك")}>
            <Input value={f.bank_name} onChange={(e) => set("bank_name", e.target.value)} />
          </Field>
          <Field label={L("Account holder", "صاحب الحساب")}>
            <Input value={f.account_holder} onChange={(e) => set("account_holder", e.target.value)} />
          </Field>
          <Field label={L("Country", "الدولة")}>
            <Input value={f.country} onChange={(e) => set("country", e.target.value)} />
          </Field>
          <Field label={L("Account number", "رقم الحساب")} hint={account?.account_number ? `${L("Stored", "المخزّن")}: ${account.account_number}` : undefined}>
            <Input dir="ltr" value={f.account_number} onChange={(e) => set("account_number", e.target.value)} autoComplete="off" />
          </Field>
          <Field label="IBAN" hint={account?.iban ? `${L("Stored", "المخزّن")}: ${account.iban}` : undefined}>
            <Input dir="ltr" value={f.iban} onChange={(e) => set("iban", e.target.value)} autoComplete="off" />
          </Field>
          <Field label="SWIFT / BIC">
            <Input dir="ltr" value={f.swift} onChange={(e) => set("swift", e.target.value.toUpperCase())} />
          </Field>
          <Field label={L("Currency (3 letters)", "العملة (3 أحرف)")}>
            <Input dir="ltr" maxLength={3} value={f.currency} onChange={(e) => set("currency", e.target.value.toUpperCase())} />
          </Field>
          <div className="sm:col-span-2">
            <Field label={L("Purpose", "الغرض")}>
              <Select value={f.purpose} onValueChange={(v) => set("purpose", v)}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PURPOSES.map(([k, en, ar]) => (
                    <SelectItem key={k} value={k}>
                      {L(en, ar)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>
          <div className="space-y-2 rounded-xl border border-cc-mist-100 bg-cc-mist-50 p-3 sm:col-span-2">
            {(
              [
                ["is_active", L("Active", "نشط")],
                ["is_default_deposit", L("Default account for bank deposits", "الحساب الافتراضي للإيداعات البنكية")],
                ["is_default_payout", L("Default account for payouts", "الحساب الافتراضي للمدفوعات الصادرة")],
              ] as const
            ).map(([k, t]) => (
              <label key={k} className="flex items-center justify-between gap-3 text-sm">
                {t}
                <Switch checked={f[k]} onCheckedChange={(v) => set(k, v)} />
              </label>
            ))}
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button disabled={busy || !f.label.trim()} onClick={save} className="bg-cc-ink-900 hover:bg-cc-ink-800">
            {busy && <Loader2 className="me-2 h-4 w-4 animate-spin" />}
            {L("Save", "حفظ")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
