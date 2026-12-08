import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRightLeft, Info, Loader2, Plus } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { dataPath } from "../drill";
import { fmtDate, isoDate, toNum, decimalInput } from "../format";
import { DataTable } from "../components/DataTable";
import { Card, Field, PageHeader } from "../components/Page";
import type { QueryResult, Row } from "../types";
import { Link } from "react-router-dom";

interface FxSaved {
  id: number;
  currency: string;
  rate_date: string;
  rate_to_usd: string;
  created: boolean;
  payments_restamped: number;
}

function fmtRate(v: unknown) {
  const n = toNum(v);
  if (n === null) return "—";
  return n.toLocaleString("en-US", { maximumFractionDigits: 8, minimumFractionDigits: 2 });
}

/** Exchange rates (DF-07): the USD value of each currency per day, stamped on every converted transaction. */
export default function FxPage() {
  const { L, can } = useControl();
  const editable = can("edit", "full") && can("numbers", "full");
  const [open, setOpen] = useState<null | { currency?: string }>(null);
  const [tableKey, setTableKey] = useState(0);

  const recent = useQuery({
    queryKey: ["control", "fx-latest", tableKey],
    queryFn: () => capi<QueryResult>("/datasets/fx_rates/query/", { body: { page_size: 500, sort: "-date", columns: ["date", "currency", "rate", "source"] } }),
  });
  const latest = useMemo(() => {
    const seen = new Map<string, { row: Row; prev?: Row }>();
    for (const r of recent.data?.rows ?? []) {
      const c = String(r.currency ?? "").toUpperCase();
      if (!c) continue;
      const cur = seen.get(c);
      if (!cur) seen.set(c, { row: r });
      else if (!cur.prev) cur.prev = r;
    }
    return [...seen.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [recent.data]);

  return (
    <div>
      <PageHeader
        code="M09"
        title={L("Exchange rates", "أسعار الصرف")}
        intro={L(
          "All reports are in US dollars. A transaction in another currency keeps its original amount and the rate of its own date, so a closed month never changes when rates move. Record a rate here and any payment waiting for it is converted straight away.",
          "كل التقارير بالدولار الأمريكي. العملية بعملة أخرى تحتفظ بمبلغها الأصلي وسعر صرف يومها، فلا يتغير الشهر المغلق عندما تتحرك الأسعار. سجّل السعر هنا وتُحوَّل فوراً أي دفعة كانت تنتظره.",
        )}
        actions={
          editable ? (
            <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => setOpen({})}>
              <Plus className="h-4 w-4" />
              {L("Record a rate", "تسجيل سعر")}
            </Button>
          ) : undefined
        }
      />

      <Card
        title={L("Latest rate per currency", "آخر سعر لكل عملة")}
        className="mb-5"
        actions={<span className="text-[11px] text-cc-mist-400">{L("USD value of one unit", "قيمة الوحدة الواحدة بالدولار")}</span>}
      >
        {recent.isLoading ? (
          <div className="flex justify-center py-6">
            <Loader2 className="h-5 w-5 animate-spin text-cc-green-500" />
          </div>
        ) : latest.length === 0 ? (
          <div className="flex items-start gap-2 rounded-xl bg-cc-mist-50 p-3 text-sm text-cc-mist-500">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-cc-green-500" />
            {L(
              "No rates recorded yet. Every transaction so far is in US dollars; record a rate when a payment arrives in another currency.",
              "لم تُسجل أسعار بعد. كل العمليات حتى الآن بالدولار الأمريكي؛ سجّل سعراً عند وصول دفعة بعملة أخرى.",
            )}
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {latest.map(([cur, { row, prev }]) => {
              const now = toNum(row.rate);
              const before = toNum(prev?.rate);
              const ch = now !== null && before ? ((now - before) / before) * 100 : null;
              return (
                <div key={cur} className="rounded-xl border border-cc-mist-200 bg-white p-3">
                  <div className="flex items-center justify-between">
                    <Link
                      to={dataPath("fx_rates", { filters: { currency: cur } }, { en: `Exchange rates · ${cur}`, ar: `أسعار الصرف · ${cur}` })}
                      className="inline-flex items-center gap-1.5 font-mono text-sm font-semibold text-cc-ink-900 hover:text-cc-green-700"
                    >
                      <ArrowRightLeft className="h-3.5 w-3.5 text-cc-green-500" />
                      {cur} → USD
                    </Link>
                    {editable && (
                      <button className="text-[11px] text-cc-ink-700 hover:underline" onClick={() => setOpen({ currency: cur })}>
                        {L("New rate", "سعر جديد")}
                      </button>
                    )}
                  </div>
                  <div className="mt-1 text-xl font-semibold tabular-nums text-cc-ink-900" dir="ltr">
                    {fmtRate(row.rate)}
                  </div>
                  <div className="mt-0.5 flex items-center justify-between text-[11px] text-cc-mist-500">
                    <span>
                      {fmtDate(row.date)} · {String(row.source || "—")}
                    </span>
                    {ch !== null && (
                      <span className={ch >= 0 ? "text-cc-green-700" : "text-cc-red-600"} dir="ltr">
                        {ch >= 0 ? "+" : ""}
                        {ch.toFixed(2)}%
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <DataTable key={tableKey} dataset="fx_rates" title={L("All recorded rates", "كل الأسعار المسجلة")} />

      {open && (
        <FxDialog
          initialCurrency={open.currency}
          onClose={() => setOpen(null)}
          onSaved={() => setTableKey((k) => k + 1)}
        />
      )}
    </div>
  );
}

function FxDialog({ initialCurrency, onClose, onSaved }: { initialCurrency?: string; onClose: () => void; onSaved: () => void }) {
  const { L } = useControl();
  const [currency, setCurrency] = useState(initialCurrency ?? "");
  const [day, setDay] = useState(isoDate(new Date()));
  const [rate, setRate] = useState("");
  const [source, setSource] = useState("");
  const [busy, setBusy] = useState(false);
  const cur = currency.trim().toUpperCase();
  const n = Number(rate);
  const valid = /^[A-Z0-9]{3,12}$/.test(cur) && cur !== "USD" && !!day && rate !== "" && Number.isFinite(n) && n > 0;

  const save = async () => {
    setBusy(true);
    try {
      const r = await capi<FxSaved>("/finance/fx/", { body: { currency: cur, rate_date: day, rate_to_usd: rate.trim(), source: source.trim() || undefined } });
      toast.success(
        r.created ? L(`${cur} rate recorded`, `سُجّل سعر ${cur}`) : L(`${cur} rate for that date updated`, `حُدّث سعر ${cur} لذلك التاريخ`),
        r.payments_restamped
          ? { description: L(`${r.payments_restamped} waiting payments converted with it.`, `حُوّلت به ${r.payments_restamped} دفعة كانت تنتظره.`) }
          : undefined,
      );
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
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{L("Record an exchange rate", "تسجيل سعر صرف")}</DialogTitle>
          <DialogDescription>
            {L(
              "One rate per currency per day. Entering a date that already has a rate replaces it; the change is kept in the audit trail.",
              "سعر واحد لكل عملة في اليوم. إدخال تاريخ له سعر يستبدله، ويُحفظ التغيير في سجل التدقيق.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={L("Currency code", "رمز العملة")} hint={L("e.g. EUR, AED, SAR, EGP", "مثل EUR أو AED أو SAR أو EGP")}>
            <Input value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} maxLength={12} className="font-mono uppercase" dir="ltr" placeholder="EUR" />
          </Field>
          <Field label={L("Rate date", "تاريخ السعر")}>
            <Input type="date" value={day} max={isoDate(new Date())} onChange={(e) => setDay(e.target.value)} dir="ltr" />
          </Field>
          <Field label={L("USD value of 1 unit", "قيمة الوحدة الواحدة بالدولار")} hint={cur && n > 0 ? `1 ${cur} = ${fmtRate(n)} USD · 1 USD = ${fmtRate(1 / n)} ${cur}` : undefined}>
            <Input value={rate} onChange={(e) => setRate(decimalInput(e.target.value, true))} inputMode="decimal" dir="ltr" placeholder="1.0850" />
          </Field>
          <Field label={L("Source", "المصدر")}>
            <Input value={source} onChange={(e) => setSource(e.target.value)} maxLength={60} placeholder={L("Central bank, ECB…", "البنك المركزي…")} />
          </Field>
        </div>
        {cur === "USD" && <p className="text-xs text-cc-red-600">{L("USD is the reporting currency — it has no rate.", "الدولار هو عملة التقارير — ليس له سعر صرف.")}</p>}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {L("Cancel", "إلغاء")}
          </Button>
          <Button disabled={!valid || busy} onClick={save} className="bg-cc-ink-900 hover:bg-cc-ink-800">
            {busy && <Loader2 className="me-2 h-4 w-4 animate-spin" />}
            {L("Save rate", "حفظ السعر")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
