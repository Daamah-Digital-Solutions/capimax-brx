import { Suspense, useEffect, useMemo, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, ChevronDown, CornerDownLeft, Download, Languages, Loader2, LogOut, Menu, Search, ShieldAlert } from "lucide-react";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/lib/utils";
import { capi } from "./api";
import { ControlProvider, useControl } from "./ControlContext";
import { MODULES, screenVisible, type Module, type Screen } from "./nav";
import type { Job } from "./types";
import "./theme.css";

/** The menu's sections: the 20 modules grouped by the work they serve. */
const SECTIONS: { en: string; ar: string; modules: string[] }[] = [
  { en: "Overview", ar: "نظرة عامة", modules: ["M01", "M13"] },
  { en: "Clients & assets", ar: "العملاء والأصول", modules: ["M02", "M03", "M04", "M05", "M06"] },
  { en: "Markets", ar: "الأسواق", modules: ["M07", "M08"] },
  { en: "Money & ledger", ar: "الأموال والقيود", modules: ["M09", "M10", "M11"] },
  { en: "Operations", ar: "العمليات", modules: ["M12"] },
  { en: "Costs, assets & rights", ar: "التكاليف والأصول والحقوق", modules: ["M17", "M18", "M19", "M20"] },
  { en: "Governance", ar: "الحوكمة", modules: ["M14", "M15", "M16"] },
];

export default function ControlRoot() {
  useEffect(() => {
    document.body.classList.add("cc-app");
    return () => document.body.classList.remove("cc-app");
  }, []);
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
      <div className="cc-ink-surface flex min-h-screen items-center justify-center">
        <Loader2 className="h-7 w-7 animate-spin text-cc-green-400" />
      </div>
    );
  }
  if (!user) {
    const next = encodeURIComponent(loc.pathname + loc.search);
    return (
      <Center>
        <h1 className="text-2xl font-bold text-white">{L("Control Center", "مركز التحكم")}</h1>
        <p className="mt-2 text-sm text-white/60">{L("Sign in with your staff account to continue.", "سجّل الدخول بحساب الموظف للمتابعة.")}</p>
        <Link
          to={`/auth?next=${next}`}
          className="mt-8 inline-flex h-11 items-center justify-center rounded-xl bg-cc-green-500 px-8 text-sm font-semibold text-cc-ink-900 transition hover:bg-cc-green-400"
        >
          {L("Sign in", "تسجيل الدخول")}
        </Link>
      </Center>
    );
  }
  if (meError || !me) {
    return (
      <Center>
        <ShieldAlert className="mx-auto h-10 w-10 text-cc-green-400" />
        <h1 className="mt-4 text-xl font-bold text-white">{L("No Control Center access", "لا تملك صلاحية مركز التحكم")}</h1>
        <p className="mx-auto mt-2 max-w-sm text-sm text-white/60">
          {L(
            "Your account has no Control Center role. Ask a general manager to grant you one.",
            "حسابك ليس له دور في مركز التحكم. اطلب من المدير العام منحك دوراً.",
          )}
        </p>
        <Link to="/" className="mt-8 inline-flex h-11 items-center rounded-xl border border-white/15 px-6 text-sm font-medium text-white hover:bg-white/5">
          {L("Back to the platform", "العودة إلى المنصة")}
        </Link>
      </Center>
    );
  }
  return <Shell />;
}

function Center({ children }: { children: React.ReactNode }) {
  return (
    <div className="cc-ink-surface relative flex min-h-screen items-center justify-center overflow-hidden p-6 text-center">
      <div className="cc-grid-texture pointer-events-none absolute inset-0" />
      <div className="relative w-full max-w-md rounded-3xl border border-white/10 bg-white/[0.03] px-8 py-12 backdrop-blur">
        <img src="/capimax-brx-logo-light.svg" alt="Capimax BRX" className="mx-auto mb-10 h-9" />
        {children}
      </div>
    </div>
  );
}

function Shell() {
  const { isRTL } = useControl();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const loc = useLocation();
  useEffect(() => setMobileOpen(false), [loc.pathname, loc.search]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <div className="min-h-screen bg-[#f3f5f4] text-cc-mist-800">
      <aside className="fixed inset-y-0 start-0 z-30 hidden w-[272px] lg:block">
        <Sidebar />
      </aside>
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side={isRTL ? "right" : "left"} className="w-[288px] border-0 p-0 [&>button]:text-white">
          <Sidebar />
        </SheetContent>
      </Sheet>
      <div className="lg:ps-[272px]">
        <Topbar onMenu={() => setMobileOpen(true)} onSearch={() => setPaletteOpen(true)} />
        <main className="mx-auto max-w-[1560px] px-4 pb-16 pt-6 md:px-8">
          <Suspense fallback={<div className="flex justify-center py-24"><Loader2 className="h-6 w-6 animate-spin text-cc-green" /></div>}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      <Palette open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  );
}

function isHere(s: Screen, path: string, pathname: string) {
  return path === s.to || (!s.to.includes("?") && pathname === s.to);
}

function Sidebar() {
  const { me, pick, L, lang, toggleLang, can } = useControl();
  const { signOut } = useAuth();
  const navigate = useNavigate();
  const loc = useLocation();
  const path = loc.pathname + loc.search;
  const activeModule = useMemo(() => {
    for (const m of MODULES) if (m.screens.some((s) => isHere(s, path, loc.pathname) || path.startsWith(s.to + "/"))) return m.code;
    for (const m of MODULES) if (m.screens.some((s) => loc.pathname === s.to.split("?")[0])) return m.code;
    return "";
  }, [path, loc.pathname]);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  useEffect(() => {
    if (activeModule) setOpen((o) => ({ ...o, [activeModule]: true }));
  }, [activeModule]);
  const names = Object.fromEntries((me?.modules ?? []).map((m) => [m.code, m]));
  const byCode = Object.fromEntries(MODULES.map((m) => [m.code, m]));
  const who = me?.user.name || me?.user.email || "";
  const initials = who
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");

  return (
    <div className="cc-ink-surface flex h-full flex-col text-white/70">
      <Link to="/control" className="flex items-center gap-3 px-6 pb-5 pt-6">
        <img src="/capimax-brx-logo-light.svg" alt="Capimax BRX" className="h-7" />
        <span className="rounded-md border border-cc-green-500/30 bg-cc-green-500/10 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.14em] text-cc-green-300">
          {L("Control", "التحكم")}
        </span>
      </Link>

      <nav className="cc-dark-scroll flex-1 overflow-y-auto px-3 pb-4">
        {SECTIONS.map((sec) => (
          <div key={sec.en} className="mt-4 first:mt-1">
            <div className="px-3 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-white/35">{L(sec.en, sec.ar)}</div>
            {sec.modules.map((code) => {
              const m = byCode[code] as Module;
              const shown = m.screens.filter((x) => screenVisible(x, can, me?.grant));
              if (!shown.length) return null;   // a module with nothing this role may open is not listed
              const Icon = m.icon;
              const isOpen = !!open[code];
              const active = activeModule === code;
              return (
                <div key={code}>
                  <button
                    onClick={() => setOpen((o) => ({ ...o, [code]: !o[code] }))}
                    className={cn(
                      "group relative flex w-full items-center gap-3 rounded-xl px-3 py-2 text-start text-[13.5px] font-medium transition",
                      active ? "bg-white/[0.07] text-white" : "hover:bg-white/[0.04] hover:text-white",
                    )}
                    title={code}
                  >
                    {active && <span className="absolute inset-y-2 start-0 w-[3px] rounded-full bg-cc-green-500" />}
                    <span
                      className={cn(
                        "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg transition",
                        active ? "bg-cc-green-500 text-cc-ink-900" : "bg-white/[0.06] text-white/60 group-hover:text-cc-green-300",
                      )}
                    >
                      <Icon className="h-[15px] w-[15px]" />
                    </span>
                    <span className="flex-1 truncate leading-snug" title={names[code] ? pick(names[code]) : code}>
                      {L(m.short[0], m.short[1])}
                    </span>
                    <ChevronDown className={cn("h-3.5 w-3.5 shrink-0 text-white/30 transition", isOpen && "rotate-180 text-white/60")} />
                  </button>
                  {isOpen && (
                    <div className="relative mb-1.5 ms-[26px] mt-0.5 space-y-px border-s border-white/[0.08] ps-3">
                      {shown.map((s) => {
                        const here = isHere(s, path, loc.pathname);
                        return (
                          <Link
                            key={s.code}
                            to={s.to}
                            className={cn(
                              "relative flex items-center gap-2 rounded-lg px-2.5 py-[7px] text-[12.75px] transition",
                              here ? "bg-white/[0.08] font-semibold text-white" : "text-white/55 hover:text-white",
                            )}
                          >
                            {here && <span className="absolute -start-[15.5px] h-1.5 w-1.5 rounded-full bg-cc-green-400 ring-4 ring-cc-ink-900" />}
                            <span className="truncate">{pick(s)}</span>
                          </Link>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="border-t border-white/[0.07] p-3">
        <div className="flex items-center gap-3 rounded-xl px-2 py-2">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-cc-green-400 to-cc-green-600 text-xs font-bold text-cc-ink-900">
            {initials || "·"}
          </span>
          <div className="min-w-0 flex-1 leading-tight">
            <div className="truncate text-[12.5px] font-semibold text-white">{who}</div>
            <div className="truncate text-[11px] text-cc-green-300">{me ? pick({ en: me.grant.role_name_en, ar: me.grant.role_name_ar }) : ""}</div>
          </div>
          <button onClick={toggleLang} title={L("Switch language", "تغيير اللغة")} className="rounded-lg p-2 text-white/50 transition hover:bg-white/5 hover:text-white">
            <Languages className="h-4 w-4" />
            <span className="sr-only">{lang === "ar" ? "English" : "العربية"}</span>
          </button>
          <button
            title={L("Sign out", "تسجيل الخروج")}
            onClick={async () => {
              await signOut();
              navigate("/auth?next=/control");
            }}
            className="rounded-lg p-2 text-white/50 transition hover:bg-white/5 hover:text-white"
          >
            <LogOut className="h-4 w-4 rtl:rotate-180" />
          </button>
        </div>
      </div>
    </div>
  );
}

function Topbar({ onMenu, onSearch }: { onMenu: () => void; onSearch: () => void }) {
  const { L, lang, toggleLang } = useControl();
  const jobsQ = useQuery({
    queryKey: ["control", "jobs"],
    queryFn: () => capi<Job[]>("/jobs/"),
    refetchInterval: (q) => ((q.state.data ?? []).some((j) => j.status === "queued" || j.status === "running") ? 2500 : 30000),
  });
  const running = (jobsQ.data ?? []).filter((j) => j.status === "queued" || j.status === "running").length;
  const isMac = typeof navigator !== "undefined" && /Mac/i.test(navigator.platform);

  return (
    <header className="sticky top-0 z-20 border-b border-cc-mist-200/70 bg-[#f3f5f4]/85 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-[1560px] items-center gap-3 px-4 md:px-8">
        <button className="rounded-lg p-2 text-cc-mist-600 hover:bg-white lg:hidden" onClick={onMenu} aria-label={L("Menu", "القائمة")}>
          <Menu className="h-5 w-5" />
        </button>
        <button
          onClick={onSearch}
          className="group flex h-10 w-full max-w-lg items-center gap-2.5 rounded-xl border border-cc-mist-200 bg-white px-3.5 text-start text-sm text-cc-mist-400 shadow-[0_1px_2px_rgba(10,41,40,0.04)] transition hover:border-cc-green-300"
        >
          <Search className="h-4 w-4 text-cc-mist-400 group-hover:text-cc-green-600" />
          <span className="flex-1 truncate">{L("Search people, properties, references, screens…", "ابحث عن أشخاص أو عقارات أو مراجع أو شاشات…")}</span>
          <kbd className="hidden rounded-md border border-cc-mist-200 bg-cc-mist-50 px-1.5 py-0.5 font-sans text-[10.5px] font-semibold text-cc-mist-500 sm:inline" dir="ltr">
            {isMac ? "⌘" : "Ctrl"} K
          </kbd>
        </button>
        <div className="ms-auto flex items-center gap-1.5">
          <Link
            to="/control/downloads"
            title={L("Downloads centre", "مركز التنزيلات")}
            className="relative inline-flex h-10 items-center gap-2 rounded-xl px-3 text-sm font-medium text-cc-mist-600 transition hover:bg-white hover:text-cc-ink-900"
          >
            {running ? <Loader2 className="h-4 w-4 animate-spin text-cc-green-600" /> : <Download className="h-4 w-4" />}
            <span className="hidden md:inline">{L("Downloads", "التنزيلات")}</span>
            {running > 0 && (
              <span className="cc-num absolute -top-0.5 end-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-cc-green-500 px-1 text-[10px] font-bold text-cc-ink-900">
                {running}
              </span>
            )}
          </Link>
          <button
            onClick={toggleLang}
            className="hidden h-10 items-center gap-2 rounded-xl px-3 text-sm font-medium text-cc-mist-600 transition hover:bg-white hover:text-cc-ink-900 sm:inline-flex"
          >
            <Languages className="h-4 w-4" />
            {lang === "ar" ? "English" : "العربية"}
          </button>
          <Link
            to="/"
            title={L("Open the platform", "فتح المنصة")}
            className="inline-flex h-10 items-center gap-1.5 rounded-xl border border-cc-mist-200 bg-white px-3 text-sm font-semibold text-cc-ink-900 transition hover:border-cc-green-300"
          >
            <span className="hidden md:inline">{L("Platform", "المنصة")}</span>
            <ArrowUpRight className="h-4 w-4 rtl:-scale-x-100" />
          </Link>
        </div>
      </div>
    </header>
  );
}

/** ⌘K — jump to any screen, or search every record. */
function Palette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { L, pick, me, can } = useControl();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  useEffect(() => {
    if (!open) setQ("");
  }, [open]);
  const names = Object.fromEntries((me?.modules ?? []).map((m) => [m.code, m]));
  const go = (to: string) => {
    onOpenChange(false);
    navigate(to);
  };
  const term = q.trim();
  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput value={q} onValueChange={setQ} placeholder={L("Type a name, email, reference (INV-, WD-, CERT-…) or a screen", "اكتب اسماً أو بريداً أو مرجعاً (INV-، WD-، CERT-…) أو اسم شاشة")} />
      <CommandList className="max-h-[420px]">
        {term.length >= 2 && (
          <CommandGroup heading={L("Records", "السجلات")}>
            <CommandItem value={`__search ${term}`} onSelect={() => go(`/control/search?q=${encodeURIComponent(term)}`)} className="gap-2">
              <Search className="h-4 w-4 text-cc-green-600" />
              <span>
                {L("Search every record for", "ابحث في كل السجلات عن")} <b className="text-cc-ink-900">“{term}”</b>
              </span>
              <CornerDownLeft className="ms-auto h-3.5 w-3.5 text-cc-mist-400 rtl:-scale-x-100" />
            </CommandItem>
          </CommandGroup>
        )}
        <CommandEmpty>{L("No screen matches.", "لا توجد شاشة مطابقة.")}</CommandEmpty>
        {MODULES.map((m) => {
          const Icon = m.icon;
          return (
            <CommandGroup key={m.code} heading={names[m.code] ? pick(names[m.code]) : m.code}>
              {m.screens.filter((x) => screenVisible(x, can, me?.grant)).map((s) => (
                <CommandItem key={s.code} value={`${s.en} ${s.ar} ${s.code}`} onSelect={() => go(s.to)} className="gap-2">
                  <Icon className="h-4 w-4 text-cc-mist-400" />
                  <span>{pick(s)}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          );
        })}
      </CommandList>
    </CommandDialog>
  );
}
