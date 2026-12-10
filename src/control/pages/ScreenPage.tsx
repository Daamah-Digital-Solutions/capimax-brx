import { useState } from "react";
import { Navigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { useControl } from "../ControlContext";
import { decodeParams } from "../drill";
import { DATA_SCREENS, PICKERS, screenByCode } from "../nav";
import { DataTable, useDatasetMeta } from "../components/DataTable";
import { DocumentActions, ExceptionActions, TicketActions } from "../components/RowActions";
import { BtnLink, PageHeader, Tabs } from "../components/Page";

/** A module screen that lists records (one or several tabs). */
export default function ScreenPage() {
  const { code = "" } = useParams();
  const { L, pick } = useControl();
  const cfg = DATA_SCREENS[code];
  const screen = screenByCode(code);
  const [tab, setTab] = useState(cfg?.tabs[0]?.key ?? "");
  if (!cfg || !screen) return <Navigate to="/control" replace />;
  const current = cfg.tabs.find((x) => x.key === tab) ?? cfg.tabs[0];
  return (
    <div>
      <PageHeader
        code={code}
        title={pick(screen)}
        intro={L(cfg.intro_en, cfg.intro_ar)}
        actions={cfg.links?.map((l) => (
          <BtnLink key={l.to} to={l.to} size="sm">
            {L(l.en, l.ar)} <ArrowUpRight className="h-3.5 w-3.5 text-cc-green-600 rtl:-scale-x-100" />
          </BtnLink>
        ))}
      />
      {cfg.tabs.length > 1 && (
        <Tabs
          value={current.key}
          onChange={setTab}
          items={cfg.tabs.map((x) => ({ key: x.key, label: x.en ? L(x.en, x.ar ?? x.en) : <TabName dataset={x.dataset} /> }))}
        />
      )}
      <DataTable
        key={`${code}:${current.key}`}
        dataset={current.dataset}
        initial={current.params}
        title=""
        rowActions={
          current.actions === "documents"
            ? (r, refresh) => <DocumentActions row={r} refresh={refresh} />
            : current.actions === "exceptions"
              ? (r, refresh) => <ExceptionActions row={r} refresh={refresh} />
              : current.actions === "tickets"
                ? (r, refresh) => <TicketActions row={r} refresh={refresh} />
                : undefined
        }
      />
    </div>
  );
}

function TabName({ dataset }: { dataset: string }) {
  const { pick } = useControl();
  const m = useDatasetMeta(dataset);
  return <>{m.data ? pick(m.data) : dataset}</>;
}

/** /control/data/:dataset — the records behind any number (drill-down target, P-01). */
export function DataPage() {
  const { dataset = "" } = useParams();
  const [sp] = useSearchParams();
  const { L, pick, lang } = useControl();
  const meta = useDatasetMeta(dataset);
  const params = decodeParams(sp.get("p"));
  const t = sp.get("t");
  const ta = sp.get("ta");
  const tl = sp.get("tl");
  // the title the link carried, in the language in use; one written in the other language is not shown
  const linked = ta !== null ? (lang === "ar" ? ta || t : t) : !tl || tl === lang ? t : null;
  const title = linked || (meta.data ? pick(meta.data) : "");
  return (
    <div>
      <PageHeader
        code={meta.data?.module}
        title={title}
        intro={meta.data ? pick({ en: meta.data.description_en, ar: meta.data.description_ar }) : undefined}
        crumbs={[{ label: L("Records", "السجلات") }]}
      />
      <DataTable
        key={sp.toString()}
        dataset={dataset}
        initial={params}
        title={meta.data ? pick(meta.data) : ""}
        rowActions={
          dataset === "documents"
            ? (r, refresh) => <DocumentActions row={r} refresh={refresh} />
            : dataset === "exceptions"
              ? (r, refresh) => <ExceptionActions row={r} refresh={refresh} />
              : dataset === "tickets"
                ? (r, refresh) => <TicketActions row={r} refresh={refresh} />
                : undefined
        }
      />
    </div>
  );
}

/** /control/pick/:entity — choose the record whose profile to open. */
export function PickPage() {
  const { entity = "" } = useParams();
  const { L } = useControl();
  const p = PICKERS[entity];
  if (!p) return <Navigate to="/control" replace />;
  return (
    <div>
      <PageHeader
        code={p.module}
        title={L(p.en, p.ar)}
        intro={L("Search and open a record to see its full profile, linked records and documents.", "ابحث وافتح سجلاً لرؤية ملفه الكامل وسجلاته المرتبطة ومستنداته.")}
      />
      <DataTable dataset={p.dataset} title="" />
    </div>
  );
}
