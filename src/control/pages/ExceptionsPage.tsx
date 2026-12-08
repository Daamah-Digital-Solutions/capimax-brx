import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { fmtMoney, fmtNumber } from "../format";
import { DataTable, useDatasetMeta } from "../components/DataTable";
import { PageHeader } from "../components/Page";
import { ExceptionActions } from "../components/RowActions";
import type { GroupResult, QueryParams } from "../types";

const TABS: { key: string; en: string; ar: string; params: QueryParams }[] = [
  { key: "open", en: "Open", ar: "مفتوحة", params: { filters: { status: ["open"] } } },
  { key: "in_progress", en: "In progress", ar: "قيد المعالجة", params: { filters: { status: ["in_progress"] } } },
  { key: "resolved", en: "Resolved", ar: "محلولة", params: { filters: { status: ["resolved"] } } },
  { key: "dismissed", en: "Dismissed", ar: "مستبعدة", params: { filters: { status: ["dismissed"] } } },
  { key: "all", en: "All", ar: "الكل", params: {} },
];

/** M12-S6: every exception the reconciliations raised — who owns it, its age and what was done. */
export default function ExceptionsPage() {
  const { L, lang, valueLabel } = useControl();
  const [tab, setTab] = useState("open");
  const [kind, setKind] = useState<string | null>(null);
  const meta = useDatasetMeta("exceptions");
  const byKind = useQuery({
    queryKey: ["control", "exceptions-by-kind"],
    queryFn: () =>
      capi<GroupResult>("/datasets/exceptions/group/", {
        body: { filters: { open_only: true }, group_by: ["kind"], measures: [{ fn: "count" }, { fn: "sum", column: "amount", as: "amount" }] },
      }),
  });
  const byStatus = useQuery({
    queryKey: ["control", "exceptions-by-status"],
    queryFn: () => capi<GroupResult>("/datasets/exceptions/group/", { body: { group_by: ["status"], measures: [{ fn: "count" }] } }),
  });
  const kindCol = meta.data?.columns.find((c) => c.key === "kind");
  const kindLabel = (k: string) => {
    const ch = kindCol?.choices?.[k];
    return ch ? (lang === "ar" ? ch[1] : ch[0]) : valueLabel(k) ?? k.replace(/_/g, " ");
  };
  const statusCount = (s: string) => Number(byStatus.data?.groups.find((g) => g.status === s)?.m0 ?? 0);
  const current = TABS.find((x) => x.key === tab)!;
  const params: QueryParams = {
    ...current.params,
    filters: { ...(current.params.filters ?? {}), ...(kind ? { kind: [kind] } : {}) },
  };
  const kinds = [...(byKind.data?.groups ?? [])].sort((a, b) => Number(b.m0) - Number(a.m0));

  return (
    <div>
      <PageHeader
        code="M12-S6"
        title={L("Exceptions list", "قائمة الاستثناءات")}
        intro={L(
          "Everything the reconciliations flagged — unmatched payments, ledger and ownership differences, failed settlements, overdue installments, missing certificates. Each one has an owner, a status and a note trail.",
          "كل ما رصدته عمليات المطابقة — مدفوعات غير مطابقة وفروقات الدفاتر والملكية وتسويات فاشلة وأقساط متأخرة وشهادات ناقصة. لكل منها مسؤول وحالة وسجل ملاحظات.",
        )}
        actions={
          <Button asChild variant="outline" className="gap-1.5">
            <Link to="/control/finance/reconciliation">
              <RefreshCw className="h-4 w-4" />
              {L("Reconciliation runs", "عمليات المطابقة")}
            </Link>
          </Button>
        }
      />

      {kinds.length > 0 && (
        <div className="mb-4">
          <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-cc-mist-400">{L("Still open, by type · live accounts", "المفتوحة حسب النوع · الحسابات الفعلية")}</div>
          <div className="flex flex-wrap gap-2">
            {kinds.map((g) => {
              const k = String(g.kind);
              const active = kind === k;
              return (
                <button
                  key={k}
                  onClick={() => setKind(active ? null : k)}
                  className={cn(
                    "rounded-xl border px-3 py-2 text-start transition",
                    active ? "border-cc-green-500 bg-cc-green-50 shadow-sm" : "border-cc-mist-200 bg-white hover:border-cc-mist-300",
                  )}
                >
                  <div className="text-xs text-cc-mist-500">{kindLabel(k)}</div>
                  <div className="flex items-baseline gap-2">
                    <span className="text-lg font-semibold tabular-nums text-cc-ink-900">{fmtNumber(g.m0)}</span>
                    {Number(g.amount ?? 0) > 0 && <span className="text-xs tabular-nums text-cc-mist-500">{fmtMoney(g.amount, true)}</span>}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="mb-3 flex flex-wrap gap-1 rounded-xl border border-cc-mist-200 bg-white p-1">
        {TABS.map((x) => (
          <button
            key={x.key}
            onClick={() => setTab(x.key)}
            className={cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm", tab === x.key ? "bg-cc-ink-900 font-medium text-white" : "text-cc-mist-600 hover:bg-cc-mist-50")}
          >
            {L(x.en, x.ar)}
            {x.key !== "all" && (
              <span className={cn("rounded-full px-1.5 text-[10px] tabular-nums", tab === x.key ? "bg-white/20" : "bg-cc-mist-100 text-cc-mist-500")}>{fmtNumber(statusCount(x.key))}</span>
            )}
          </button>
        ))}
      </div>
      <DataTable
        key={`${tab}:${kind}`}
        dataset="exceptions"
        locked={params}
        title={kind ? `${L(current.en, current.ar)} · ${kindLabel(kind)}` : L(current.en, current.ar)}
        rowActions={(r, refresh) => (
          <ExceptionActions
            row={r}
            refresh={() => {
              refresh();
              byKind.refetch();
              byStatus.refetch();
            }}
          />
        )}
      />
    </div>
  );
}
