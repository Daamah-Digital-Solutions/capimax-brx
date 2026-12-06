import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Search, Sparkles } from "lucide-react";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { dataPath, recordPath } from "../drill";
import { fmtCountry, fmtDate, fmtDateTime, fmtMoney, fmtNumber, fmtPct } from "../format";
import { Empty, ErrorBox, Loading, PageHeader } from "../components/Page";

interface Hit {
  dataset: string;
  entity: string;
  id: string;
  title: string;
  dataset_name: string;
  module: string;
  ref?: string;
  fields: Record<string, unknown>;
  types?: Record<string, string>;
  labels?: Record<string, [string, string]>;
}
interface SearchRes {
  q: string;
  exact: Hit[];
  results: { dataset: string; en: string; ar: string; module: string; entity: string; total: number; hits: Hit[] }[];
}

/** The first few fields of a hit, each shown the way its column is shown in the tables. */
function useSummary() {
  const { lang, valueLabel } = useControl();
  return (h: Hit) =>
    Object.entries(h.fields)
      .filter(([, v]) => v !== null && v !== "" && v !== undefined && v !== "•••" && String(v) !== h.title && typeof v !== "object")
      .slice(0, 5)
      .map(([k, v]) => {
        const lab = h.labels?.[k];
        if (lab) return lang === "ar" ? lab[1] : lab[0];
        switch (h.types?.[k]) {
          case "date":
            return fmtDate(v);
          case "datetime":
            return fmtDateTime(v);
          case "money":
            return fmtMoney(v);
          case "int":
          case "number":
            return fmtNumber(v);
          case "percent":
            return fmtPct(v);
          case "country":
            return fmtCountry(v);
          case "bool":
            return v ? (lang === "ar" ? "نعم" : "Yes") : lang === "ar" ? "لا" : "No";
          case "status":
            return valueLabel(String(v)) ?? String(v).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
          default:
            return String(v).slice(0, 40);
        }
      })
      .join(" · ");
}

/** M02-S1: one box reaches any record — filtered by the staff member's permissions (P-05). */
export default function SearchPage() {
  const [sp] = useSearchParams();
  const q = (sp.get("q") ?? "").trim();
  const { L, pick } = useControl();
  const summary = useSummary();
  const res = useQuery({
    queryKey: ["control", "search", q],
    queryFn: () => capi<SearchRes>(`/search/?q=${encodeURIComponent(q)}`),
    enabled: q.length >= 2,
  });
  const d = res.data;
  const count = (d?.exact.length ?? 0) + (d?.results.reduce((a, r) => a + r.total, 0) ?? 0);
  return (
    <div>
      <PageHeader
        code="M02-S1"
        title={L("Unified search", "البحث الموحّد")}
        intro={L(
          "Search by person, company or property name, email, transaction or certificate number, payment reference, contract or wallet address. Results only include what your role may see.",
          "ابحث باسم شخص أو شركة أو عقار، أو بالبريد، أو رقم معاملة أو شهادة، أو مرجع دفع، أو عنوان عقد أو محفظة. النتائج تشمل فقط ما تسمح به صلاحيتك.",
        )}
      />
      {q.length < 2 ? (
        <Empty>
          <Search className="mx-auto mb-2 h-6 w-6 text-slate-300" />
          {L("Type at least two characters in the search box above.", "اكتب حرفين على الأقل في مربع البحث بالأعلى.")}
        </Empty>
      ) : res.isLoading ? (
        <Loading />
      ) : res.error ? (
        <ErrorBox error={res.error} />
      ) : d && count === 0 ? (
        <Empty>{L(`Nothing found for “${q}”.`, `لا توجد نتائج لـ «${q}».`)}</Empty>
      ) : d ? (
        <div className="space-y-5">
          {d.exact.length > 0 && (
            <section className="rounded-2xl border-2 border-[#c9a227]/50 bg-gradient-to-br from-[#fffaf0] to-white p-4">
              <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#7a5c00]">
                <Sparkles className="h-4 w-4" />
                {L("Exact reference match", "تطابق تام للمرجع")}
              </h2>
              <div className="grid gap-2 md:grid-cols-2">
                {d.exact.map((h) => (
                  <Link key={h.dataset + h.id} to={recordPath(h.entity, h.id)} className="rounded-xl border border-[#c9a227]/30 bg-white p-3 hover:shadow-md">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-sm font-semibold text-[#0b1f3a]">{h.ref ?? h.title}</span>
                      <span className="text-[11px] text-slate-400">{h.dataset_name}</span>
                    </div>
                    <div className="mt-1 truncate text-xs text-slate-500">{summary(h)}</div>
                  </Link>
                ))}
              </div>
            </section>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            {d.results.map((r) => (
              <section key={r.dataset} className="rounded-2xl border border-slate-200 bg-white shadow-sm">
                <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
                  <h3 className="text-sm font-semibold text-slate-800">
                    {pick(r)} <span className="ms-1 font-mono text-[10px] text-slate-400">{r.module}</span>
                  </h3>
                  <Link to={dataPath(r.dataset, { q }, pick(r))} className="inline-flex items-center gap-1 text-xs text-[#1d4f91] hover:underline">
                    {L(`All ${fmtNumber(r.total)}`, `الكل (${fmtNumber(r.total)})`)} <ArrowUpRight className="h-3 w-3" />
                  </Link>
                </div>
                <ul className="divide-y divide-slate-50">
                  {r.hits.map((h) => (
                    <li key={h.id}>
                      <Link to={recordPath(h.entity, h.id)} className="block px-4 py-2.5 hover:bg-[#fbf7ea]">
                        <div className="text-sm font-medium text-slate-800">{h.title}</div>
                        <div className="truncate text-xs text-slate-500">{summary(h)}</div>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}
