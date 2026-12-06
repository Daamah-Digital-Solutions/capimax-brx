import { Link } from "react-router-dom";
import { ChevronRight, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { useControl } from "../ControlContext";
import { moduleOf } from "../nav";

export function PageHeader({
  code,
  title,
  intro,
  actions,
  crumbs,
}: {
  code?: string;
  title: string;
  intro?: string;
  actions?: React.ReactNode;
  crumbs?: { label: string; to?: string }[];
}) {
  const { me, pick } = useControl();
  const mod = code ? moduleOf(code) : undefined;
  const modName = mod ? me?.modules.find((m) => m.code === mod.code) : undefined;
  return (
    <div className="mb-5">
      <div className="mb-1.5 flex flex-wrap items-center gap-1 text-[11px] text-slate-500">
        <Link to="/control" className="hover:text-slate-800">Control Center</Link>
        {modName && (
          <>
            <ChevronRight className="h-3 w-3 rtl:rotate-180" />
            <span>
              {modName.code} · {pick(modName)}
            </span>
          </>
        )}
        {crumbs?.map((c, i) => (
          <span key={i} className="inline-flex items-center gap-1">
            <ChevronRight className="h-3 w-3 rtl:rotate-180" />
            {c.to ? (
              <Link to={c.to} className="hover:text-slate-800">
                {c.label}
              </Link>
            ) : (
              c.label
            )}
          </span>
        ))}
      </div>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight text-[#0b1f3a]">
            {title}
            {code && <span className="rounded-md bg-[#0b1f3a]/5 px-1.5 py-0.5 font-mono text-[11px] font-medium text-slate-500">{code}</span>}
          </h1>
          {intro && <p className="mt-1 max-w-3xl text-sm text-slate-500">{intro}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function Card({ title, actions, children, className, bodyClass }: { title?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={cn("rounded-2xl border border-slate-200 bg-white shadow-sm", className)}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={cn("p-4", bodyClass)}>{children}</div>
    </section>
  );
}

export function Loading({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-400">
      <Loader2 className="h-5 w-5 animate-spin text-[#c9a227]" />
      {label}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  const msg = error && typeof error === "object" && "message" in error ? String((error as Error).message) : String(error);
  return <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">{msg}</div>;
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="rounded-xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-400">{children}</div>;
}

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-slate-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-slate-400">{hint}</span>}
    </label>
  );
}
