import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileUp, Info, Link2, Link2Off, Loader2, RefreshCw, Search } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi, cupload, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { fmtDate, fmtMoney, fmtNumber, isoDate, toNum } from "../format";
import { DataTable } from "../components/DataTable";
import { Card, Field, PageHeader } from "../components/Page";
import { StatusBadge } from "../components/StatusBadge";
import type { QueryResult, Row } from "../types";
import { usePlatformAccounts } from "./AccountsPage";

interface ImportResult {
  batch: string;
  imported: number;
  duplicates: number;
  matched: number;
  errors: string[];
}

/** M09-S6 — import the bank statement, match each line to the platform record it settles. */
export default function BankReconPage() {
  const { L, can } = useControl();
  const qc = useQueryClient();
  const accounts = usePlatformAccounts();
  const editable = can("edit", "full") && can("numbers", "full");
  const canImport = editable && can("bank", "view");
  const [account, setAccount] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<"" | "import" | "rematch">("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [view, setView] = useState<"unmatched" | "all" | "missing">("unmatched");
  const [tableKey, setTableKey] = useState(0);

  const refresh = () => {
    setTableKey((k) => k + 1);
    qc.invalidateQueries({ queryKey: ["control", "platform-accounts"] });
  };

  const doImport = async () => {
    if (!account || !file) return;
    setBusy("import");
    try {
      const form = new FormData();
      form.append("account", account);
      form.append("file", file);
      const r = await cupload<ImportResult>("/finance/statements/import/", form);
      setResult(r);
      toast.success(L(`${r.imported} lines imported, ${r.matched} matched`, `استُورد ${r.imported} قيد وطوبق ${r.matched}`));
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  const rematch = async () => {
    setBusy("rematch");
    try {
      const r = await capi<{ matched: number }>("/finance/statements/rematch/", { body: {} });
      toast.success(L(`${r.matched} more lines matched`, `طوبق ${r.matched} قيد إضافي`));
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };

  return (
    <div>
      <PageHeader
        code="M09-S6"
        title={L("Bank reconciliation", "المطابقة البنكية")}
        intro={L(
          "Import each platform account's bank statement (CSV from online banking). Every line is matched to the deposit or withdrawal it settles; what stays unmatched — and every bank transfer missing from the statement — goes to the exceptions list with an owner.",
          "استورد كشف كل حساب بنكي للمنصة (CSV من الخدمات المصرفية الإلكترونية). يُطابَق كل قيد بالإيداع أو السحب الذي يسوّيه، وما يبقى بلا مطابقة — وكل تحويل بنكي غائب عن الكشف — يذهب إلى قائمة الاستثناءات مع مسؤول.",
        )}
        actions={
          editable ? (
            <Button variant="outline" size="sm" className="gap-1.5 bg-white" disabled={!!busy} onClick={rematch}>
              {busy === "rematch" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              {L("Re-run matching", "إعادة المطابقة")}
            </Button>
          ) : undefined
        }
      />

      <div className="mb-5 grid gap-4 lg:grid-cols-3">
        <Card title={L("Import a statement", "استيراد كشف")} className="lg:col-span-2">
          {canImport ? (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label={L("Platform bank account", "حساب المنصة البنكي")}>
                  <Select value={account} onValueChange={setAccount}>
                    <SelectTrigger>
                      <SelectValue placeholder={L("Choose the account", "اختر الحساب")} />
                    </SelectTrigger>
                    <SelectContent>
                      {(accounts.data ?? []).map((a) => (
                        <SelectItem key={a.id} value={a.id}>
                          {a.label} · {a.currency}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </Field>
                <Field label={L("Statement file (CSV, up to 5 MB)", "ملف الكشف (CSV حتى 5 ميجابايت)")}>
                  <label className="flex h-10 cursor-pointer items-center gap-2 rounded-md border border-dashed border-cc-mist-300 bg-cc-mist-50 px-3 text-sm text-cc-mist-600 hover:border-cc-green-500">
                    <FileUp className="h-4 w-4 text-cc-green-500" />
                    <span className="truncate">{file ? file.name : L("Choose a file…", "اختر ملفاً…")}</span>
                    <input type="file" accept=".csv,.txt,text/csv" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                  </label>
                </Field>
              </div>
              <div className="flex items-center justify-between gap-3">
                <p className="text-[11px] text-cc-mist-400">
                  {L(
                    "Columns are recognised in English or Arabic: date, amount (or credit / debit), reference, description, counterparty, currency. A line already imported is skipped.",
                    "تُتعرَّف الأعمدة بالعربية أو الإنجليزية: التاريخ، المبلغ (أو دائن / مدين)، المرجع، الوصف، الطرف، العملة. القيد المستورد سابقاً يُتجاوز.",
                  )}
                </p>
                <Button disabled={!account || !file || !!busy} onClick={doImport} className="shrink-0 gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800">
                  {busy === "import" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
                  {L("Import & match", "استيراد ومطابقة")}
                </Button>
              </div>
              {result && (
                <div className="rounded-xl border border-cc-green-200 bg-cc-green-50/60 p-3">
                  <div className="flex items-center gap-2 text-sm font-medium text-cc-green-700">
                    <CheckCircle2 className="h-4 w-4" />
                    {L("Import done", "اكتمل الاستيراد")} <span className="font-mono text-[11px] text-cc-green-600">#{result.batch}</span>
                  </div>
                  <div className="mt-2 grid grid-cols-3 gap-2 text-center">
                    {(
                      [
                        [L("Imported", "مستوردة"), result.imported],
                        [L("Already imported", "مستوردة سابقاً"), result.duplicates],
                        [L("Matched", "مطابقة"), result.matched],
                      ] as [string, number][]
                    ).map(([t, v]) => (
                      <div key={t} className="rounded-lg bg-white px-2 py-1.5">
                        <div className="text-lg font-semibold tabular-nums text-cc-ink-900">{fmtNumber(v)}</div>
                        <div className="text-[11px] text-cc-mist-500">{t}</div>
                      </div>
                    ))}
                  </div>
                  {result.errors.length > 0 && (
                    <div className="mt-2 rounded-lg border border-cc-amber-600/25 bg-cc-amber-100 p-2 text-[11px] text-cc-amber-600">
                      <div className="mb-1 font-semibold">{L(`${result.errors.length} lines could not be read`, `تعذرت قراءة ${result.errors.length} قيد`)}</div>
                      <ul className="max-h-24 list-inside list-disc overflow-y-auto" dir="ltr">
                        {result.errors.map((e, i) => (
                          <li key={i}>{e}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <p className="text-sm text-cc-mist-400">{L("Your role can view the statement lines but not import statements.", "صلاحيتك تسمح بعرض قيود الكشف دون استيراد الكشوف.")}</p>
          )}
        </Card>
        <Card title={<span className="inline-flex items-center gap-1.5"><Info className="h-4 w-4 text-cc-green-500" />{L("How lines are matched", "كيف تتم المطابقة")}</span>}>
          <ul className="space-y-2 text-xs leading-relaxed text-cc-mist-600">
            <li>
              <b className="text-cc-ink-900">{L("Money in", "الأموال الواردة")}</b> —{" "}
              {L(
                "a bank-transfer top-up with the same reference (in the reference or description) and the same amount; otherwise the same amount within ±5 days, only when exactly one top-up fits.",
                "شحن بتحويل بنكي بنفس المرجع (في المرجع أو الوصف) ونفس المبلغ؛ وإلا فنفس المبلغ خلال ±5 أيام، فقط إذا انطبق شحن واحد بالضبط.",
              )}
            </li>
            <li>
              <b className="text-cc-ink-900">{L("Money out", "الأموال الصادرة")}</b> —{" "}
              {L(
                "an executed bank withdrawal with the same transfer reference, or the same amount (gross, or net of the fee) within ±5 days when only one fits.",
                "سحب بنكي منفذ بنفس مرجع التحويل، أو نفس المبلغ (الإجمالي أو بعد خصم الرسوم) خلال ±5 أيام إذا انطبق سحب واحد فقط.",
              )}
            </li>
            <li>{L("Never a guess: when two records fit, the line stays for staff to match by hand.", "لا تخمين: إذا انطبق سجلان يبقى القيد ليطابقه الموظف يدوياً.")}</li>
          </ul>
        </Card>
      </div>

      <div className="mb-3 flex gap-1 rounded-xl border border-cc-mist-200 bg-white p-1">
        {(
          [
            ["unmatched", L("Unmatched lines", "قيود غير مطابقة")],
            ["all", L("All statement lines", "كل قيود الكشف")],
            ["missing", L("Platform transfers missing from the statement", "تحويلات المنصة غير الموجودة في الكشف")],
          ] as const
        ).map(([k, t]) => (
          <button
            key={k}
            onClick={() => setView(k)}
            className={cn("rounded-lg px-3 py-1.5 text-sm transition", view === k ? "bg-cc-ink-900 font-medium text-white shadow-sm" : "text-cc-mist-600 hover:bg-cc-mist-50")}
          >
            {t}
          </button>
        ))}
      </div>
      {view === "missing" ? (
        <>
          <p className="mb-2 text-xs text-cc-mist-500">
            {L(
              "Bank deposits and withdrawals the platform recorded that no imported statement shows (for dates the statements cover), and bank transfers with no platform account recorded — each an open exception.",
              "إيداعات وسحوبات بنكية سجلتها المنصة ولا يظهرها أي كشف مستورد (في التواريخ التي تغطيها الكشوف)، وتحويلات بنكية لم يُسجل لها حساب منصة — كل منها استثناء مفتوح.",
            )}
          </p>
          <DataTable
            key={`missing:${tableKey}`}
            dataset="exceptions"
            title=""
            initial={{ filters: { kind: ["bank_missing", "bank_no_account"], open_only: true, still_present: true } }}
          />
        </>
      ) : (
        <DataTable
          key={`${view}:${tableKey}`}
          dataset="statement_lines"
          title=""
          initial={view === "unmatched" ? { filters: { unmatched: true } } : undefined}
          rowActions={editable ? (r, refreshRow) => <MatchAction row={r} refresh={refreshRow} /> : undefined}
        />
      )}
    </div>
  );
}

function MatchAction({ row, refresh }: { row: Row; refresh: () => void }) {
  const { L } = useControl();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const matched = !!row.matched;
  const unmatch = async () => {
    setBusy(true);
    try {
      await capi(`/finance/statements/${row._id}/match/`, { body: { kind: "" } });
      toast.success(L("Match removed — recorded in the audit trail.", "أُزيلت المطابقة — وسُجّل ذلك في سجل التدقيق."));
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      {matched ? (
        <Button size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs" disabled={busy} onClick={unmatch}>
          {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Link2Off className="h-3 w-3" />}
          {L("Unmatch", "إلغاء المطابقة")}
        </Button>
      ) : (
        <Button size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs" onClick={() => setOpen(true)}>
          <Link2 className="h-3 w-3" />
          {L("Match", "مطابقة")}
        </Button>
      )}
      {open && <MatchDialog row={row} onClose={() => setOpen(false)} onDone={refresh} />}
    </>
  );
}

function shiftDate(d: string | undefined, days: number) {
  const base = d ? new Date(`${String(d).slice(0, 10)}T00:00:00Z`) : new Date();
  base.setUTCDate(base.getUTCDate() + days);
  return isoDate(base);
}

function MatchDialog({ row, onClose, onDone }: { row: Row; onClose: () => void; onDone: () => void }) {
  const { L } = useControl();
  const amount = toNum(row.amount);
  const incoming = amount === null ? true : amount > 0;
  const [kind, setKind] = useState<"deposit" | "gateway_payout" | "withdrawal" | "lp_withdrawal">(incoming ? "deposit" : "withdrawal");
  const [payoutRef, setPayoutRef] = useState("");
  const booked = row.booked ? String(row.booked) : undefined;
  const [q, setQ] = useState("");
  const [wide, setWide] = useState(false);
  const [pickedId, setPickedId] = useState("");
  const [busy, setBusy] = useState(false);
  const span = wide ? 30 : 7;
  // candidates are searched by the date the money moved: credited (top-ups) or executed (withdrawals)
  const dataset = kind === "deposit" ? "deposits" : kind === "lp_withdrawal" ? "lp_transactions" : "withdrawals";
  const body = useMemo(() => {
    const around = { from: shiftDate(booked, -span), to: shiftDate(booked, span) };
    const base = { page_size: 50, include_test: true, q: q || undefined };
    if (kind === "deposit")
      return { ...base, columns: ["ref", "date", "party", "amount", "reference", "status"], filters: { method: ["bank"], status: ["completed"], credited_on: around } };
    if (kind === "lp_withdrawal")
      return { ...base, columns: ["ref", "processed", "lp", "amount", "reference", "status"], filters: { type: ["withdrawal"], method: ["bank"], status: ["completed"], processed: around } };
    return { ...base, columns: ["ref", "processed", "party", "amount", "fee", "payout_ref", "status"], filters: { method: ["bank"], status: ["completed"], executed: around } };
  }, [q, booked, span, kind]);
  const cands = useQuery({
    queryKey: ["control", "match-cands", kind, body],
    queryFn: () => capi<QueryResult>(`/datasets/${dataset}/query/`, { body }),
    enabled: kind !== "gateway_payout",
  });
  const target = amount === null ? null : Math.abs(amount);
  const fits = (r: Row) => {
    if (target === null) return false;
    const a = toNum(r.amount);
    const fee = toNum(r.fee) ?? 0;
    return a !== null && (Math.abs(a - target) < 0.01 || (!incoming && Math.abs(a - fee - target) < 0.01));
  };
  const rows = [...(cands.data?.rows ?? [])].sort((a, b) => Number(fits(b)) - Number(fits(a)));

  const save = async () => {
    setBusy(true);
    try {
      await capi(`/finance/statements/${row._id}/match/`, { body: { kind, id: kind === "gateway_payout" ? payoutRef.trim() : pickedId } });
      toast.success(L("Line matched — recorded in the audit trail.", "طوبق القيد — وسُجّل ذلك في سجل التدقيق."));
      onDone();
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{L("Match the bank line", "مطابقة القيد البنكي")}</DialogTitle>
          <DialogDescription>
            {fmtDate(booked)} · <span dir="ltr" className="font-semibold tabular-nums text-cc-ink-900">{fmtMoney(amount)}</span> ·{" "}
            {String(row.description ?? row.reference ?? "")}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex gap-1 rounded-lg border border-cc-mist-200 p-0.5">
              {(incoming
                ? ([["deposit", L("A bank top-up", "شحن بنكي")], ["gateway_payout", L("A gateway payout (Stripe / NOWPayments)", "تحويل من بوابة الدفع (Stripe / NOWPayments)")]] as const)
                : ([["withdrawal", L("A client's withdrawal", "سحب عميل")], ["lp_withdrawal", L("A liquidity provider's withdrawal", "سحب مزود سيولة")]] as const)
              ).map(([k, t]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => { setKind(k); setPickedId(""); }}
                  className={cn("rounded-md px-2 py-1 text-xs", kind === k ? "bg-cc-ink-900 text-white" : "text-cc-mist-600 hover:bg-cc-mist-50")}
                >
                  {t}
                </button>
              ))}
            </div>
            {kind !== "gateway_payout" && (
              <>
                <div className="relative min-w-[12rem] flex-1">
                  <Search className="pointer-events-none absolute start-2.5 top-2.5 h-4 w-4 text-cc-mist-400" />
                  <Input className="h-9 ps-8 text-sm" value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Reference or email…", "المرجع أو البريد…")} />
                </div>
                <label className="flex items-center gap-1.5 text-xs text-cc-mist-500">
                  <input type="checkbox" checked={wide} onChange={(e) => setWide(e.target.checked)} />
                  {L("Search ±30 days", "البحث ±30 يوماً")}
                </label>
              </>
            )}
          </div>
          {kind === "gateway_payout" ? (
            <div className="space-y-1.5">
              <label className="text-xs text-cc-mist-600">{L("The gateway's payout reference (e.g. Stripe po_…)", "مرجع التحويل لدى البوابة (مثل po_… في Stripe)")}</label>
              <Input dir="ltr" value={payoutRef} onChange={(e) => setPayoutRef(e.target.value)} placeholder="po_…" />
              <p className="text-[11px] text-cc-mist-400">
                {L("One gateway payout carries many card / crypto payments together, so it is matched by the gateway's own payout reference.", "تحويل البوابة الواحد يضم عدة دفعات بطاقة أو كريبتو معاً، لذلك يُطابق بمرجع التحويل لدى البوابة نفسها.")}
              </p>
            </div>
          ) : (
          <div className="max-h-72 overflow-y-auto rounded-xl border border-cc-mist-100">
            {cands.isLoading ? (
              <div className="flex justify-center py-8">
                <Loader2 className="h-5 w-5 animate-spin text-cc-green-500" />
              </div>
            ) : rows.length === 0 ? (
              <div className="py-8 text-center text-sm text-cc-mist-400">{L("No candidate records in these dates.", "لا توجد سجلات مرشحة في هذه التواريخ.")}</div>
            ) : (
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-cc-mist-50 text-[11px] uppercase text-cc-mist-500">
                  <tr>
                    <th className="px-3 py-2 text-start">{L("Reference", "المرجع")}</th>
                    <th className="px-3 py-2 text-start">{L("Date", "التاريخ")}</th>
                    <th className="px-3 py-2 text-start">{L("Party", "الطرف")}</th>
                    <th className="px-3 py-2 text-end">{L("Amount", "المبلغ")}</th>
                    <th className="px-3 py-2 text-start">{L("Status", "الحالة")}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr
                      key={r._id}
                      onClick={() => setPickedId(r._id)}
                      className={cn(
                        "cursor-pointer border-t border-cc-mist-50",
                        pickedId === r._id ? "bg-cc-green-50" : "hover:bg-cc-mist-50",
                      )}
                    >
                      <td className="px-3 py-1.5 font-mono text-xs">
                        <span className="inline-flex items-center gap-1.5">
                          <input type="radio" readOnly checked={pickedId === r._id} />
                          {String(r.ref ?? r._id.slice(0, 8))}
                        </span>
                        {(r.reference || r.payout_ref) ? <div className="ps-5 text-[10px] text-cc-mist-400">{String(r.reference || r.payout_ref)}</div> : null}
                      </td>
                      <td className="px-3 py-1.5 text-xs">{fmtDate(r.processed ?? r.date)}</td>
                      <td className="max-w-[12rem] truncate px-3 py-1.5 text-xs">{String(r.party ?? r.lp ?? "—")}</td>
                      <td className="px-3 py-1.5 text-end tabular-nums" dir="ltr">
                        <span className={cn(fits(r) && "rounded bg-cc-green-100 px-1 font-semibold text-cc-green-700")}>{fmtMoney(r.amount)}</span>
                      </td>
                      <td className="px-3 py-1.5">{r.status ? <StatusBadge value={String(r.status)} /> : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          )}
          {kind !== "gateway_payout" && (
            <p className="text-[11px] text-cc-mist-400">
              {L("Amounts equal to the line (or net of the fee for withdrawals) are highlighted and listed first.", "المبالغ المساوية للقيد (أو بعد خصم الرسوم للسحوبات) مميزة ومعروضة أولاً.")}
            </p>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button disabled={(kind === "gateway_payout" ? payoutRef.trim().length < 4 : !pickedId) || busy} onClick={save} className="bg-cc-ink-900 hover:bg-cc-ink-800">
            {busy && <Loader2 className="me-2 h-4 w-4 animate-spin" />}
            {L("Match this record", "مطابقة هذا السجل")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
