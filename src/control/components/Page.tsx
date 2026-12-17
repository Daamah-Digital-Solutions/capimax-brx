import { forwardRef } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ChevronRight, Inbox } from "lucide-react";
import { cn } from "@/lib/utils";
import { useControl } from "../ControlContext";
import { moduleOf } from "../nav";

export function PageHeader({
  code,
  title,
  intro,
  actions,
  crumbs,
  bare,
}: {
  code?: string;
  title: string;
  /** Breadcrumb only (the page draws its own title band). */
  bare?: boolean;
  intro?: React.ReactNode;
  actions?: React.ReactNode;
  crumbs?: { label: string; to?: string }[];
}) {
  const { me, pick, L } = useControl();
  const mod = code ? moduleOf(code) : undefined;
  const modName = mod ? me?.modules.find((m) => m.code === mod.code) : undefined;
  const Icon = mod?.icon;
  return (
    <div className="cc-rise mb-7">
      <div className="mb-3 flex flex-wrap items-center gap-1.5 text-[12px] font-medium text-cc-mist-500">
        <Link to="/control" className="transition hover:text-cc-ink-900">
          {L("Control Center", "مركز التحكم")}
        </Link>
        {modName && (
          <>
            <ChevronRight className="h-3.5 w-3.5 text-cc-mist-300 rtl:rotate-180" />
            <span className="inline-flex items-center gap-1.5">
              {Icon && <Icon className="h-3.5 w-3.5 text-cc-green-600" />}
              {pick(modName)}
            </span>
          </>
        )}
        {crumbs?.map((c, i) => (
          <span key={i} className="inline-flex items-center gap-1.5">
            <ChevronRight className="h-3.5 w-3.5 text-cc-mist-300 rtl:rotate-180" />
            {c.to ? (
              <Link to={c.to} className="transition hover:text-cc-ink-900">
                {c.label}
              </Link>
            ) : (
              c.label
            )}
          </span>
        ))}
      </div>
      {!bare && <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="flex flex-wrap items-center gap-3 text-[28px] font-extrabold leading-tight tracking-tight text-cc-ink-900">
            {title}
            {code && (
              <span className="rounded-full border border-cc-mist-200 bg-white px-2 py-0.5 text-[10.5px] font-semibold tracking-wide text-cc-mist-500" dir="ltr">
                {code}
              </span>
            )}
          </h1>
          {intro && <p className="mt-2 max-w-3xl text-[14px] leading-relaxed text-cc-mist-500">{intro}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>}
    </div>
  );
}

export function Card({
  title,
  subtitle,
  actions,
  children,
  className,
  bodyClass,
}: {
  title?: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClass?: string;
}) {
  return (
    <section className={cn("cc-card", className)}>
      {(title || actions) && (
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 pb-1 pt-5">
          <div className="min-w-0">
            <h2 className="text-[15px] font-bold text-cc-ink-900">{title}</h2>
            {subtitle && <p className="mt-0.5 text-[12px] text-cc-mist-500">{subtitle}</p>}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={cn("p-5", bodyClass)}>{children}</div>
    </section>
  );
}

/** A section heading between groups of cards. */
export function SectionTitle({ children, hint, actions }: { children: React.ReactNode; hint?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-3 mt-1 flex flex-wrap items-end justify-between gap-2">
      <div>
        <h2 className="text-[13px] font-bold uppercase tracking-[0.12em] text-cc-mist-500 rtl:tracking-normal">{children}</h2>
        {hint && <p className="mt-0.5 text-[12px] text-cc-mist-400">{hint}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Loading({ label }: { label?: string }) {
  return (
    <div className="space-y-4 py-2" aria-busy="true">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="cc-card h-[124px] animate-pulse bg-gradient-to-r from-white via-cc-mist-50 to-white" />
        ))}
      </div>
      <div className="cc-card h-64 animate-pulse bg-gradient-to-r from-white via-cc-mist-50 to-white" />
      {label && <div className="text-center text-sm text-cc-mist-400">{label}</div>}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  const msg = error && typeof error === "object" && "message" in error ? String((error as Error).message) : String(error);
  return (
    <div className="flex items-start gap-3 rounded-2xl border border-cc-red-600/20 bg-cc-red-100/60 p-4 text-sm text-cc-red-600">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <span>{msg}</span>
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-cc-mist-300 bg-white/50 px-6 py-12 text-center text-sm text-cc-mist-500">
      <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-cc-mist-100 text-cc-mist-400">
        <Inbox className="h-5 w-5" />
      </span>
      <div className="max-w-md">{children}</div>
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[12px] font-semibold text-cc-mist-600">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11.5px] text-cc-mist-400">{hint}</span>}
    </label>
  );
}

const BTN = {
  primary: "bg-cc-ink-900 text-white hover:bg-cc-ink-800 shadow-[0_6px_16px_-8px_rgba(10,41,40,0.6)]",
  accent: "bg-cc-green-500 text-cc-ink-900 hover:bg-cc-green-400 shadow-[0_6px_16px_-8px_rgba(47,173,111,0.7)]",
  secondary: "border border-cc-mist-200 bg-white text-cc-ink-900 hover:border-cc-green-300 shadow-[0_1px_2px_rgba(10,41,40,0.04)]",
  ghost: "text-cc-mist-600 hover:bg-white hover:text-cc-ink-900",
  danger: "bg-cc-red-600 text-white hover:brightness-110",
} as const;

/** The Control Center button: `primary` (ink), `accent` (green), `secondary`, `ghost`, `danger`. */
type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof BTN; size?: "sm" | "md" };
export const Btn = forwardRef<HTMLButtonElement, BtnProps>(function Btn({ variant = "secondary", size = "md", className, children, ...rest }, ref) {
  return (
    <button
      ref={ref}
      {...rest}
      className={cn(
        "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl font-semibold transition disabled:pointer-events-none disabled:opacity-50",
        size === "sm" ? "h-8 px-3 text-[12.5px]" : "h-10 px-4 text-[13px]",
        BTN[variant],
        className,
      )}
    >
      {children}
    </button>
  );
});

/** A link styled as a Control Center button. */
export function BtnLink({ to, variant = "secondary", size = "md", className, children }: { to: string; variant?: keyof typeof BTN; size?: "sm" | "md"; className?: string; children: React.ReactNode }) {
  return (
    <Link
      to={to}
      className={cn(
        "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl font-semibold transition",
        size === "sm" ? "h-8 px-3 text-[12.5px]" : "h-10 px-4 text-[13px]",
        BTN[variant],
        className,
      )}
    >
      {children}
    </Link>
  );
}

/** Segmented tabs: one pill bar, the active tab raised in white with a green underline dot. */
export function Tabs<T extends string>({
  items,
  value,
  onChange,
  className,
}: {
  items: { key: T; label: React.ReactNode; count?: number; muted?: boolean }[];
  value: T;
  onChange: (k: T) => void;
  className?: string;
}) {
  return (
    <div role="tablist" className={cn("mb-4 flex max-w-full gap-1 overflow-x-auto rounded-2xl border border-cc-mist-200 bg-cc-mist-100/70 p-1", className)}>
      {items.map((x) => {
        const on = x.key === value;
        return (
          <button
            key={x.key}
            role="tab"
            aria-selected={on}
            onClick={() => onChange(x.key)}
            className={cn(
              "inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-xl px-3.5 py-2 text-[13px] font-semibold transition",
              on
                ? "bg-white text-cc-ink-900 shadow-[0_1px_2px_rgba(10,41,40,0.06),0_4px_12px_-6px_rgba(10,41,40,0.18)]"
                : x.muted
                  ? "text-cc-mist-400 hover:text-cc-mist-600"
                  : "text-cc-mist-600 hover:bg-white/60 hover:text-cc-ink-900",
            )}
          >
            {on && <span className="h-1.5 w-1.5 rounded-full bg-cc-green-500" />}
            {x.label}
            {x.count !== undefined && (
              <span className={cn("cc-num rounded-md px-1.5 py-px text-[10.5px] font-bold", on ? "bg-cc-green-100 text-cc-green-700" : "bg-white/70 text-cc-mist-500")}>
                {x.count.toLocaleString("en-US")}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
