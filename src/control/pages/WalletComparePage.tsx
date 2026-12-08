import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Coins, Link2, Play, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { dataPath } from "../drill";
import { countLabel, fmtDateTime, fmtMoney, fmtNumber } from "../format";
import { DataTable } from "../components/DataTable";
import { PageHeader } from "../components/Page";
import { ExceptionActions } from "../components/RowActions";
import { useStartJob } from "../useJob";
import type { GroupResult, QueryParams } from "../types";

interface ReconStatus {
  runs: { kind: string; en: string; ar: string; last: { id: string; started_at: string; finished_at: string | null; checked: number; matched: number; exceptions: number } | null }[];
  running: unknown;
}

const TABS: { key: string; en: string; ar: string; dataset: string; params: QueryParams; exceptions?: boolean }[] = [
  { key: "diff", en: "Ownership differences", ar: "فروقات الملكية", dataset: "exceptions", params: { filters: { kind: ["ownership_diff"], open_only: true } }, exceptions: true },
  { key: "holdings", en: "Internal holdings (with wallet)", ar: "الحيازات الداخلية (مع المحفظة)", dataset: "holdings", params: { filters: { status: ["active"] } } },
  { key: "chain", en: "Blockchain wallets", ar: "محافظ البلوك تشين", dataset: "chain_wallets", params: {} },
  { key: "runs", en: "On-chain checks", ar: "عمليات الفحص على البلوكشين", dataset: "recon_runs", params: { filters: { kind: ["onchain"] } } },
];

/** M10-S4: the money side (wallet balances, holdings) against the digital side (units on-chain). */
export default function WalletComparePage() {
  const { L, can } = useControl();
  const startJob = useStartJob();
  const [tab, setTab] = useState("diff");
  const status = useQuery({ queryKey: ["control", "recon-status"], queryFn: () => capi<ReconStatus>("/finance/reconciliation/?include_test=1"), refetchInterval: (q) => (q.state.data?.running ? 4000 : false) });
  const money = useQuery({
    queryKey: ["control", "compare-money"],
    queryFn: () => capi<GroupResult>("/datasets/wallets/group/", { body: { measures: [{ fn: "sum", column: "available", as: "bal" }, { fn: "count", as: "n" }] } }),
  });
  const held = useQuery({
    queryKey: ["control", "compare-held"],
    queryFn: () =>
      capi<GroupResult>("/datasets/holdings/group/", {
        body: { filters: { status: ["active"] }, measures: [{ fn: "sum", column: "units", as: "units" }, { fn: "sum", column: "value", as: "value" }, { fn: "count", as: "n" }] },
      }),
  });
  const diffs = useQuery({
    queryKey: ["control", "compare-diffs"],
    queryFn: () => capi<GroupResult>("/datasets/exceptions/group/", { body: { filters: { kind: ["ownership_diff"], open_only: true }, measures: [{ fn: "count" }] } }),
  });
  const onchain = status.data?.runs.find((r) => r.kind === "onchain")?.last;
  const current = TABS.find((x) => x.key === tab)!;
  const canRun = (can("edit", "full") || can("approve", "full")) && can("numbers", "full");
  const nDiff = Number(diffs.data?.totals?.m0 ?? 0);

  const tiles = [
    {
      icon: Coins,
      en: "Client money in wallets",
      ar: "أموال العملاء في المحافظ",
      value: fmtMoney(money.data?.totals?.bal, true),
      sub: L(`${fmtNumber(money.data?.totals?.n)} wallets`, countLabel(money.data?.totals?.n, ["", ""], ["محفظة واحدة", "محفظتان", "محافظ", "محفظة", "محفظة"])),
      to: dataPath("wallets", {}, { en: "Wallets", ar: "المحافظ" }),
    },
    {
      icon: Link2,
      en: "Units held (internal record)",
      ar: "الوحدات المملوكة (السجل الداخلي)",
      value: fmtNumber(held.data?.totals?.units),
      sub: L(`${fmtNumber(held.data?.totals?.n)} holdings · ${fmtMoney(held.data?.totals?.value, true)}`, `${countLabel(held.data?.totals?.n, ["", ""], ["حيازة واحدة", "حيازتان", "حيازات", "حيازة", "حيازة"])} · ${fmtMoney(held.data?.totals?.value, true)}`),
      to: dataPath("holdings", { filters: { status: ["active"] } }, { en: "Active holdings", ar: "الحيازات القائمة" }),
    },
    {
      icon: onchain && onchain.exceptions === 0 ? CheckCircle2 : TriangleAlert,
      en: "Last on-chain check",
      ar: "آخر فحص على البلوكشين",
      value: onchain ? `${fmtNumber(onchain.matched)} / ${fmtNumber(onchain.checked)}` : L("Not run yet", "لم يُشغّل بعد"),
      sub: onchain ? `${L("matched", "مطابقة")} · ${fmtDateTime(onchain.finished_at ?? onchain.started_at)}` : "",
      to: dataPath("recon_runs", { filters: { kind: ["onchain"] } }, { en: "On-chain checks", ar: "عمليات الفحص على البلوكشين" }),
    },
    {
      icon: TriangleAlert,
      en: "Open ownership differences",
      ar: "فروقات ملكية مفتوحة",
      value: fmtNumber(nDiff),
      sub: nDiff ? L("internal record ≠ chain", "السجل الداخلي ≠ البلوكشين") : L("internal record = chain", "السجل الداخلي = البلوكشين"),
      tone: nDiff ? "text-cc-red-600" : "text-cc-green-600",
      to: dataPath("exceptions", { filters: { kind: ["ownership_diff"], open_only: true } }, { en: "Ownership differences", ar: "فروقات الملكية" }),
    },
  ];

  return (
    <div>
      <PageHeader
        code="M10-S4"
        title={L("Financial vs digital comparison", "مقارنة المالي بالرقمي")}
        intro={L(
          "Every holding in the platform's records is checked against the units its owner's wallet actually holds on the property's smart contract. Any difference becomes an exception with an owner until it is resolved.",
          "تُطابق كل حيازة في سجلات المنصة مع الوحدات الموجودة فعلاً في محفظة مالكها على العقد الذكي للعقار. وأي فرق يصبح استثناءً له مسؤول حتى يُعالج.",
        )}
        actions={
          canRun && (
            <Button className="gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" disabled={!!status.data?.running} onClick={async () => { await startJob("/finance/reconciliation/run/", { kinds: ["onchain"] }); status.refetch(); }}>
              <Play className="h-4 w-4" />
              {status.data?.running ? L("Check running…", "الفحص جارٍ…") : L("Run on-chain check", "تشغيل الفحص على البلوكشين")}
            </Button>
          )
        }
      />
      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {tiles.map((t) => (
          <Link key={t.en} to={t.to} className="group cc-card p-4 shadow-sm transition hover:border-cc-green-500/60">
            <div className="flex items-center gap-2 text-xs text-cc-mist-500">
              <t.icon className={cn("h-4 w-4", t.tone ?? "text-cc-green-700")} />
              {L(t.en, t.ar)}
            </div>
            <div className={cn("mt-1 text-2xl font-semibold tabular-nums", t.tone ?? "text-cc-ink-900")}>{t.value}</div>
            {t.sub && <div className="mt-0.5 text-xs text-cc-mist-400">{t.sub}</div>}
          </Link>
        ))}
      </div>
      <div className="mb-3 flex flex-wrap gap-1 rounded-xl border border-cc-mist-200 bg-white p-1">
        {TABS.map((x) => (
          <button key={x.key} onClick={() => setTab(x.key)} className={cn("rounded-lg px-3 py-1.5 text-sm", tab === x.key ? "bg-cc-ink-900 font-medium text-white" : "text-cc-mist-600 hover:bg-cc-mist-50")}>
            {L(x.en, x.ar)}
          </button>
        ))}
      </div>
      <DataTable
        key={tab}
        dataset={current.dataset}
        initial={current.params}
        title={L(current.en, current.ar)}
        rowActions={current.exceptions ? (r, refresh) => <ExceptionActions row={r} refresh={() => { refresh(); diffs.refetch(); }} /> : undefined}
      />
    </div>
  );
}
