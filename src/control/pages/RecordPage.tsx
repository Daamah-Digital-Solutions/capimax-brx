import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowDownRight, FileDown } from "lucide-react";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { EMPTY_REFINE, ReportRefine, refineBody, type Refine } from "../components/ReportRefine";
import { useLibrary } from "./reportParts";
import { recordPath } from "../drill";
import { moduleOf } from "../nav";
import { fmtNumber } from "../format";
import { CellValue } from "../components/Cell";
import { DataTable } from "../components/DataTable";
import { Btn, ErrorBox, Loading, PageHeader, SectionTitle, Tabs } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import { DocumentActions, ExceptionActions, TicketActions } from "../components/RowActions";
import { PropertyLinksPanel } from "../components/PropertyLinks";
import { useStartJob } from "../useJob";
import type { ColumnMeta, Drill, Period, QueryParams, Row } from "../types";
import { registerRecord } from "../registers/records";

interface ProfileField {
  key: string;
  en: string;
  ar: string;
  type: string;
  value: unknown;
  masked: boolean;
  category: string;
  choices: Record<string, [string, string]>;
  link: { entity: string; id: string } | null;
  currency?: string | null;
  drill?: Drill | null;
  description_en: string;
  description_ar: string;
}

interface Profile {
  entity: string;
  dataset: string;
  dataset_en: string;
  dataset_ar: string;
  module: string;
  id: string;
  ref: string;
  title: string;
  fields: ProfileField[];
  source: { entity: string; id: string; ref?: string; dataset?: string } | null;
  resolved_from: { entity: string; id: string; ref?: string } | null;
  chain?: number | null;   // M11-C2: the record's own network, for its explorer links
  sections: { key: string; dataset: string; en: string; ar: string; module: string; pin: Record<string, unknown>; total: number; totals: Record<string, unknown> }[];
}

// Statements downloadable from a profile (M02-D, M04-D, M05-D, M06-D, M08-D).
const STATEMENTS: Record<string, { code: string; en: string; ar: string }> = {
  investor: { code: "R-07", en: "Investor statement", ar: "كشف المستثمر" },
  property: { code: "R-12", en: "Buyers & holders statement", ar: "كشف المشترين والحائزين" },
  lp: { code: "R-25", en: "Provider account statement", ar: "كشف حساب المزود" },
  broker: { code: "R-39", en: "Broker statement", ar: "كشف الوسيط" },
  developer: { code: "R-51", en: "Sales & settlements statement", ar: "كشف المبيعات والتسويات" },
  owner: { code: "R-52", en: "Sales & settlements statement", ar: "كشف المبيعات والتسويات" },
  wallet: { code: "R-54", en: "Wallet statement", ar: "كشف حساب المحفظة" },
};

const CATEGORY: Record<string, [string, string]> = {
  general: ["Record", "السجل"],
  personal: ["Personal data", "البيانات الشخصية"],
  numbers: ["Figures", "الأرقام"],
  bank: ["Bank data", "البيانات البنكية"],
  id_documents: ["Documents", "المستندات"],
};

/** A record page: the four registers' records have their own pages, every other entity its profile. */
export default function RecordPage() {
  const { entity = "", id = "" } = useParams();
  const reg = registerRecord(entity, id);
  return reg ?? <ProfileRecord key={`${entity}:${id}`} />;
}

function ProfileRecord() {
  const { entity = "", id = "" } = useParams();
  const { L, pick } = useControl();
  const q = useQuery({
    queryKey: ["control", "profile", entity, id],
    queryFn: () => capi<Profile>(`/profile/${encodeURIComponent(entity)}/${encodeURIComponent(id)}/`),
  });
  const [tab, setTab] = useState<string>("");
  const [stmtOpen, setStmtOpen] = useState(false);

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const p = q.data!;
  const sections = p.sections.filter((s) => s.total > 0).concat(p.sections.filter((s) => s.total === 0));
  const current = sections.find((s) => s.key === tab) ?? sections[0];
  // The record's own status first — a payment's purpose or gateway is also a coded column, but not its status.
  const status =
    ["status", "account_status", "state", "stage", "review"].map((k) => p.fields.find((f) => f.key === k && f.value)).find(Boolean) ??
    p.fields.find((f) => f.type === "status" && f.value);
  // A party's verification sits beside its status in the header (Sumsub for investors, business checks for companies).
  const verification = p.fields.find((f) => (f.key === "kyc" || f.key === "kyb") && f.value && f !== status);
  const stmt = STATEMENTS[p.entity];
  const groups = Object.entries(
    p.fields.reduce<Record<string, ProfileField[]>>((acc, f) => {
      const g = CATEGORY[f.category] ? f.category : "general";
      (acc[g] ||= []).push(f);
      return acc;
    }, {}),
  );

  const Icon = moduleOf(p.module)?.icon;
  const linked = sections.filter((s) => s.total > 0);
  const openSection = (key: string) => {
    setTab(key);
    requestAnimationFrame(() => document.getElementById("cc-linked")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  };

  return (
    <div className="space-y-6">
      <PageHeader code={p.module} title="" crumbs={[{ label: L(p.dataset_en, p.dataset_ar), to: `/control/data/${p.dataset}` }, { label: p.ref }]} bare />

      {/* identity band */}
      <section className="cc-hero cc-rise relative -mt-4 overflow-hidden rounded-[26px] p-6 md:p-7">
        <div className="cc-grid-texture pointer-events-none absolute inset-0" />
        <div className="relative flex flex-wrap items-start justify-between gap-5">
          <div className="flex min-w-0 items-start gap-4">
            <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-white/10 text-cc-green-300 ring-1 ring-white/15">
              {Icon ? <Icon className="h-6 w-6" /> : null}
            </span>
            <div className="min-w-0">
              <div className="text-[12px] font-semibold uppercase tracking-[0.16em] text-cc-green-300 rtl:tracking-normal">{L(p.dataset_en, p.dataset_ar)}</div>
              <h1 className="mt-1 break-words text-[28px] font-extrabold leading-tight tracking-tight text-white">{p.title}</h1>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {p.ref && p.ref !== p.title && (
                  <span className="rounded-lg bg-white/10 px-2 py-1 font-mono text-[12px] font-semibold text-white/85 ring-1 ring-white/10" dir="ltr">
                    {p.ref}
                  </span>
                )}
                {status && <CellValue col={asCol(status)} value={status.value} />}
                {verification && (
                  <span className="inline-flex items-center gap-1.5 text-[12px] text-white/60">
                    {L(verification.en, verification.ar)}
                    <CellValue col={asCol(verification)} value={verification.value} />
                  </span>
                )}
                {p.resolved_from && (
                  <span className="rounded-lg bg-white/5 px-2 py-1 text-[12px] text-white/60">
                    {L("Opened from", "فُتح من")} <span className="font-mono text-white/80" dir="ltr">{p.resolved_from.ref ?? p.resolved_from.id}</span>
                  </span>
                )}
                {p.source && (
                  <span className="rounded-lg bg-white/5 px-2 py-1 text-[12px] text-white/60">
                    {L("Created by", "أنشأه")}{" "}
                    <Link className="font-mono text-cc-green-300 underline-offset-2 hover:underline" dir="ltr" to={recordPath(p.source.entity, p.source.id)}>
                      {p.source.ref ?? p.source.id}
                    </Link>
                  </span>
                )}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {stmt && (
              <Btn variant="accent" onClick={() => setStmtOpen(true)}>
                <FileDown className="h-4 w-4" />
                {L(stmt.en, stmt.ar)}
              </Btn>
            )}
            {p.entity === "document" && <DocumentActions hero row={{ _id: p.id, archive: p.fields.find((f) => f.key === "archive")?.value } as Row} />}
            {p.entity === "exception" && <ExceptionActions hero row={{ _id: p.id, ref: p.ref, status: status?.value } as Row} refresh={() => q.refetch()} />}
            {p.entity === "ticket" && (
              <TicketActions
                hero
                row={{ _id: p.id, ref: p.ref, status: status?.value, ...Object.fromEntries(p.fields.filter((f) => ["reference", "subject", "assignee", "linked"].includes(f.key)).map((f) => [f.key, f.value])) } as Row}
                refresh={() => q.refetch()}
              />
            )}
          </div>
        </div>

        {/* linked records at a glance */}
        {linked.length > 0 && (
          <div className="relative mt-6 grid grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))] gap-2.5">
            {linked.map((s) => (
              <button
                key={s.key}
                onClick={() => openSection(s.key)}
                className="group rounded-2xl bg-white/[0.06] p-3.5 text-start ring-1 ring-white/10 transition hover:bg-white/[0.11] hover:ring-cc-green-400/40"
              >
                <div className="cc-num text-[22px] font-extrabold leading-none text-white">{fmtNumber(s.total)}</div>
                <div className="mt-1.5 flex items-center justify-between gap-2 text-[12px] font-medium text-white/60 group-hover:text-white/85">
                  <span className="truncate" title={pick(s)}>{pick(s)}</span>
                  <ArrowDownRight className="h-3.5 w-3.5 shrink-0 text-cc-green-300 opacity-0 transition group-hover:opacity-100 rtl:-scale-x-100" />
                </div>
              </button>
            ))}
          </div>
        )}
      </section>

      <div className="grid gap-4 xl:grid-cols-3">
        {groups.map(([g, fields]) => {
          const wide = g === "general" && fields.length > 8;
          return (
          <section key={g} className={cn("cc-card cc-rise p-5", wide && "xl:col-span-2")}>
            <h2 className="mb-4 flex items-center gap-2 text-[12px] font-bold uppercase tracking-[0.12em] text-cc-mist-500 rtl:tracking-normal">
              <span className="h-1.5 w-1.5 rounded-full bg-cc-green-500" />
              {L(CATEGORY[g][0], CATEGORY[g][1])}
            </h2>
            <dl className={cn("grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2", wide ? "2xl:grid-cols-3" : "xl:grid-cols-1")}>
              {fields.map((f) => (
                <div key={f.key} className="min-w-0 border-b border-cc-mist-100 pb-3">
                  <dt className="mb-1 text-[11.5px] font-medium text-cc-mist-500" title={pick({ en: f.description_en, ar: f.description_ar }) || undefined}>
                    {pick(f)}
                  </dt>
                  <dd className="break-words text-[14px] font-semibold text-cc-ink-900 [overflow-wrap:anywhere]">
                    <CellValue col={asCol(f)} value={f.value}
                      row={f.link || f.currency || f.drill || p.chain != null ? ({ _id: p.id, _chain: p.chain, _links: f.link ? { [f.key]: f.link } : {},
                                                     _ccy: f.currency ? { [f.key]: f.currency } : undefined,
                                                     _drills: f.drill ? { [f.key]: f.drill } : undefined } as Row) : undefined} />
                  </dd>
                </div>
              ))}
            </dl>
          </section>
          );
        })}
      </div>

      {p.entity === "property" && <PropertyLinksPanel slug={p.id} />}

      {sections.length > 0 && (
        <div id="cc-linked" className="scroll-mt-24">
          <SectionTitle hint={L("Everything linked to this record — open any row for its own profile.", "كل ما يرتبط بهذا السجل — افتح أي صف لرؤية ملفه.")}>
            {L("Linked records", "السجلات المرتبطة")}
          </SectionTitle>
          <Tabs value={current?.key ?? ""} onChange={setTab} items={sections.map((s) => ({ key: s.key, label: pick(s), count: s.total, muted: !s.total }))} />
          {current && (
            <DataTable
              key={`${p.id}:${current.key}`}
              dataset={current.dataset}
              locked={{ pin: current.pin, include_test: true } as QueryParams}
              title={pick(current)}
              compact
              rowActions={current.dataset === "documents" ? (r) => <DocumentActions row={r} /> : current.dataset === "exceptions" ? (r, refresh) => <ExceptionActions row={r} refresh={refresh} /> : current.dataset === "tickets" ? (r, refresh) => <TicketActions row={r} refresh={refresh} /> : undefined}
            />
          )}
        </div>
      )}

      {stmt && stmtOpen && <StatementDialog code={stmt.code} title={L(stmt.en, stmt.ar)} subjectId={p.id} onClose={() => setStmtOpen(false)} />}
    </div>
  );
}

function asCol(f: ProfileField): ColumnMeta {
  return {
    key: f.key,
    en: f.en,
    ar: f.ar,
    type: f.type,
    sortable: false,
    default: true,
    agg: null,
    link: null,
    masked: f.masked,
    category: f.category,
    choices: f.choices,
    groupable: false,
    description_en: f.description_en,
    description_ar: f.description_ar,
  };
}

export function StatementDialog({ code, title, subjectId, onClose }: { code: string; title: string; subjectId: string; onClose: () => void }) {
  const { L } = useControl();
  const startJob = useStartJob();
  const [preset, setPreset] = useState<Preset>("all");
  const [period, setPeriod] = useState<Period>(presetPeriod("all"));
  const [format, setFormat] = useState("pdf");
  const [refine, setRefine] = useState<Refine>(EMPTY_REFINE);
  const report = useLibrary().data?.reports.find((r) => r.code === code);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-2xl rounded-3xl border-cc-mist-200 p-7">
        <DialogHeader>
          <DialogTitle className="text-[18px] font-extrabold text-cc-ink-900">{title}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <PeriodPicker preset={preset} period={period} onChange={(a, b) => { setPreset(a); setPeriod(b); }} />
          {report && <ReportRefine report={report} value={refine} onChange={setRefine} className="rounded-2xl bg-cc-mist-50 p-3" />}
          <div className="grid grid-cols-3 gap-2.5">
            {["pdf", "xlsx", "csv"].map((f) => (
              <button key={f} onClick={() => setFormat(f)} className={cn("rounded-2xl border px-4 py-3 text-[13px] font-semibold uppercase transition", format === f ? "border-cc-green-500 bg-cc-green-50 text-cc-ink-900 ring-2 ring-cc-green-500/20" : "border-cc-mist-200 text-cc-mist-600 hover:border-cc-green-300")}>
                {f === "xlsx" ? "Excel" : f}
              </button>
            ))}
          </div>
        </div>
        <DialogFooter className="gap-2 sm:gap-2">
          <Btn variant="ghost" onClick={onClose}>{L("Cancel", "إلغاء")}</Btn>
          <Btn
            variant="primary"
            onClick={async () => {
              const j = await startJob(`/reports/${code}/export/`, { format, period, subject_id: subjectId, ...refineBody(refine) });
              if (j) onClose();
            }}
          >
            {L("Prepare statement", "تجهيز الكشف")}
          </Btn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
