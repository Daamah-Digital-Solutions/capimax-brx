import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownLeft, ArrowUpRight, Banknote, FileDown, HandCoins, Landmark, Layers } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { dataPath, type Title } from "../drill";
import { fmtMoney, fmtNumber, toNum } from "../format";
import { DataTable, useDatasetMeta } from "../components/DataTable";
import { KpiCard, useKpiDefs } from "../components/Kpi";
import { Card, Empty, ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import type { GroupResult, Kpi, Period } from "../types";

const BOOKS = ["revenue", "client_money", "payable"] as const;
type Book = (typeof BOOKS)[number];

const BOOK_STYLE: Record<Book, { color: string; icon: typeof Banknote; en: string; ar: string; short: [string, string]; note: [string, string] }> = {
  revenue: {
    color: "#2FAD6F",
    icon: Banknote,
    en: "Platform revenue & fees",
    ar: "إيرادات المنصة ورسومها",
    short: ["Revenue", "الإيرادات"],
    note: ["The platform's own money: fees earned, net of what it gives back.", "أموال المنصة الخاصة: الرسوم المحققة بعد خصم ما تردّه."],
  },
  client_money: {
    color: "#0A2928",
    icon: Landmark,
    en: "Client money",
    ar: "أموال العملاء",
    short: ["Client money", "أموال العملاء"],
    note: ["Cash that entered or left the platform from or to clients — never mixed with revenue.", "النقد الداخل إلى المنصة أو الخارج منها من العملاء وإليهم — لا يُخلط أبداً بالإيرادات."],
  },
  payable: {
    color: "#1F5A56",
    icon: HandCoins,
    en: "Party payables",
    ar: "مستحقات الأطراف",
    short: ["Payables", "المستحقات"],
    note: ["What was allocated to owners, brokers and investors in the period and credited to their wallets.", "ما خُصص للملاك والوسطاء والمستثمرين خلال الفترة وأضيف إلى محافظهم."],
  },
};

const DIMENSIONS: [string, string, string][] = [
  ["entity", "Legal entity", "الكيان القانوني"],
  ["country", "Country", "الدولة"],
  ["currency", "Original currency", "العملة الأصلية"],
  ["category", "Operation type", "نوع العملية"],
  ["property", "Property", "العقار"],
];

interface Grp {
  [k: string]: unknown;
}

function useGroup(dataset: string, body: unknown, enabled = true) {
  return useQuery({
    queryKey: ["control", "group", dataset, body],
    queryFn: () => capi<GroupResult>(`/datasets/${dataset}/group/`, { body }),
    enabled,
  });
}

/** M09-S9 — client money kept apart from platform revenue, with the payables allocated to parties (DF-04, M09-C7). */
export default function MoneyPage() {
  const { L, lang, valueLabel } = useControl();
  const [preset, setPreset] = useState<Preset>("ytd");
  const [period, setPeriod] = useState<Period>(presetPeriod("ytd"));
  const [dim, setDim] = useState("entity");
  const meta = useDatasetMeta("platform_ledger");
  const defs = useKpiDefs();

  const kpis = useQuery({
    queryKey: ["control", "money-kpis", period],
    queryFn: () => capi<Kpi[]>("/kpis/compute/", { body: { codes: ["K-25", "K-27", "K-28", "K-29"], period, compare: "previous" } }),
  });
  const books = useGroup("platform_ledger", {
    period,
    group_by: ["book", "category"],
    measures: [
      { fn: "sum", column: "amount", as: "amount" },
      { fn: "count", as: "n" },
    ],
  });
  const trend = useGroup("platform_ledger", {
    period,
    group_by: ["period:month", "book"],
    measures: [{ fn: "sum", column: "amount", as: "amount" }],
  });
  const split = useGroup("platform_ledger", {
    period,
    group_by: [dim, "book"],
    measures: [{ fn: "sum", column: "amount", as: "amount" }],
  });

  const choice = (col: string, v: unknown) => {
    const ch = meta.data?.columns.find((c) => c.key === col)?.choices?.[String(v)];
    return ch ? (lang === "ar" ? ch[1] : ch[0]) : valueLabel(String(v ?? "")) ?? String(v ?? "").replace(/_/g, " ");
  };

  const byBook = useMemo(() => {
    const out: Record<string, { total: number; n: number; cats: { category: string; amount: number; n: number }[] }> = {};
    for (const b of BOOKS) out[b] = { total: 0, n: 0, cats: [] };
    for (const g of (books.data?.groups ?? []) as Grp[]) {
      const b = String(g.book);
      if (!out[b]) continue;
      const amount = toNum(g.amount) ?? 0;
      const n = toNum(g.n) ?? 0;
      out[b].total += amount;
      out[b].n += n;
      out[b].cats.push({ category: String(g.category), amount, n });
    }
    for (const b of BOOKS) out[b].cats.sort((a, c) => Math.abs(c.amount) - Math.abs(a.amount));
    return out;
  }, [books.data]);

  const trendRows = useMemo(() => {
    const m = new Map<string, Record<string, number | string>>();
    for (const g of (trend.data?.groups ?? []) as Grp[]) {
      const key = String(g["period:month"] ?? "").slice(0, 7);
      if (!key) continue;
      const row = m.get(key) ?? { month: key, revenue: 0, client_money: 0, payable: 0 };
      row[String(g.book)] = toNum(g.amount) ?? 0;
      m.set(key, row);
    }
    const keys = [...m.keys()].sort();
    if (!keys.length) return [];
    // Fill the empty months between the first entry and the period's end (never past this month),
    // so a quiet month shows as zero instead of silently disappearing from the axis.
    const thisMonth = new Date().toISOString().slice(0, 7);
    const periodEnd = String(period.to ?? "").slice(0, 7);
    let last = keys[keys.length - 1];
    const cap = periodEnd && periodEnd < thisMonth ? periodEnd : thisMonth;
    if (cap > last) last = cap;
    const out: Record<string, number | string>[] = [];
    let [y, mo] = keys[0].split("-").map(Number);
    for (let i = 0; i < 240; i++) {
      const key = `${y}-${String(mo).padStart(2, "0")}`;
      out.push(m.get(key) ?? { month: key, revenue: 0, client_money: 0, payable: 0 });
      if (key >= last) break;
      mo += 1;
      if (mo > 12) { mo = 1; y += 1; }
    }
    return out;
  }, [trend.data, period.to]);

  const splitRows = useMemo(() => {
    const m = new Map<string, { key: string; raw: unknown; revenue: number; client_money: number; payable: number }>();
    for (const g of (split.data?.groups ?? []) as Grp[]) {
      const k = g[dim] === null || g[dim] === undefined || g[dim] === "" ? "" : String(g[dim]);
      const row = m.get(k) ?? { key: k, raw: g[dim] ?? null, revenue: 0, client_money: 0, payable: 0 };
      const b = String(g.book) as Book;
      if (b in row) row[b] = toNum(g.amount) ?? 0;
      m.set(k, row);
    }
    return [...m.values()].sort((a, b) => Math.abs(b.revenue) + Math.abs(b.client_money) - (Math.abs(a.revenue) + Math.abs(a.client_money)));
  }, [split.data, dim]);

  const monthLabel = (s: string) => {
    const d = new Date(`${s}-01T00:00:00`);
    return isNaN(d.getTime()) ? s : d.toLocaleDateString(lang === "ar" ? "ar-EG" : "en-GB", { month: "short", year: "2-digit" });
  };
  const drill = (filters: Record<string, unknown>, title: Title, where?: Record<string, unknown>) =>
    dataPath("platform_ledger", { filters, period, ...(where ? { where } : {}) }, title);
  const cm = byBook.client_money;
  const cmIn = cm.cats.filter((c) => c.amount > 0).reduce((a, c) => a + c.amount, 0);
  const cmOut = cm.cats.filter((c) => c.amount < 0).reduce((a, c) => a + c.amount, 0);

  return (
    <div>
      <PageHeader
        code="M09-S9"
        title={L("Client money & revenue", "أموال العملاء والإيرادات")}
        intro={L(
          "Three separate books built from the source records: the platform's revenue, client money, and what was allocated to parties. Every figure opens the entries behind it, each linked to its original record.",
          "ثلاثة دفاتر منفصلة مبنية من السجلات المصدر: إيرادات المنصة، وأموال العملاء، وما خُصص للأطراف. كل رقم يفتح القيود المكوّنة له، وكل قيد مرتبط بسجله الأصلي.",
        )}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {/* M09-D: the financial statements by legal entity, country, currency and operation type, as files */}
            <Link
              to="/control/reports/run/R-35"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-cc-mist-200 bg-white px-3 text-sm text-cc-ink-900 hover:border-cc-green-500"
            >
              <FileDown className="h-4 w-4" />
              {L("Download statements", "تنزيل القوائم")}
            </Link>
            <PeriodPicker preset={preset} period={period} onChange={(a, b) => { setPreset(a); setPeriod(b); }} />
          </div>
        }
      />

      {kpis.data && (
        <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {kpis.data.map((k) => (
            <KpiCard key={k.code} k={k} def={defs.data?.kpis.find((d) => d.code === k.code)} />
          ))}
        </div>
      )}

      {books.isLoading ? (
        <Loading />
      ) : books.error ? (
        <ErrorBox error={books.error} />
      ) : (
        <div className="mb-5 grid gap-4 lg:grid-cols-3">
          {BOOKS.map((b) => {
            const st = BOOK_STYLE[b];
            const Icon = st.icon;
            const bk = byBook[b];
            const max = Math.max(1, ...bk.cats.map((c) => Math.abs(c.amount)));
            return (
              <section key={b} className="flex flex-col cc-card p-4 shadow-sm">
                <div className="mb-1 flex items-center gap-2">
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg" style={{ background: `${st.color}14`, color: st.color }}>
                    <Icon className="h-4 w-4" />
                  </span>
                  <h2 className="text-sm font-semibold text-cc-ink-900">{L(st.en, st.ar)}</h2>
                </div>
                <p className="mb-3 text-[11px] leading-snug text-cc-mist-500">{L(...st.note)}</p>
                <Link to={drill({ book: [b] }, { en: st.en, ar: st.ar })} className="mb-1 block text-2xl font-semibold tabular-nums text-cc-ink-900 hover:text-cc-green-700" dir="ltr">
                  {fmtMoney(bk.total)}
                </Link>
                <div className="mb-3 text-[11px] text-cc-mist-400">
                  {fmtNumber(bk.n)} {bk.n === 1 ? L("entry", "قيد") : L("entries", "قيد")}
                  {b === "client_money" && (cmIn || cmOut) ? (
                    <span className="ms-2 inline-flex items-center gap-2">
                      <span className="inline-flex items-center text-cc-green-700" dir="ltr">
                        <ArrowDownLeft className="h-3 w-3" />
                        {fmtMoney(cmIn, true)}
                      </span>
                      <span className="inline-flex items-center text-cc-red-600" dir="ltr">
                        <ArrowUpRight className="h-3 w-3" />
                        {fmtMoney(Math.abs(cmOut), true)}
                      </span>
                    </span>
                  ) : null}
                </div>
                {bk.cats.length === 0 ? (
                  <p className="mt-auto rounded-lg bg-cc-mist-50 py-3 text-center text-xs text-cc-mist-400">{L("No entries in this period.", "لا توجد قيود في هذه الفترة.")}</p>
                ) : (
                  <ul className="mt-auto space-y-1.5">
                    {bk.cats.map((c) => (
                      <li key={c.category}>
                        <Link to={drill({ book: [b], category: [c.category] }, `${L(st.en, st.ar)} · ${choice("category", c.category)}`)} className="group block rounded-md px-1 py-0.5 hover:bg-cc-mist-50">
                          <div className="flex items-baseline justify-between gap-2 text-xs">
                            <span className="truncate text-cc-mist-600 group-hover:text-cc-ink-900">{choice("category", c.category)}</span>
                            <span className={cn("tabular-nums font-medium", c.amount < 0 ? "text-cc-red-600" : "text-cc-ink-900")} dir="ltr">
                              {fmtMoney(c.amount)}
                            </span>
                          </div>
                          <div className="mt-0.5 h-1 overflow-hidden rounded-full bg-cc-mist-100">
                            <div className="h-full rounded-full" style={{ width: `${(Math.abs(c.amount) / max) * 100}%`, background: c.amount < 0 ? "#C23B3B" : st.color }} />
                          </div>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            );
          })}
        </div>
      )}

      <div className="mb-5 grid gap-4 xl:grid-cols-5">
        <Card title={L("Month by month", "شهراً بشهر")} className="xl:col-span-3">
          {trend.isLoading ? (
            <Loading />
          ) : trendRows.length === 0 ? (
            <Empty>{L("No entries in this period.", "لا توجد قيود في هذه الفترة.")}</Empty>
          ) : (
            <div className="h-72" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={trendRows} margin={{ top: 8, right: 8, left: 8, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E4E9E7" />
                  <XAxis dataKey="month" tickFormatter={monthLabel} tick={{ fontSize: 11, fill: "#6B7B78" }} axisLine={false} tickLine={false} />
                  <YAxis tickFormatter={(v) => fmtMoney(v, true)} tick={{ fontSize: 11, fill: "#6B7B78" }} axisLine={false} tickLine={false} width={70} />
                  <RTooltip
                    formatter={(v: number, name: string) => [fmtMoney(v), L(BOOK_STYLE[name as Book]?.en ?? name, BOOK_STYLE[name as Book]?.ar ?? name)]}
                    labelFormatter={(l) => monthLabel(String(l))}
                    contentStyle={{ borderRadius: 12, fontSize: 12 }}
                  />
                  <Legend formatter={(name: string) => <span className="text-xs text-cc-mist-600">{L(BOOK_STYLE[name as Book]?.en ?? name, BOOK_STYLE[name as Book]?.ar ?? name)}</span>} />
                  {BOOKS.map((b) => (
                    <Bar key={b} dataKey={b} fill={BOOK_STYLE[b].color} radius={[3, 3, 0, 0]} maxBarSize={28} />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card
          title={
            <span className="inline-flex items-center gap-1.5">
              <Layers className="h-4 w-4 text-cc-green-500" />
              {L("Statement by", "كشف حسب")}
            </span>
          }
          actions={
            <div className="flex flex-wrap gap-1">
              {DIMENSIONS.map(([k, en, ar]) => (
                <button
                  key={k}
                  onClick={() => setDim(k)}
                  className={cn("rounded-md px-2 py-0.5 text-[11px] transition", dim === k ? "bg-cc-ink-900 text-white" : "bg-cc-mist-100 text-cc-mist-600 hover:bg-cc-mist-200")}
                >
                  {L(en, ar)}
                </button>
              ))}
            </div>
          }
          className="xl:col-span-2"
        >
          {split.isLoading ? (
            <Loading />
          ) : split.error ? (
            <ErrorBox error={split.error} />
          ) : splitRows.length === 0 ? (
            <Empty>{L("No entries in this period.", "لا توجد قيود في هذه الفترة.")}</Empty>
          ) : (
            <div className="max-h-72 overflow-y-auto">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-white text-[10px] uppercase text-cc-mist-400">
                  <tr>
                    <th className="py-1.5 text-start font-medium">{L(DIMENSIONS.find((d) => d[0] === dim)![1], DIMENSIONS.find((d) => d[0] === dim)![2])}</th>
                    {BOOKS.map((b) => (
                      <th key={b} className="py-1.5 text-end font-medium">
                        <span className="me-1 inline-block h-2 w-2 rounded-full" style={{ background: BOOK_STYLE[b].color }} />
                        {L(...BOOK_STYLE[b].short)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {splitRows.map((r) => {
                    const label = r.key === "" ? L("Not set", "غير محدد") : dim === "category" ? choice("category", r.key) : r.key;
                    return (
                      <tr key={r.key} className="border-t border-cc-mist-50">
                        <td className="max-w-[9rem] truncate py-1.5 text-cc-mist-700" title={label}>{label}</td>
                        {BOOKS.map((b) => (
                          <td key={b} className="py-1.5 text-end tabular-nums" dir="ltr">
                            {r[b] ? (
                              <Link className="hover:text-cc-green-700 hover:underline" to={drill({ book: [b] }, `${label} · ${L(BOOK_STYLE[b].en, BOOK_STYLE[b].ar)}`, { [dim]: r.raw })}>
                                {fmtMoney(r[b], true)}
                              </Link>
                            ) : (
                              <span className="text-cc-mist-300">—</span>
                            )}
                          </td>
                        ))}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <DataTable key={JSON.stringify(period)} dataset="platform_ledger" title={L("Ledger entries", "قيود الدفتر")} initial={{ period }} />
    </div>
  );
}
