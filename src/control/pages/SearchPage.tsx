import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Loader2, Search, Sparkles, X } from "lucide-react";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { bi, dataPath, recordPath } from "../drill";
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

// Columns that carry who or what a record is about, best first (never a coded status such as the payment gateway).
const NAME_KEYS = ["name", "company", "title", "subject", "holder", "investor", "payer", "party", "requester", "buyer", "property"];

/** What a hit is called: its reference (a chip) and its name — a person, a company, a property — when it has one. */
function head(h: Hit): { ref?: string; name: string } {
  const refKey = Object.keys(h.fields).find((k) => h.types?.[k] === "ref" && h.fields[k]);
  const ref = h.ref ?? (refKey ? String(h.fields[refKey]) : undefined);
  const nameKey = NAME_KEYS.find((k) => typeof h.fields[k] === "string" && h.fields[k] && h.fields[k] !== "•••" && h.types?.[k] !== "status");
  const name = nameKey ? String(h.fields[nameKey]) : h.title;
  return name === ref ? { name } : { ref, name };
}

/** The first few fields of a hit, each shown the way its column is shown in the tables. */
function useSummary() {
  const { lang, valueLabel } = useControl();
  return (h: Hit) => {
    const { ref, name } = head(h);
    return Object.entries(h.fields)
      .filter(([, v]) => v !== null && v !== "" && v !== undefined && v !== "•••" && String(v) !== name && String(v) !== ref && typeof v !== "object")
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
  };
}

const ENK = ["Name", "Email", "Purchase no.", "Certificate no.", "Payment reference", "Contract address", "Wallet address"];
const ARK = ["الاسم", "البريد", "رقم الشراء", "رقم الشهادة", "مرجع الدفع", "عنوان العقد", "عنوان المحفظة"];

/** M02-S1: one box reaches any record — filtered by the staff member's permissions (P-05). */
export default function SearchPage() {
  const [sp, setSp] = useSearchParams();
  const q = (sp.get("q") ?? "").trim();
  const { L, pick, lang } = useControl();
  const [text, setText] = useState(q);
  const box = useRef<HTMLInputElement>(null);
  // The box and the address stay in step: typing searches (after a short pause); opening a link with ?q= fills the box.
  useEffect(() => setText(q), [q]);
  useEffect(() => {
    const v = text.trim();
    if (v === q) return;
    const id = window.setTimeout(() => setSp(v ? { q: v } : {}, { replace: true }), 350);
    return () => window.clearTimeout(id);
  }, [text]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => box.current?.focus(), []);
  const KINDS = (lang === "ar" ? ARK : ENK);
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
      <div className="cc-hero cc-rise relative mb-6 overflow-hidden rounded-[26px] p-5 sm:p-7">
        <div aria-hidden className="cc-grid-texture pointer-events-none absolute inset-0" />
        <label className="relative flex items-center gap-3 rounded-2xl bg-white px-4 py-3.5 shadow-lg ring-1 ring-black/5 focus-within:ring-2 focus-within:ring-cc-green-500">
          {res.isFetching ? <Loader2 className="h-5 w-5 shrink-0 animate-spin text-cc-green-600" /> : <Search className="h-5 w-5 shrink-0 text-cc-green-600" />}
          <input
            ref={box}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && setSp(text.trim() ? { q: text.trim() } : {}, { replace: true })}
            placeholder={L("Name, email, reference, certificate, contract or wallet…", "اسم، بريد، مرجع، شهادة، عقد أو محفظة…")}
            aria-label={L("Search", "بحث")}
            className="min-w-0 flex-1 bg-transparent text-base text-cc-ink-950 outline-none placeholder:text-cc-mist-400"
          />
          {text && (
            <button type="button" onClick={() => setText("")} aria-label={L("Clear", "مسح")} className="rounded-lg p-1 text-cc-mist-400 hover:bg-cc-mist-100 hover:text-cc-ink-900">
              <X className="h-4 w-4" />
            </button>
          )}
        </label>
        <div className="relative mt-4 flex flex-wrap items-center gap-2 text-xs text-white/70">
          <span>{L("Searches across", "يبحث في")}</span>
          {KINDS.map((k) => (
            <span key={k} className="rounded-full bg-white/10 px-2.5 py-1 text-white/85 ring-1 ring-white/15">
              {k}
            </span>
          ))}
        </div>
      </div>
      {q.length < 2 ? (
        <Empty>
          <Search className="mx-auto mb-2 h-6 w-6 text-cc-mist-300" />
          {L("Type at least two characters to search.", "اكتب حرفين على الأقل للبحث.")}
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
            <section className="rounded-3xl border border-cc-green-500/40 bg-gradient-to-br from-cc-green-50 to-white p-4 shadow-sm">
              <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-cc-green-700">
                <Sparkles className="h-4 w-4" />
                {/^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$/i.test(q.trim())
                  ? L("The record with this ID", "السجل صاحب هذا المعرّف")
                  : d.exact.some((h) => (h.ref ?? "").toUpperCase() === q.toUpperCase())
                  ? L("Exact reference match", "تطابق تام للمرجع")
                  : L("Records whose reference starts with this", "سجلات يبدأ مرجعها بهذا")}
              </h2>
              <div className="grid gap-2 md:grid-cols-2">
                {d.exact.map((h) => (
                  <Link key={h.dataset + h.id} to={recordPath(h.entity, h.id)} className="rounded-2xl border border-cc-green-500/25 bg-white p-3 transition hover:-translate-y-0.5 hover:shadow-md">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-sm font-semibold text-cc-ink-900">{h.ref ?? h.title}</span>
                      <span className="shrink-0 text-[11px] text-cc-mist-400">{h.dataset_name}</span>
                    </div>
                    {head(h).ref && head(h).name !== h.title && <div className="mt-0.5 truncate text-sm text-cc-ink-800">{head(h).name}</div>}
                    <div className="mt-1 truncate text-xs text-cc-mist-500">{summary(h)}</div>
                  </Link>
                ))}
              </div>
            </section>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            {d.results.map((r) => (
              <section key={r.dataset} className="cc-card">
                <div className="flex items-center justify-between border-b border-cc-mist-100 px-4 py-2.5">
                  <h3 className="text-sm font-semibold text-cc-ink-900">
                    {pick(r)} <span className="ms-1 font-mono text-[10px] text-cc-mist-400">{r.module}</span>
                  </h3>
                  <Link to={dataPath(r.dataset, { q }, bi(r))} className="inline-flex items-center gap-1 text-xs text-cc-green-700 hover:underline">
                    {L(`All ${fmtNumber(r.total)}`, `الكل (${fmtNumber(r.total)})`)} <ArrowUpRight className="h-3 w-3" />
                  </Link>
                </div>
                <ul className="divide-y divide-cc-mist-50">
                  {r.hits.map((h) => (
                    <li key={h.id}>
                      <Link to={recordPath(h.entity, h.id)} className="block px-4 py-2.5 hover:bg-cc-green-50">
                        <div className="flex min-w-0 items-center gap-2">
                          <span className="truncate text-sm font-medium text-cc-ink-900">{head(h).name}</span>
                          {head(h).ref && (
                            <span className="shrink-0 rounded-md bg-cc-mist-100 px-1.5 py-0.5 font-mono text-[10.5px] text-cc-mist-600" dir="ltr">
                              {head(h).ref}
                            </span>
                          )}
                        </div>
                        <div className="truncate text-xs text-cc-mist-500">{summary(h)}</div>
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
