import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { FileDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import { recordPath } from "../drill";
import { fmtNumber } from "../format";
import { CellValue } from "../components/Cell";
import { DataTable } from "../components/DataTable";
import { ErrorBox, Loading, PageHeader } from "../components/Page";
import { PeriodPicker, presetPeriod, type Preset } from "../components/PeriodPicker";
import { DocumentActions, ExceptionActions } from "../components/RowActions";
import { PropertyLinksPanel } from "../components/PropertyLinks";
import { useStartJob } from "../useJob";
import type { ColumnMeta, Period, QueryParams, Row } from "../types";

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
  sections: { key: string; dataset: string; en: string; ar: string; module: string; pin: Record<string, unknown>; total: number; totals: Record<string, unknown> }[];
}

// Statements downloadable from a profile (M02-D, M04-D, M06-D, M08-D).
const STATEMENTS: Record<string, { code: string; en: string; ar: string }> = {
  investor: { code: "R-07", en: "Investor statement", ar: "كشف المستثمر" },
  property: { code: "R-12", en: "Buyers & holders statement", ar: "كشف المشترين والحاملين" },
  lp: { code: "R-25", en: "Provider account statement", ar: "كشف حساب المزود" },
  broker: { code: "R-39", en: "Broker statement", ar: "كشف الوسيط" },
};

const CATEGORY: Record<string, [string, string]> = {
  general: ["Record", "السجل"],
  personal: ["Personal data", "البيانات الشخصية"],
  numbers: ["Figures", "الأرقام"],
  bank: ["Bank data", "البيانات البنكية"],
  id_documents: ["Documents", "المستندات"],
};

export default function RecordPage() {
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
  const status = p.fields.find((f) => f.type === "status" && f.value);
  const stmt = STATEMENTS[p.entity];
  const groups = Object.entries(
    p.fields.reduce<Record<string, ProfileField[]>>((acc, f) => {
      const g = CATEGORY[f.category] ? f.category : "general";
      (acc[g] ||= []).push(f);
      return acc;
    }, {}),
  );

  return (
    <div>
      <PageHeader
        code={p.module}
        title={p.title}
        crumbs={[{ label: L(p.dataset_en, p.dataset_ar), to: `/control/data/${p.dataset}` }, { label: p.ref }]}
        actions={
          <>
            {status && <CellValue col={asCol(status)} value={status.value} />}
            {stmt && (
              <Button size="sm" className="gap-1.5 bg-[#0f2744] hover:bg-[#163a63]" onClick={() => setStmtOpen(true)}>
                <FileDown className="h-4 w-4" />
                {L(stmt.en, stmt.ar)}
              </Button>
            )}
          </>
        }
      />
      {p.resolved_from && (
        <div className="mb-4 rounded-xl border border-sky-200 bg-sky-50 px-4 py-2 text-xs text-sky-800">
          {L("Opened from", "فُتح من")} <span className="font-mono">{p.resolved_from.ref ?? p.resolved_from.id}</span>
        </div>
      )}
      {p.source && (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-800">
          {L("Created by", "أنشأه")}{" "}
          <Link className="font-mono underline" to={recordPath(p.source.entity, p.source.id)}>
            {p.source.ref ?? p.source.id}
          </Link>
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        {groups.map(([g, fields]) => (
          <section key={g} className={cn("rounded-2xl border border-slate-200 bg-white p-4 shadow-sm", g === "general" && fields.length > 8 && "xl:col-span-2")}>
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-400">{L(CATEGORY[g][0], CATEGORY[g][1])}</h2>
            <dl className="grid grid-cols-1 gap-x-6 gap-y-2.5 sm:grid-cols-2">
              {fields.map((f) => (
                <div key={f.key} className="min-w-0">
                  <dt className="text-[11px] text-slate-400" title={pick({ en: f.description_en, ar: f.description_ar }) || undefined}>
                    {pick(f)}
                  </dt>
                  <dd className="break-words text-sm text-slate-800 [overflow-wrap:anywhere]">
                    <CellValue col={asCol(f)} value={f.value} row={f.link ? ({ _id: p.id, _links: { [f.key]: f.link } } as Row) : undefined} />
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>

      {p.entity === "property" && <PropertyLinksPanel slug={p.id} />}
      {p.entity === "document" && (
        <div className="mt-4 flex justify-end">
          <DocumentActions row={{ _id: p.id, archive: p.fields.find((f) => f.key === "archive")?.value } as Row} />
        </div>
      )}
      {p.entity === "exception" && (
        <div className="mt-4 flex justify-end">
          <ExceptionActions row={{ _id: p.id, ref: p.ref, status: status?.value } as Row} refresh={() => q.refetch()} />
        </div>
      )}

      {sections.length > 0 && (
        <div className="mt-6">
          <div className="mb-3 flex flex-wrap gap-1 rounded-xl border border-slate-200 bg-white p-1">
            {sections.map((s) => (
              <button
                key={s.key}
                onClick={() => setTab(s.key)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition",
                  s.key === current?.key ? "bg-[#0f2744] font-medium text-white shadow-sm" : s.total ? "text-slate-700 hover:bg-slate-50" : "text-slate-300 hover:bg-slate-50",
                )}
              >
                {pick(s)}
                <span className={cn("rounded-full px-1.5 text-[10px] tabular-nums", s.key === current?.key ? "bg-white/20" : "bg-slate-100 text-slate-500")}>{fmtNumber(s.total)}</span>
              </button>
            ))}
          </div>
          {current && (
            <>
              <DataTable
                key={`${p.id}:${current.key}`}
                dataset={current.dataset}
                locked={{ pin: current.pin, include_test: true } as QueryParams}
                title={pick(current)}
                compact
                rowActions={current.dataset === "documents" ? (r) => <DocumentActions row={r} /> : current.dataset === "exceptions" ? (r, refresh) => <ExceptionActions row={r} refresh={refresh} /> : undefined}
              />
            </>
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
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          <PeriodPicker preset={preset} period={period} onChange={(a, b) => { setPreset(a); setPeriod(b); }} />
          <div className="flex gap-2">
            {["pdf", "xlsx", "csv"].map((f) => (
              <button key={f} onClick={() => setFormat(f)} className={cn("rounded-lg border px-4 py-2 text-sm uppercase", format === f ? "border-[#c9a227] bg-[#fdf8e6] font-semibold" : "border-slate-200")}>
                {f === "xlsx" ? "Excel" : f}
              </button>
            ))}
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{L("Cancel", "إلغاء")}</Button>
          <Button
            className="bg-[#0f2744] hover:bg-[#163a63]"
            onClick={async () => {
              const j = await startJob(`/reports/${code}/export/`, { format, period, subject_id: subjectId });
              if (j) onClose();
            }}
          >
            {L("Prepare statement", "تجهيز الكشف")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
