import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, CircleDashed, Clock, Loader2, Play, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { drillPath } from "../drill";
import { countLabel, fmtDateTime, fmtMoney, fmtNumber, toNum } from "../format";
import { DataTable, useDatasetMeta } from "../components/DataTable";
import { Card, ErrorBox, Loading, PageHeader } from "../components/Page";
import { ExceptionActions } from "../components/RowActions";
import type { Drill, Job } from "../types";

interface ReconRun {
  kind: string;
  en: string;
  ar: string;
  last: {
    id: string;
    started_at: string;
    finished_at: string | null;
    checked: number;
    matched: number;
    exceptions: number;
    summary: Record<string, unknown>;
  } | null;
}

interface ReconStatus {
  runs: ReconRun[];
  open_by_kind: { kind: string; label: string; open: number; amount: string | null; financial: boolean; drill: Drill }[];
  running: Job | null;
}

const KIND_NOTE: Record<string, [string, string]> = {
  gateway: ["Card and crypto gateway events against the payments they confirm — duplicates, reversals, amounts.", "أحداث بوابات البطاقات والعملات الرقمية مقابل الدفعات التي تؤكدها — التكرار والاسترجاع والمبالغ."],
  bank: ["Bank statement lines against bank top-ups and payouts, both ways.", "قيود كشوف البنك مقابل الشحن والصرف البنكي، في الاتجاهين."],
  ledger: ["Every wallet balance against the sum of its own entries.", "رصيد كل محفظة مقابل مجموع حركاتها."],
  onchain: ["Platform holdings against the token balances on the blockchain.", "ملكيات المنصة مقابل أرصدة التوكن على البلوكتشين."],
  certificates: ["Every completed investment has its ownership certificate.", "لكل استثمار مكتمل شهادة ملكية."],
  operations: ["Overdue installments, unlinked payments and transactions that did not settle.", "الأقساط المتأخرة والدفعات غير المرتبطة والعمليات التي لم تُسوَّ."],
};

/** M09-S8 — reconciliation: the six checks, their last results, and the open exceptions they raised. */
export default function ReconciliationPage() {
  const { L, can, lang } = useControl();
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["control", "recon-status"],
    queryFn: () => capi<ReconStatus>("/finance/reconciliation/"),
    refetchInterval: (q) => (q.state.data?.running ? 3000 : false),
  });
  // The summary below is live accounts only; the check cards count every record a check looked at,
  // test accounts included — say how many of the open exceptions belong to test accounts.
  const withTest = useQuery({
    queryKey: ["control", "recon-status", "with-test", status.dataUpdatedAt],
    queryFn: () => capi<ReconStatus>("/finance/reconciliation/?include_test=1"),
    enabled: !!status.data && !status.data.running,
  });
  const excMeta = useDatasetMeta("exceptions");
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"open" | "runs">("open");
  const [tableKey, setTableKey] = useState(0);
  const canRun = (can("edit", "full") || can("approve", "full")) && can("numbers", "full");
  const running = status.data?.running ?? null;
  const wasRunning = useRef(false);
  useEffect(() => {
    if (running) {
      wasRunning.current = true;
    } else if (wasRunning.current && status.data) {
      wasRunning.current = false;
      setTableKey((k) => k + 1);
      toast.success(L("Reconciliation finished — results updated.", "اكتملت المطابقة — وتحدثت النتائج."));
    }
  }, [running, status.data, L]);

  const run = async () => {
    setBusy(true);
    try {
      await capi<Job>("/finance/reconciliation/run/", { body: picked.length ? { kinds: picked } : {} });
      toast.success(L("Reconciliation started — results appear here in a moment.", "بدأت المطابقة — تظهر النتائج هنا خلال لحظات."));
      setPicked([]);
      await qc.invalidateQueries({ queryKey: ["control", "recon-status"] });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const kindLabel = (k: string, fallback: string) => {
    const ch = excMeta.data?.columns.find((c) => c.key === "kind")?.choices?.[k];
    return ch ? (lang === "ar" ? ch[1] : ch[0]) : fallback;
  };

  const s = status.data;
  // M09-S8: the financial differences (as K-29 counts them); the other checks are listed apart
  const finKinds = (s?.open_by_kind ?? []).filter((r) => r.financial);
  const otherKinds = (s?.open_by_kind ?? []).filter((r) => !r.financial);
  const openTotal = finKinds.reduce((a, r) => a + r.open, 0);
  const openAmount = finKinds.reduce((a, r) => a + (toNum(r.amount) ?? 0), 0);
  const allOpen = (s?.open_by_kind ?? []).reduce((a, r) => a + r.open, 0);
  const testOpen = withTest.data ? withTest.data.open_by_kind.reduce((a, r) => a + r.open, 0) - allOpen : 0;
  const tiles = (list: NonNullable<typeof s>["open_by_kind"], total: number) => (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {list.map((r) => {
        const label = kindLabel(r.kind, r.label);
        const ch = excMeta.data?.columns.find((c) => c.key === "kind")?.choices?.[r.kind];
        const to = drillPath(r.drill, ch ? { en: ch[0], ar: ch[1] } : label);
        const share = total ? (r.open / total) * 100 : 0;
        return (
          <Link
            key={r.kind}
            to={to ?? "#"}
            className="group rounded-xl border border-cc-mist-100 bg-cc-mist-50/60 px-3 py-2.5 transition hover:border-cc-green-500 hover:bg-cc-green-50"
          >
            <div className="flex items-baseline justify-between gap-2">
              <span className="truncate text-sm text-cc-mist-700 group-hover:text-cc-ink-900">{label}</span>
              <span className="text-lg font-semibold tabular-nums text-cc-amber-600">{fmtNumber(r.open)}</span>
            </div>
            <div className="mt-1 h-1 overflow-hidden rounded-full bg-cc-mist-200">
              <div className="h-full rounded-full bg-cc-amber-600" style={{ width: `${share}%` }} />
            </div>
            <div className="mt-1 text-[11px] text-cc-mist-500" dir="ltr">
              {r.amount !== null ? fmtMoney(r.amount) : "—"}
            </div>
          </Link>
        );
      })}
    </div>
  );
  const everRun = (s?.runs ?? []).some((r) => r.last);

  return (
    <div>
      <PageHeader
        code="M09-S8"
        title={L("Reconciliation", "المطابقة")}
        intro={L(
          "Six independent checks compare what the platform recorded with what the gateways, the banks, the wallets and the blockchain say. They run every night; run them now at any time. Each difference becomes an exception with an owner until it is resolved.",
          "ستة فحوص مستقلة تقارن ما سجلته المنصة بما تقوله بوابات الدفع والبنوك والمحافظ والبلوكتشين. تعمل كل ليلة، ويمكن تشغيلها الآن في أي وقت. كل فرق يصبح استثناءً له مسؤول حتى يُحل.",
        )}
        actions={
          canRun ? (
            <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" disabled={busy || !!running} onClick={run}>
              {busy || running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {running
                ? L("Running…", "جارٍ التشغيل…")
                : picked.length
                  ? L(`Run ${picked.length} selected`, `تشغيل ${picked.length} محددة`)
                  : L("Run all checks now", "تشغيل كل الفحوص الآن")}
            </Button>
          ) : undefined
        }
      />

      {status.isLoading ? (
        <Loading />
      ) : status.error ? (
        <ErrorBox error={status.error} />
      ) : (
        s && (
          <>
            {running && (
              <div className="mb-4 flex items-center gap-3 rounded-xl border border-cc-mist-200 bg-cc-mist-100 px-4 py-2.5 text-sm text-cc-ink-700">
                <Loader2 className="h-4 w-4 animate-spin" />
                <span className="flex-1">
                  {L("Reconciliation in progress", "المطابقة قيد التشغيل")} · <span className="font-mono text-xs">{running.ref}</span>
                </span>
                <div className="h-1.5 w-40 overflow-hidden rounded-full bg-cc-mist-100">
                  <div className="h-full rounded-full bg-cc-ink-700 transition-all" style={{ width: `${Math.max(5, running.progress || 0)}%` }} />
                </div>
              </div>
            )}

            <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {s.runs.map((r) => {
                const last = r.last;
                const rate = last && last.checked ? Math.round((last.matched / last.checked) * 1000) / 10 : null;
                const clean = last && last.exceptions === 0;
                const sel = picked.includes(r.kind);
                return (
                  <div
                    key={r.kind}
                    className={cn("rounded-2xl border bg-white p-4 shadow-sm transition", sel ? "border-cc-green-500 ring-1 ring-cc-green-500/40" : "border-cc-mist-200")}
                  >
                    <div className="mb-2 flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 font-semibold text-cc-ink-900">
                          {!last ? (
                            <CircleDashed className="h-4 w-4 text-cc-mist-300" />
                          ) : clean ? (
                            <CheckCircle2 className="h-4 w-4 text-cc-green-600" />
                          ) : (
                            <AlertTriangle className="h-4 w-4 text-cc-amber-600" />
                          )}
                          {L(r.en, r.ar)}
                        </div>
                        <p className="mt-0.5 text-[11px] leading-snug text-cc-mist-500">{KIND_NOTE[r.kind] ? L(...KIND_NOTE[r.kind]) : ""}</p>
                      </div>
                      {canRun && (
                        <label className="flex shrink-0 cursor-pointer items-center gap-1 text-[11px] text-cc-mist-500" title={L("Include in the next run", "ضمن التشغيل القادم")}>
                          <Checkbox
                            checked={sel}
                            disabled={!!running}
                            onCheckedChange={(v) => setPicked((p) => (v ? [...p, r.kind] : p.filter((x) => x !== r.kind)))}
                          />
                        </label>
                      )}
                    </div>
                    {last ? (
                      <>
                        <div className="grid grid-cols-3 gap-2 text-center">
                          {(
                            [
                              [L("Checked", "مفحوصة"), last.checked, "text-cc-ink-900"],
                              [L("Matched", "متطابقة"), last.matched, "text-cc-green-700"],
                              [L("Exceptions", "استثناءات"), last.exceptions, last.exceptions ? "text-cc-amber-600" : "text-cc-mist-400"],
                            ] as [string, number, string][]
                          ).map(([t, v, c]) => (
                            <div key={t} className="rounded-lg bg-cc-mist-50 px-1 py-1.5">
                              <div className={cn("text-base font-semibold tabular-nums", c)}>{fmtNumber(v)}</div>
                              <div className="text-[10px] text-cc-mist-500">{t}</div>
                            </div>
                          ))}
                        </div>
                        {rate !== null && (
                          <div className="mt-2.5">
                            <div className="mb-1 flex justify-between text-[10px] text-cc-mist-500">
                              <span>{L("Match rate", "نسبة التطابق")}</span>
                              <span className="tabular-nums" dir="ltr">{rate}%</span>
                            </div>
                            <div className="h-1.5 overflow-hidden rounded-full bg-cc-mist-100">
                              <div className={cn("h-full rounded-full", rate >= 99 ? "bg-cc-green-500" : rate >= 90 ? "bg-cc-green-500" : "bg-cc-amber-600")} style={{ width: `${Math.min(100, rate)}%` }} />
                            </div>
                          </div>
                        )}
                        <div className="mt-2.5 flex items-center gap-1 text-[11px] text-cc-mist-400">
                          <Clock className="h-3 w-3" />
                          {L("Last run", "آخر تشغيل")} {fmtDateTime(last.finished_at || last.started_at)}
                          {!last.finished_at && <span className="text-cc-ink-700">· {L("in progress", "قيد التشغيل")}</span>}
                        </div>
                      </>
                    ) : (
                      <p className="py-3 text-center text-xs text-cc-mist-400">{L("Not run yet.", "لم يُشغَّل بعد.")}</p>
                    )}
                  </div>
                );
              })}
            </div>

            <Card
              title={
                <span className="inline-flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-cc-green-500" />
                  {L("Financial differences by type", "الفروقات المالية حسب النوع")}
                </span>
              }
              actions={
                openTotal > 0 ? (
                  <span className="text-xs text-cc-mist-500">
                    <b className="tabular-nums text-cc-ink-900">{fmtNumber(openTotal)}</b> {L("open", "مفتوحة")} ·{" "}
                    <span dir="ltr" className="tabular-nums">{fmtMoney(openAmount)}</span>
                  </span>
                ) : undefined
              }
              className="mb-5"
            >
              {!everRun ? (
                <div className="flex items-center gap-2 py-2 text-sm text-cc-mist-500">
                  <CircleDashed className="h-4 w-4" />
                  {L("No check has run yet — run them to see the exceptions.", "لم يُشغَّل أي فحص بعد — شغّل الفحوص لعرض الاستثناءات.")}
                </div>
              ) : (
                <>
                  {finKinds.length === 0 ? (
                    <div className="flex items-center gap-2 py-2 text-sm text-cc-green-700">
                      <CheckCircle2 className="h-4 w-4" />
                      {L("No financial difference on live accounts — the money reconciles.", "لا توجد فروقات مالية على الحسابات الفعلية — الأموال متطابقة.")}
                    </div>
                  ) : (
                    tiles(finKinds, openTotal)
                  )}
                  {otherKinds.length > 0 && (
                    <div className="mt-4">
                      <h3 className="mb-2 text-xs font-semibold text-cc-mist-600">
                        {L("Other checks (operations, certificates, ownership) — not financial", "فحوص أخرى (العمليات والشهادات والملكية) — ليست مالية")}
                      </h3>
                      {tiles(otherKinds, otherKinds.reduce((a, r) => a + r.open, 0))}
                    </div>
                  )}
                </>
              )}
              {everRun && testOpen > 0 && (
                <p className="mt-3 text-[11px] text-cc-mist-400">
                  {L(
                    `Live accounts only. ${testOpen} more open exception(s) belong to test accounts — the check cards above count those too; switch on “Test data” in the list below to see them.`,
                    `الحسابات الفعلية فقط. يوجد ${countLabel(testOpen, ["", ""], ["استثناء مفتوح واحد آخر", "استثناءان مفتوحان آخران", "استثناءات مفتوحة أخرى", "استثناءً مفتوحاً آخر", "استثناء مفتوح آخر"])} من حسابات تجريبية — وتحسبها بطاقات الفحص أعلاه؛ فعّل «بيانات الاختبار» في القائمة أدناه لعرضها.`,
                  )}
                </p>
              )}
            </Card>
          </>
        )
      )}

      <div className="mb-3 flex gap-1 rounded-xl border border-cc-mist-200 bg-white p-1">
        {(
          [
            ["open", L("Open exceptions", "الاستثناءات المفتوحة")],
            ["runs", L("Run history", "سجل التشغيل")],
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
      {tab === "open" ? (
        <DataTable
          key={`exc:${tableKey}`}
          dataset="exceptions"
          title=""
          initial={{ filters: { open_only: true } }}
          rowActions={(r, refresh) => <ExceptionActions row={r} refresh={() => { refresh(); qc.invalidateQueries({ queryKey: ["control", "recon-status"] }); }} />}
        />
      ) : (
        <DataTable key={`runs:${tableKey}`} dataset="recon_runs" title="" />
      )}
    </div>
  );
}
