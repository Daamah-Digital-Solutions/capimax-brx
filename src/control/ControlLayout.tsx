import { useEffect, useMemo, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, Download, ExternalLink, Languages, Loader2, LogOut, Menu, Search, ShieldAlert } from "lucide-react";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/lib/utils";
import { capi } from "./api";
import { ControlProvider, useControl } from "./ControlContext";
import { MODULES } from "./nav";
import type { Job } from "./types";

export default function ControlRoot() {
  return (
    <ControlProvider>
      <Gate />
    </ControlProvider>
  );
}

function Gate() {
  const { user, loading } = useAuth();
  const { me, meLoading, meError, L } = useControl();
  const loc = useLocation();
  if (loading || (user && meLoading)) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#0b1f3a]">
        <Loader2 className="h-8 w-8 animate-spin text-[#c9a227]" />
      </div>
    );
  }
  if (!user) {
    const next = encodeURIComponent(loc.pathname + loc.search);
    return (
      <Center>
        <h1 className="text-xl font-semibold text-white">Capimax BRX Control Center</h1>
        <p className="mt-2 text-sm text-slate-300">{L("Sign in with your staff account to continue.", "سجّل الدخول بحساب الموظف للمتابعة.")}</p>
        <Button asChild className="mt-6 bg-[#c9a227] text-[#0b1f3a] hover:bg-[#d8b43a]">
          <Link to={`/auth?next=${next}`}>{L("Sign in", "تسجيل الدخول")}</Link>
        </Button>
      </Center>
    );
  }
  if (meError || !me) {
    return (
      <Center>
        <ShieldAlert className="mx-auto h-10 w-10 text-[#c9a227]" />
        <h1 className="mt-4 text-xl font-semibold text-white">{L("No Control Center access", "لا تملك صلاحية مركز التحكم")}</h1>
        <p className="mt-2 max-w-md text-sm text-slate-300">
          {L(
            "Your account has no Control Center role. The general manager can give you one from Users & roles.",
            "حسابك ليس له دور في مركز التحكم. يمكن للمدير العام منحك دوراً من شاشة المستخدمين والأدوار.",
          )}
        </p>
        <Button asChild variant="outline" className="mt-6">
          <Link to="/">{L("Back to the platform", "العودة إلى المنصة")}</Link>
        </Button>
      </Center>
    );
  }
  return <Shell />;
}

function Center({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-[radial-gradient(ellipse_at_top,#163a63,#0b1f3a_60%)] p-6 text-center">
      <div>
        <img src="/capimax-brx-logo-light.svg" alt="Capimax BRX" className="mx-auto mb-8 h-10" />
        {children}
      </div>
    </div>
  );
}

function Shell() {
  const { isRTL } = useControl();
  const [mobileOpen, setMobileOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setMobileOpen(false), [loc.pathname, loc.search]);
  return (
    <div className="min-h-screen bg-[#f4f6fa] text-slate-800">
      <aside className="fixed inset-y-0 start-0 z-30 hidden w-72 lg:block">
        <Sidebar />
      </aside>
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side={isRTL ? "right" : "left"} className="w-72 border-0 p-0">
          <Sidebar />
        </SheetContent>
      </Sheet>
      <div className="lg:ps-72">
        <Topbar onMenu={() => setMobileOpen(true)} />
        <main className="mx-auto max-w-[1600px] p-4 md:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function Sidebar() {
  const { me, pick, L } = useControl();
  const loc = useLocation();
  const activeModule = useMemo(() => {
    const path = loc.pathname + loc.search;
    for (const m of MODULES) if (m.screens.some((s) => path === s.to || path.startsWith(s.to + "/") || loc.pathname === s.to.split("?")[0])) return m.code;
    return "";
  }, [loc.pathname, loc.search]);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  useEffect(() => {
    if (activeModule) setOpen((o) => ({ ...o, [activeModule]: true }));
  }, [activeModule]);
  const names = Object.fromEntries((me?.modules ?? []).map((m) => [m.code, m]));

  return (
    <div className="flex h-full flex-col bg-[#0b1f3a] text-slate-300">
      <Link to="/control" className="flex items-center gap-3 border-b border-white/10 px-5 py-4">
        <img src="/capimax-brx-logo-light.svg" alt="Capimax BRX" className="h-8" />
        <div className="leading-tight">
          <div className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[#c9a227]">Control Center</div>
          <div className="text-[10px] text-slate-400">{L("Data & control centre", "مركز التحكم والبيانات")}</div>
        </div>
      </Link>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-3 [scrollbar-width:thin]">
        {MODULES.map((m) => {
          const Icon = m.icon;
          const isOpen = !!open[m.code];
          const active = activeModule === m.code;
          return (
            <div key={m.code}>
              <button
                onClick={() => setOpen((o) => ({ ...o, [m.code]: !o[m.code] }))}
                className={cn(
                  "group flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-start text-[13px] transition",
                  active ? "bg-white/[0.06] text-white" : "hover:bg-white/[0.04] hover:text-white",
                )}
              >
                <Icon className={cn("h-4 w-4 shrink-0", active ? "text-[#c9a227]" : "text-slate-400 group-hover:text-[#c9a227]")} />
                <span className="w-7 shrink-0 font-mono text-[10px] text-slate-500">{m.code}</span>
                <span className="flex-1 leading-snug">{names[m.code] ? pick(names[m.code]) : m.code}</span>
                <ChevronDown className={cn("h-3.5 w-3.5 shrink-0 text-slate-500 transition", isOpen && "rotate-180")} />
              </button>
              {isOpen && (
                <div className="mb-1 ms-[1.35rem] space-y-0.5 border-s border-white/10 py-1 ps-3">
                  {m.screens.map((s) => (
                    <NavLink
                      key={s.code}
                      to={s.to}
                      end
                      className={() => {
                        const here = loc.pathname + loc.search === s.to || (!s.to.includes("?") && loc.pathname === s.to);
                        return cn(
                          "block truncate rounded-md px-2 py-1.5 text-[12.5px] transition",
                          here ? "bg-[#c9a227]/15 font-medium text-[#e7c65a]" : "text-slate-400 hover:text-white",
                        );
                      }}
                    >
                      {pick(s)}
                    </NavLink>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </nav>
      <div className="border-t border-white/10 p-3 text-[11px] text-slate-500">
        <div className="truncate">{me?.user.email}</div>
        <div className="mt-0.5 font-medium text-[#c9a227]">{me ? pick({ en: me.grant.role_name_en, ar: me.grant.role_name_ar }) : ""}</div>
      </div>
    </div>
  );
}

function Topbar({ onMenu }: { onMenu: () => void }) {
  const { L, lang, toggleLang, me, pick } = useControl();
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const loc = useLocation();
  const [q, setQ] = useState("");
  useEffect(() => {
    if (loc.pathname === "/control/search") setQ(new URLSearchParams(loc.search).get("q") ?? "");
  }, [loc.pathname, loc.search]);

  const jobsQ = useQuery({
    queryKey: ["control", "jobs"],
    queryFn: () => capi<Job[]>("/jobs/"),
    refetchInterval: (q) => ((q.state.data ?? []).some((j) => j.status === "queued" || j.status === "running") ? 2500 : 30000),
  });
  const running = (jobsQ.data ?? []).filter((j) => j.status === "queued" || j.status === "running").length;

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-[1600px] items-center gap-3 px-4 md:px-6">
        <Button variant="ghost" size="icon" className="lg:hidden" onClick={onMenu}>
          <Menu className="h-5 w-5" />
        </Button>
        <form
          className="relative max-w-xl flex-1"
          onSubmit={(e) => {
            e.preventDefault();
            if (q.trim().length >= 2) navigate(`/control/search?q=${encodeURIComponent(q.trim())}`);
          }}
        >
          <Search className="pointer-events-none absolute start-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={L(
              "Search anything: name, email, INV-…, WD-…, CERT-…, payment reference, wallet or contract address",
              "ابحث عن أي شيء: اسم، بريد، INV-…، WD-…، CERT-…، مرجع دفع، عنوان محفظة أو عقد",
            )}
            className="h-10 w-full rounded-xl border border-slate-200 bg-slate-50 pe-3 ps-9 text-sm outline-none transition focus:border-[#c9a227] focus:bg-white focus:ring-2 focus:ring-[#c9a227]/20"
          />
        </form>
        <div className="ms-auto flex items-center gap-1.5">
          <Button variant="ghost" size="sm" className="gap-1.5" onClick={toggleLang} title={L("Switch language", "تغيير اللغة")}>
            <Languages className="h-4 w-4" />
            {lang === "ar" ? "English" : "العربية"}
          </Button>
          <Button variant="ghost" size="sm" asChild className="relative gap-1.5">
            <Link to="/control/downloads" title={L("Downloads centre", "مركز التنزيلات")}>
              {running ? <Loader2 className="h-4 w-4 animate-spin text-[#c9a227]" /> : <Download className="h-4 w-4" />}
              <span className="hidden md:inline">{L("Downloads", "التنزيلات")}</span>
              {running > 0 && <span className="absolute -top-0.5 end-0.5 rounded-full bg-[#c9a227] px-1.5 text-[10px] font-bold text-white">{running}</span>}
            </Link>
          </Button>
          <div className="mx-1 hidden h-8 w-px bg-slate-200 md:block" />
          <div className="hidden text-end md:block">
            <div className="text-xs font-medium text-slate-700">{me?.user.name || me?.user.email}</div>
            <div className="text-[11px] text-[#9a7a12]">{me ? pick({ en: me.grant.role_name_en, ar: me.grant.role_name_ar }) : ""}</div>
          </div>
          <Button variant="ghost" size="icon" asChild title={L("Open the platform", "فتح المنصة")}>
            <Link to="/">
              <ExternalLink className="h-4 w-4" />
            </Link>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            title={L("Sign out", "تسجيل الخروج")}
            onClick={async () => {
              await signOut();
              navigate("/auth?next=/control");
            }}
          >
            <LogOut className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </header>
  );
}
