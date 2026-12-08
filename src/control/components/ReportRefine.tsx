import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Building2, Check, Globe2, Layers, Loader2, MapPin, Search, UserRound, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { fmtCountry } from "../format";

/** A picked record: its id for the API, its label for the screen. */
export interface Picked {
  id: string;
  label: string;
}

export type ScopeKey = "property" | "country" | "party" | "residence";

/** What a library report can be narrowed by (E1, M02-D) — the backend checks every key again. */
export interface Refine {
  property: Picked | null;
  country: string;
  party: Picked | null;
  residence: string;
  /** Section numbers to include; empty = every section. */
  only: number[];
  /** Per-section filters, keyed by the section's number in the report. */
  sectionFilters: Record<string, Record<string, unknown>>;
}

export const EMPTY_REFINE: Refine = { property: null, country: "", party: null, residence: "", only: [], sectionFilters: {} };

export interface RefinableReport {
  subject: string | null;
  sections: { dataset: string; en: string; ar: string; scope?: Partial<Record<ScopeKey, boolean>>; filters?: string[] }[];
}

/** The request fields for a refine state — nothing for what is not set. */
export function refineBody(r: Refine) {
  const scope: Record<string, string> = {};
  if (r.property) scope.property = r.property.id;
  if (r.country) scope.country = r.country;
  if (r.party) scope.party = r.party.id;
  if (r.residence) scope.residence = r.residence;
  const out: Record<string, unknown> = {};
  if (Object.keys(scope).length) out.scope = scope;
  if (Object.keys(r.sectionFilters).length) out.section_filters = r.sectionFilters;
  if (r.only.length) out.only = r.only;
  return out;
}

/** How many refinements are on — the badge on a "Refine" button. */
export function refineCount(r: Refine) {
  return (
    [r.property, r.country, r.party, r.residence].filter(Boolean).length +
    (r.only.length ? 1 : 0) +
    Object.values(r.sectionFilters).reduce((a, f) => a + Object.keys(f).length, 0)
  );
}

/** Which scopes the report's (included) sections can take; a statement is already about one party / property. */
export function scopesFor(report: RefinableReport, only: number[]): Record<ScopeKey, boolean> {
  const inc = (i: number) => !only.length || only.includes(i);
  const any = (k: ScopeKey) => report.sections.some((s, i) => inc(i) && !!s.scope?.[k]);
  return {
    property: any("property") && report.subject !== "property",
    country: any("country") && report.subject !== "property",
    party: any("party") && !report.subject,
    residence: any("residence") && !report.subject,
  };
}

/** The countries actually present in a list (what the platform holds — never a guessed list). */
function useCountries(dataset: string, column: string, enabled: boolean) {
  return useQuery({
    queryKey: ["control", "refine-countries", dataset, column],
    queryFn: () =>
      capi<{ groups: Record<string, unknown>[] }>(`/datasets/${dataset}/group/`, {
        body: { group_by: [column], measures: [{ fn: "count", as: "n" }], include_test: true },
      }),
    enabled,
    staleTime: 10 * 60_000,
    retry: false,
    select: (d) =>
      d.groups
        .map((g) => String(g[column] ?? ""))
        .filter((c) => /^[A-Z]{2}$/i.test(c))
        .sort((a, b) => fmtCountry(a).localeCompare(fmtCountry(b))),
  });
}

function CountrySelect({ value, onChange, options, placeholder, icon: Icon }: { value: string; onChange: (v: string) => void; options: string[]; placeholder: string; icon: typeof Globe2 }) {
  const { L } = useControl();
  return (
    <div className="flex items-center gap-1">
      <Select value={value || "__any"} onValueChange={(v) => onChange(v === "__any" ? "" : v)}>
        <SelectTrigger className={cn("h-9 min-w-[11rem] gap-2 rounded-xl text-[13px]", value ? "border-cc-green-500 bg-cc-green-50 font-semibold text-cc-ink-900" : "border-cc-mist-200 text-cc-mist-500")}>
          <Icon className="h-4 w-4 shrink-0 text-cc-green-600" />
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="__any">{placeholder}</SelectItem>
          {options.map((c) => (
            <SelectItem key={c} value={c}>
              {fmtCountry(c)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {value && <ClearBtn onClick={() => onChange("")} label={L("Clear", "مسح")} />}
    </div>
  );
}

function ClearBtn({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button type="button" onClick={onClick} title={label} aria-label={label} className="rounded-lg p-1.5 text-cc-mist-400 transition hover:bg-cc-mist-100 hover:text-cc-ink-900">
      <X className="h-3.5 w-3.5" />
    </button>
  );
}

/**
 * The "Refine" bar of a library report: which sections to include, and one property, property
 * country, account or residence country for all of them. Only what the report's sections can
 * take is offered; a section that cannot take a chosen scope says so in the result.
 */
export function ReportRefine({ report, value, onChange, className }: { report: RefinableReport; value: Refine; onChange: (r: Refine) => void; className?: string }) {
  const { L, pick } = useControl();
  const sup = scopesFor(report, value.only);
  const propCountries = useCountries("properties", "country", sup.country);
  const residences = useCountries("investors", "residence", sup.residence);
  const many = report.sections.length > 1;
  const set = (p: Partial<Refine>) => onChange({ ...value, ...p });
  const toggle = (i: number) => {
    const cur = value.only.length ? value.only : report.sections.map((_s, k) => k);
    const next = cur.includes(i) ? cur.filter((k) => k !== i) : [...cur, i].sort((a, b) => a - b);
    if (!next.length) return; // at least one section stays
    set({ only: next.length === report.sections.length ? [] : next });
  };
  const showScope = sup.property || (sup.country && (propCountries.data?.length ?? 0) > 0) || sup.party || (sup.residence && (residences.data?.length ?? 0) > 0);
  if (!many && !showScope) return null;
  return (
    <div className={cn("space-y-3", className)}>
      {many && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-cc-mist-600">
            <Layers className="h-4 w-4 text-cc-green-600" />
            {L("Sections", "الأقسام")}
          </span>
          {report.sections.map((s, i) => {
            const on = !value.only.length || value.only.includes(i);
            return (
              <button
                key={i}
                type="button"
                onClick={() => toggle(i)}
                aria-pressed={on}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-[12.5px] font-medium transition",
                  on ? "border-cc-green-500 bg-cc-green-50 text-cc-ink-900" : "border-cc-mist-200 bg-white text-cc-mist-400 line-through decoration-cc-mist-300 hover:border-cc-green-300",
                )}
              >
                <span className={cn("flex h-4 w-4 items-center justify-center rounded-[5px] border", on ? "border-cc-ink-900 bg-cc-ink-900 text-white" : "border-cc-mist-300 bg-white")}>
                  {on && <Check className="h-3 w-3" />}
                </span>
                {pick(s)}
              </button>
            );
          })}
          {value.only.length > 0 && (
            <button type="button" onClick={() => set({ only: [] })} className="text-[12px] font-semibold text-cc-green-700 hover:underline">
              {L("All sections", "كل الأقسام")}
            </button>
          )}
        </div>
      )}
      {showScope && (
        <div className="flex flex-wrap items-center gap-2">
          {sup.property && (
            <SubjectPicker
              subject="property"
              icon={Building2}
              value={value.property}
              onChange={(v) => set({ property: v })}
              placeholder={L("Every property", "كل العقارات")}
              compact
            />
          )}
          {sup.country && (propCountries.data?.length ?? 0) > 0 && (
            <CountrySelect value={value.country} onChange={(v) => set({ country: v })} options={propCountries.data ?? []} placeholder={L("Every property country", "كل دول العقارات")} icon={Globe2} />
          )}
          {sup.party && (
            <SubjectPicker subject="investor" icon={UserRound} value={value.party} onChange={(v) => set({ party: v })} placeholder={L("Every investor", "كل المستثمرين")} compact />
          )}
          {sup.residence && (residences.data?.length ?? 0) > 0 && (
            <CountrySelect value={value.residence} onChange={(v) => set({ residence: v })} options={residences.data ?? []} placeholder={L("Every residence country", "كل دول الإقامة")} icon={MapPin} />
          )}
        </div>
      )}
    </div>
  );
}

interface SubjectHit {
  id: string;
  label: string;
  ref: string;
  fields: Record<string, unknown>;
}

/** Pick the investor / property / liquidity provider / broker a statement — or a scope — is about. */
export function SubjectPicker({
  subject,
  value,
  onChange,
  placeholder,
  icon: Icon = Search,
  compact,
}: {
  subject: string;
  value: Picked | null;
  onChange: (v: Picked | null) => void;
  placeholder: string;
  icon?: typeof Search;
  compact?: boolean;
}) {
  const { L } = useControl();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [qLive, setQLive] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQLive(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  const hits = useQuery({
    queryKey: ["control", "report-subjects", subject, qLive],
    queryFn: () => capi<{ total: number; results: SubjectHit[] }>(`/reports/subjects/${subject}/?q=${encodeURIComponent(qLive)}`),
    enabled: open,
    placeholderData: keepPreviousData,
  });
  return (
    <div className="flex items-center gap-1">
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button
            type="button"
            className={cn(
              "inline-flex items-center gap-2 border text-start transition",
              compact ? "h-9 min-w-[11rem] max-w-[18rem] rounded-xl px-3 text-[13px]" : "min-w-[16rem] rounded-xl px-3 py-2 text-sm",
              value ? "border-cc-green-500 bg-cc-green-50 font-semibold text-cc-ink-900" : "border-cc-mist-200 bg-white text-cc-mist-500 hover:border-cc-green-300",
            )}
          >
            <Icon className="h-4 w-4 shrink-0 text-cc-green-600" />
            <span className="truncate">{value ? value.label || value.id : placeholder}</span>
          </button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-[22rem] rounded-2xl border-cc-mist-200 p-2 shadow-xl">
          <Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={L("Name, e-mail or reference…", "الاسم أو البريد أو المرجع…")} className="mb-2" />
          <div className="max-h-72 overflow-y-auto">
            {hits.isLoading && (
              <div className="flex justify-center py-6">
                <Loader2 className="h-4 w-4 animate-spin text-cc-green-500" />
              </div>
            )}
            {hits.data?.results.length === 0 && <div className="py-6 text-center text-xs text-cc-mist-400">{L("Nothing found.", "لا توجد نتائج.")}</div>}
            {hits.data?.results.map((h) => (
              <button
                key={h.id}
                type="button"
                onClick={() => {
                  onChange({ id: h.id, label: h.label });
                  setOpen(false);
                }}
                className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-start text-sm hover:bg-cc-green-50"
              >
                <span className="min-w-0 flex-1 truncate">{h.label}</span>
                {h.ref && (
                  <span className="font-mono text-[11px] text-cc-mist-400" dir="ltr">
                    {h.ref}
                  </span>
                )}
                {value?.id === h.id && <Check className="h-4 w-4 text-cc-green-600" />}
              </button>
            ))}
            {hits.data && hits.data.total > hits.data.results.length && (
              <div className="px-2 pt-1 text-[11px] text-cc-mist-400">
                {L(`${hits.data.total} in total — type to narrow down.`, `${hits.data.total} إجمالاً — اكتب لتضييق البحث.`)}
              </div>
            )}
          </div>
        </PopoverContent>
      </Popover>
      {value && <ClearBtn onClick={() => onChange(null)} label={L("Clear", "مسح")} />}
    </div>
  );
}
