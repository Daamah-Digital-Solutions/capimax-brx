import { createContext, useCallback, useContext, useEffect, useMemo, useRef, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useLanguage } from "@/contexts/LanguageContext";
import { capi, setControlLang } from "./api";
import { setFormatLang } from "./format";
import type { Capability, Level, Me } from "./types";

const RANK: Record<Level, number> = { none: 0, masked: 1, view: 2, full: 3 };

interface Ctx {
  lang: "ar" | "en";
  isRTL: boolean;
  /** Pick the text for the current language: L("Export", "تصدير"). */
  L: (en: string, ar: string) => string;
  /** Pick the en/ar field of an API object. */
  pick: (o: { en?: unknown; ar?: unknown } | null | undefined) => string;
  me: Me | undefined;
  meLoading: boolean;
  meError: unknown;
  level: (cap: Capability) => Level;
  can: (cap: Capability, min?: Level) => boolean;
  /** Raw (unmasked) view of a data category. */
  sees: (cap: Capability) => boolean;
  toggleLang: () => void;
  /** The label of a stored value (status, method, kind) in the current language, when one is known. */
  valueLabel: (v: string) => string | undefined;
  /** A record field's name (an audit diff key) in the current language — humanized when not known. */
  fieldLabel: (key: string) => string;
}

const ControlCtx = createContext<Ctx | null>(null);

export function ControlProvider({ children }: { children: ReactNode }) {
  const { language, setLanguage } = useLanguage();
  const lang: "ar" | "en" = language === "ar" ? "ar" : "en";
  setControlLang(lang);
  setFormatLang(lang);
  useEffect(() => {
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    document.documentElement.lang = lang;
  }, [lang]);
  // The server names things in the reader's language (property names, lists, labels): switching
  // language refetches what is on screen instead of showing the other language from the cache.
  const qc = useQueryClient();
  const firstLang = useRef(lang);
  useEffect(() => {
    if (firstLang.current === lang) return;
    firstLang.current = lang;
    void qc.invalidateQueries({ queryKey: ["control"] });
  }, [lang, qc]);

  const meQ = useQuery({
    queryKey: ["control", "me"],
    queryFn: () => capi<Me>("/me/"),
    retry: false,
    staleTime: 60_000,
  });

  const L = useCallback((en: string, ar: string) => (lang === "ar" ? ar : en), [lang]);
  const pick = useCallback(
    (o: { en?: unknown; ar?: unknown } | null | undefined) =>
      o ? String((lang === "ar" ? o.ar : o.en) ?? o.en ?? "") : "",
    [lang],
  );
  const level = useCallback(
    (cap: Capability): Level => (meQ.data?.grant.permissions?.[cap] as Level) || "none",
    [meQ.data],
  );
  const can = useCallback((cap: Capability, min: Level = "view") => RANK[level(cap)] >= RANK[min], [level]);
  const sees = useCallback((cap: Capability) => RANK[level(cap)] >= RANK.view, [level]);
  const fieldLabel = useCallback(
    (k: string) => {
      const l = meQ.data?.field_labels?.[k];
      return l ? (lang === "ar" ? l[1] : l[0]) : k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
    },
    [meQ.data, lang],
  );
  const valueLabel = useCallback(
    (v: string) => {
      const l = meQ.data?.labels?.[String(v ?? "").toLowerCase()];
      return l ? (lang === "ar" ? l[1] : l[0]) : undefined;
    },
    [meQ.data, lang],
  );

  const value = useMemo<Ctx>(
    () => ({
      lang,
      isRTL: lang === "ar",
      L,
      pick,
      me: meQ.data,
      meLoading: meQ.isLoading,
      meError: meQ.error,
      level,
      can,
      sees,
      toggleLang: () => setLanguage(lang === "ar" ? "en" : "ar"),
      valueLabel,
      fieldLabel,
    }),
    [lang, L, pick, meQ.data, meQ.isLoading, meQ.error, level, can, sees, setLanguage, valueLabel, fieldLabel],
  );
  return <ControlCtx.Provider value={value}>{children}</ControlCtx.Provider>;
}

export function useControl() {
  const v = useContext(ControlCtx);
  if (!v) throw new Error("useControl outside ControlProvider");
  return v;
}
