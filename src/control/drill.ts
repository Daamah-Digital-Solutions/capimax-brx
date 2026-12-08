import { formatLang } from "./format";
import type { Drill, QueryParams } from "./types";

/** A drill-down page title: in both languages when known (the page shows the one in use); a plain
 *  string is remembered with the language it was written in, so switching language never leaves a
 *  title in the other language — the page then falls back to the list's own name. */
export type Title = string | { en: string; ar: string };
export const bi = (o: { en?: unknown; ar?: unknown }): Title => ({ en: String(o.en ?? ""), ar: String(o.ar ?? o.en ?? "") });

function b64encode(s: string) {
  return btoa(unescape(encodeURIComponent(s)));
}
function b64decode(s: string) {
  return decodeURIComponent(escape(atob(s)));
}

export function encodeParams(p: QueryParams | undefined): string {
  if (!p || !Object.keys(p).length) return "";
  return b64encode(JSON.stringify(p));
}

export function decodeParams(s: string | null): QueryParams {
  if (!s) return {};
  try {
    return JSON.parse(b64decode(s)) as QueryParams;
  } catch {
    return {};
  }
}

export function recordPath(entity: string, id: string) {
  return `/control/record/${encodeURIComponent(entity)}/${encodeURIComponent(id)}`;
}

export function dataPath(dataset: string, params?: QueryParams, title?: Title) {
  const q = new URLSearchParams();
  const enc = encodeParams(params);
  if (enc) q.set("p", enc);
  if (typeof title === "string") {
    if (title) {
      q.set("t", title);
      q.set("tl", formatLang());
    }
  } else if (title) {
    q.set("t", title.en);
    q.set("ta", title.ar);
  }
  const qs = q.toString();
  return `/control/data/${encodeURIComponent(dataset)}${qs ? `?${qs}` : ""}`;
}

/** Where a number / chart bar / KPI leads: a record profile or the list of records behind it. */
export function drillPath(d: Drill | null | undefined, title?: Title): string | null {
  if (!d) return null;
  if (d.entity && d.id) return recordPath(d.entity, d.id);
  if (d.dataset) return dataPath(d.dataset, d.params, title);
  return null;
}
