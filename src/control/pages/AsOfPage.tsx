import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, CalendarClock, Camera, History, Info, Search } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { drillPath } from "../drill";
import { AR_RECORDS, countLabel, fmtDate, fmtDateTime, fmtMoney, fmtNumber, isoDate, toNum } from "../format";
import { useStartJob } from "../useJob";
import { Card, Empty, ErrorBox, Loading, PageHeader } from "../components/Page";
import type { Drill } from "../types";

interface AsOfRes {
  date: string;
  available: boolean;
  snapshot: { id: string; as_of: string; kind: string } | null;
  reason_en?: string;
  reason_ar?: string;
  subjects: { subject: string; en: string; ar: string; records: number; parties: number; units: string | number | null; amount: string | number | null; drill: Drill }[];
}

interface SnapList {
  month_ends: { date: string; snapshot: string; as_of: string }[];
  first: string | null;
  latest: {
    id: string;
    as_of: string;
    kind: string;
    totals: Partial<Record<"rows" | "arrears" | "balances" | "reserved" | "lp_balances" | "arrears_count" | "holdings_units" | "holdings_value", string | number>>;
  }[];
}

const KIND: Record<string, [string, string]> = {
  daily: ["Daily", "يومية"],
  month_end: ["Month end", "نهاية الشهر"],
  manual: ["Manual", "يدوية"],
};

function yesterday() {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - 1);
  return isoDate(d);
}

/** M14-S3: the figures exactly as they stood at the close of a reference date (from the stored snapshots). */
export default function AsOfPage() {
  const { L, pick, can } = useControl();
  const startJob = useStartJob();
  const [date, setDate] = useState(yesterday());
  const [includeTest, setIncludeTest] = useState(false);
  const [asked, setAsked] = useState<{ date: string; includeTest: boolean } | null>(null);
  const snaps = useQuery({ queryKey: ["control", "snapshots"], queryFn: () => capi<SnapList>("/history/snapshots/") });
  const res = useQuery({
    queryKey: ["control", "as-of", asked],
    queryFn: () => capi<AsOfRes>("/history/as-of/", { body: { date: asked!.date, include_test: asked!.includeTest } }),
    enabled: !!asked,
  });
  const today = isoDate(new Date());
  const canSnap = can("numbers", "full") && can("edit", "full");

  const show = (d: string) => {
    if (!d) return;
    if (d > today) {
      toast.error(L("The reference date cannot be in the future.", "تاريخ المرجع لا يمكن أن يكون في المستقبل."));
      return;
    }
    setDate(d);
    setAsked({ date: d, includeTest });
  };

  const takeNow = async () => {
    const j = await startJob("/history/snapshots/take/", {});
    if (j) setTimeout(() => snaps.refetch(), 4000);
  };

  const r = res.data;
  const firstDate = snaps.data?.first ? isoDate(new Date(snaps.data.first)) : undefined;

  return (
    <div>
      <PageHeader
        code="M14"
        title={L("Figures as of a date", "الأرقام في تاريخ مرجعي")}
        intro={L(
          "See balances, arrears, holdings and reservations exactly as they stood at the close of any past day — read from the stored daily snapshots, never recalculated from today's data.",
          "اعرض الأرصدة والمتأخرات والحيازات والحجوزات كما كانت بالضبط عند إقفال أي يوم سابق — تُقرأ من اللقطات اليومية المحفوظة ولا يُعاد حسابها من بيانات اليوم.",
        )}
        crumbs={[{ label: L("History", "السجل التاريخي") }]}
        actions={
          <>
            <Button size="sm" variant="outline" className="gap-1.5" asChild>
              <Link to="/control/history/approved">
                <History className="h-4 w-4" />
                {L("Approved reports", "التقارير المعتمدة")}
              </Link>
            </Button>
            {canSnap && (
              <Button size="sm" variant="outline" className="gap-1.5" onClick={takeNow}>
                <Camera className="h-4 w-4" />
                {L("Take a snapshot now", "التقاط لقطة الآن")}
              </Button>
            )}
          </>
        }
      />

      <div className="mb-5 cc-card p-4 shadow-sm">
        <div className="flex flex-wrap items-end gap-3">
          <label className="block">
            <span className="mb-1 block text-xs font-medium text-cc-mist-600">{L("Reference date (close of day)", "تاريخ المرجع (إقفال اليوم)")}</span>
            <Input type="date" className="w-48" dir="ltr" value={date} max={today} min={firstDate} onChange={(e) => setDate(e.target.value)} />
          </label>
          <label className="inline-flex h-10 items-center gap-2 rounded-lg border border-cc-mist-200 px-3 text-xs text-cc-mist-600">
            <Switch checked={includeTest} onCheckedChange={setIncludeTest} />
            {L("Include test records", "تضمين سجلات الاختبار")}
          </label>
          <Button className="h-10 gap-1.5 bg-cc-ink-900 hover:bg-cc-ink-800" onClick={() => show(date)} disabled={!date}>
            <Search className="h-4 w-4" />
            {L("Show figures", "عرض الأرقام")}
          </Button>
        </div>
        {snaps.data && snaps.data.month_ends.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] text-cc-mist-400">{L("Month ends:", "نهايات الشهور:")}</span>
            {snaps.data.month_ends.map((m) => (
              <button
                key={m.snapshot}
                onClick={() => show(m.date)}
                className={cn(
                  "rounded-full border px-2.5 py-0.5 text-[11px] tabular-nums transition",
                  asked?.date === m.date ? "border-cc-green-500 bg-cc-green-50 font-semibold text-cc-green-700" : "border-cc-mist-200 text-cc-mist-600 hover:border-cc-green-500/60",
                )}
              >
                {fmtDate(m.date)}
              </button>
            ))}
          </div>
        )}
        {snaps.data && (
          <div className="mt-3 flex items-center gap-1.5 text-[11px] text-cc-mist-400">
            <Info className="h-3.5 w-3.5" />
            {snaps.data.first
              ? L(`History is available from ${fmtDate(firstDate)}.`, `السجل التاريخي متاح من ${fmtDate(firstDate)}.`)
              : L("No snapshot has been taken yet — history starts with the first daily snapshot.", "لم تُلتقط أي لقطة بعد — يبدأ السجل التاريخي من أول لقطة يومية.")}
          </div>
        )}
      </div>

      {!asked && <Empty>{L("Choose a date and press “Show figures”.", "اختر تاريخاً واضغط «عرض الأرقام».")}</Empty>}
      {asked && res.isLoading && <Loading />}
      {res.error && <ErrorBox error={res.error} />}
      {r && !r.available && (
        <div className="rounded-2xl border border-cc-amber-600/25 bg-cc-amber-100 p-5 text-sm text-cc-amber-600">
          <div className="mb-1 flex items-center gap-2 font-semibold">
            <CalendarClock className="h-4 w-4" />
            {L(`Figures unavailable for ${fmtDate(r.date)}`, `الأرقام غير متاحة في ${fmtDate(r.date)}`)}
          </div>
          {L(r.reason_en ?? "", r.reason_ar ?? "")}
        </div>
      )}
      {r && r.available && r.snapshot && (
        <div>
          <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-cc-mist-500">
            <CalendarClock className="h-4 w-4 text-cc-green-500" />
            {L("As of the close of", "كما في إقفال")} <span className="font-semibold text-cc-ink-900">{fmtDate(r.date)}</span>
            <span>·</span>
            {L("snapshot", "اللقطة")} <span>{fmtDateTime(r.snapshot.as_of)}</span>
            <span className="rounded-full bg-cc-mist-100 px-2 py-0.5 text-[10px]">
              {KIND[r.snapshot.kind] ? L(KIND[r.snapshot.kind][0], KIND[r.snapshot.kind][1]) : r.snapshot.kind}
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {r.subjects.map((s) => {
              const to = s.records ? drillPath(s.drill, `${pick(s)} · ${fmtDate(r.date)}`) : null;
              const units = toNum(s.units);
              const body = (
                <>
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-[12.5px] font-medium text-cc-mist-500">{pick(s)}</div>
                    {to && <ArrowUpRight className="h-4 w-4 text-cc-mist-300 transition group-hover:text-cc-green-500 rtl:-scale-x-100" />}
                  </div>
                  <div className="mt-2 text-2xl font-semibold tabular-nums text-cc-ink-900" dir="ltr" style={{ textAlign: "start" }}>
                    {s.amount === null || s.amount === undefined ? "—" : fmtMoney(s.amount, true)}
                  </div>
                  <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-cc-mist-500">
                    <span>
                      <b className="font-medium tabular-nums text-cc-mist-700">{countLabel(s.records, ["record", "records"], AR_RECORDS)}</b>
                    </span>
                    <span>
                      <b className="tabular-nums text-cc-mist-700">{fmtNumber(s.parties)}</b> {L("parties", "طرف")}
                    </span>
                    {units !== null && units !== 0 && (
                      <span>
                        <b className="tabular-nums text-cc-mist-700">{fmtNumber(units)}</b> {L("units", "وحدة")}
                      </span>
                    )}
                  </div>
                </>
              );
              return to ? (
                <Link key={s.subject} to={to} className="group cc-card p-4 shadow-sm transition hover:-translate-y-0.5 hover:border-cc-green-500/60 hover:shadow-md">
                  {body}
                </Link>
              ) : (
                <div key={s.subject} className="cc-card p-4 opacity-70 shadow-sm">
                  {body}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {snaps.data && snaps.data.latest.length > 0 && (
        <Card className="mt-6" title={L("Latest snapshots · live accounts", "أحدث اللقطات · الحسابات الفعلية")} bodyClass="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-cc-mist-50 text-[11px] uppercase tracking-wide text-cc-mist-500">
                <tr>
                  <th className="px-4 py-2 text-start font-medium">{L("Taken", "وقت الالتقاط")}</th>
                  <th className="px-4 py-2 text-start font-medium">{L("Type", "النوع")}</th>
                  <th className="px-4 py-2 text-end font-medium">{L("Rows", "السجلات")}</th>
                  <th className="px-4 py-2 text-end font-medium">{L("Available in wallets", "المتاح في المحافظ")}</th>
                  <th className="px-4 py-2 text-end font-medium">{L("Arrears", "المتأخرات")}</th>
                  <th className="px-4 py-2 text-end font-medium">{L("Holdings value", "قيمة الحيازات")}</th>
                  <th className="px-4 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-cc-mist-100">
                {snaps.data.latest.map((s) => {
                  // A snapshot taken in the early morning holds the close of the previous day.
                  const t = new Date(s.as_of);
                  if (t.getUTCHours() < 12) t.setUTCDate(t.getUTCDate() - 1);
                  const day = isoDate(t);
                  return (
                    <tr key={s.id} className="hover:bg-cc-green-50/60">
                      <td className="whitespace-nowrap px-4 py-2 tabular-nums" style={{ textAlign: "start" }}>
                        {fmtDateTime(s.as_of)}
                      </td>
                      <td className="px-4 py-2">{KIND[s.kind] ? L(KIND[s.kind][0], KIND[s.kind][1]) : s.kind}</td>
                      <td className="px-4 py-2 text-end tabular-nums" dir="ltr">{fmtNumber(s.totals?.rows)}</td>
                      <td className="px-4 py-2 text-end tabular-nums" dir="ltr">{fmtMoney(s.totals?.balances)}</td>
                      <td className="px-4 py-2 text-end tabular-nums" dir="ltr">{fmtMoney(s.totals?.arrears)}</td>
                      <td className="px-4 py-2 text-end tabular-nums" dir="ltr">{fmtMoney(s.totals?.holdings_value)}</td>
                      <td className="px-4 py-2 text-end">
                        <button className="text-xs text-cc-green-700 hover:underline" onClick={() => show(day > today ? today : day)}>
                          {L("Open", "فتح")}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      {snaps.error && <div className="mt-4"><ErrorBox error={snaps.error} /></div>}
    </div>
  );
}
