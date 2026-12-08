import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { BarChart3, FileStack, FileText, Layers, Search, UserRound } from "lucide-react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { useControl } from "../ControlContext";
import { Empty, ErrorBox, Loading, PageHeader } from "../components/Page";
import { KIND_LABEL, useLibrary, type LibraryReport } from "./reportParts";

const KIND_ICON: Record<string, React.ElementType> = { table: FileText, statement: UserRound, kpis: BarChart3, pack: FileStack };

/** M13-S1 — the 50 approved reports, by category, each opening its run screen. */
export default function ReportsLibraryPage() {
  const { L, pick } = useControl();
  const lib = useLibrary();
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");

  const reports = useMemo(() => {
    const all = lib.data?.reports ?? [];
    const needle = q.trim().toLowerCase();
    return all.filter(
      (r) =>
        (!cat || r.category === cat) &&
        (!needle || [r.code, r.en, r.ar, r.description_en, r.description_ar].some((t) => (t || "").toLowerCase().includes(needle))),
    );
  }, [lib.data, cat, q]);

  if (lib.isLoading) return <Loading />;
  if (lib.error) return <ErrorBox error={lib.error} />;
  const data = lib.data!;
  const count = (k: string) => data.reports.filter((r) => r.category === k).length;
  const grouped = data.categories.map((c) => ({ c, items: reports.filter((r) => r.category === c.key) })).filter((g) => g.items.length);

  return (
    <div>
      <PageHeader
        code="M13-S1"
        title={L("Reports library", "مكتبة التقارير")}
        intro={L(
          `${data.reports.length} approved reports. Open one to choose the period (and the investor, property, provider or broker for statements), see it on screen, export it to Excel, CSV or PDF, save it as a template or schedule it.`,
          `${data.reports.length} تقريراً معتمداً. افتح أي تقرير لاختيار الفترة (والمستثمر أو العقار أو المزود أو الوسيط للكشوف)، واعرضه على الشاشة، وصدّره إلى Excel أو CSV أو PDF، أو احفظه كقالب أو جدوله.`,
        )}
        actions={
          <>
            <Link to="/control/reports/builder" className="inline-flex items-center gap-1.5 rounded-lg bg-cc-ink-900 px-3 py-2 text-sm font-medium text-white hover:bg-cc-ink-800">
              <Layers className="h-4 w-4" />
              {L("Custom report", "تقرير مخصص")}
            </Link>
            <Link to="/control/reports/templates" className="inline-flex items-center gap-1.5 rounded-lg border border-cc-mist-200 bg-white px-3 py-2 text-sm text-cc-mist-700 hover:bg-cc-mist-50">
              {L("Saved templates", "القوالب المحفوظة")}
            </Link>
          </>
        }
      />

      <div className="mb-5 flex flex-col gap-3 cc-card/70 p-3 lg:flex-row lg:items-center">
        <div className="relative lg:w-72">
          <Search className="pointer-events-none absolute start-3 top-1/2 h-4 w-4 -translate-y-1/2 text-cc-mist-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Search reports…", "ابحث في التقارير…")} className="ps-9" />
        </div>
        <div className="flex flex-wrap gap-1">
          <Chip active={!cat} onClick={() => setCat("")} label={L("All", "الكل")} n={data.reports.length} />
          {data.categories.map((c) => (
            <Chip key={c.key} active={cat === c.key} onClick={() => setCat(c.key)} label={pick(c)} n={count(c.key)} />
          ))}
        </div>
      </div>

      {grouped.length === 0 && <Empty>{L("No report matches your search.", "لا يوجد تقرير مطابق لبحثك.")}</Empty>}
      <div className="space-y-7">
        {grouped.map(({ c, items }) => (
          <section key={c.key}>
            <h2 className="mb-2.5 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-cc-green-700">
              {pick(c)}
              <span className="rounded-full bg-cc-green-500/10 px-2 text-[11px] tabular-nums">{items.length}</span>
            </h2>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {items.map((r) => (
                <ReportTile key={r.code} r={r} />
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

function Chip({ active, onClick, label, n }: { active: boolean; onClick: () => void; label: string; n: number }) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition",
        active ? "bg-cc-ink-900 font-medium text-white shadow-sm" : "text-cc-mist-600 hover:bg-cc-mist-100",
      )}
    >
      {label}
      <span className={cn("rounded-full px-1.5 text-[10px] tabular-nums", active ? "bg-white/20" : "bg-cc-mist-100 text-cc-mist-500")}>{n}</span>
    </button>
  );
}

function ReportTile({ r }: { r: LibraryReport }) {
  const { L, lang } = useControl();
  const Icon = KIND_ICON[r.kind] ?? FileText;
  const isPack = r.kind === "pack";
  const kind = r.subject ? (["Statement", "كشف"] as [string, string]) : KIND_LABEL[r.kind] ?? ["Report", "تقرير"];
  const to = isPack ? "/control/packs/new" : `/control/reports/run/${r.code}`;
  return (
    <Link
      to={to}
      className="group flex flex-col cc-card p-4 shadow-sm transition hover:-translate-y-0.5 hover:border-cc-green-500/60 hover:shadow-md"
    >
      <div className="mb-2 flex items-start gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-cc-ink-900 to-cc-ink-600 text-[#e9cf74]">
          <Icon className="h-4 w-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="font-mono text-[11px] font-semibold text-cc-green-700">{r.code}</span>
            <span className="rounded-md bg-cc-mist-100 px-1.5 py-0.5 text-[10px] text-cc-mist-500">{lang === "ar" ? kind[1] : kind[0]}</span>
          </div>
          <h3 className="mt-0.5 text-sm font-semibold leading-snug text-cc-ink-900 group-hover:text-cc-green-700">{lang === "ar" ? r.ar : r.en}</h3>
        </div>
      </div>
      <p className="line-clamp-2 flex-1 text-xs leading-relaxed text-cc-mist-500">{lang === "ar" ? r.description_ar : r.description_en}</p>
      <div className="mt-3 flex flex-wrap gap-1.5 text-[10px] text-cc-mist-500">
        {r.subject && (
          <span className="rounded-full border border-cc-mist-200 bg-cc-mist-100 px-2 py-0.5 text-cc-ink-700">
            {L("Per", "لكل")} {lang === "ar" ? r.subject_ar : r.subject_en}
          </span>
        )}
        {r.uses_period && <span className="rounded-full border border-cc-mist-200 px-2 py-0.5">{L("By period", "حسب الفترة")}</span>}
        {r.sections.length > 1 && (
          <span className="rounded-full border border-cc-mist-200 px-2 py-0.5">
            {r.sections.length} {L("sections", "أقسام")}
          </span>
        )}
        {r.kpis.length > 0 && (
          <span className="rounded-full border border-cc-mist-200 px-2 py-0.5">
            {r.kpis.length} {L("indicators", "مؤشرات")}
          </span>
        )}
        {isPack && <span className="rounded-full border border-cc-amber-600/25 bg-cc-amber-100 px-2 py-0.5 text-cc-amber-600">{L("Prepared in funding packs", "يُجهَّز في حزم التمويل")}</span>}
      </div>
    </Link>
  );
}
