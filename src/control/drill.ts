import type { Drill, QueryParams } from "./types";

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

export function dataPath(dataset: string, params?: QueryParams, title?: string) {
  const q = new URLSearchParams();
  const enc = encodeParams(params);
  if (enc) q.set("p", enc);
  if (title) q.set("t", title);
  const qs = q.toString();
  return `/control/data/${encodeURIComponent(dataset)}${qs ? `?${qs}` : ""}`;
}

/** Where a number / chart bar / KPI leads: a record profile or the list of records behind it. */
export function drillPath(d: Drill | null | undefined, title?: string): string | null {
  if (!d) return null;
  if (d.entity && d.id) return recordPath(d.entity, d.id);
  if (d.dataset) return dataPath(d.dataset, d.params, title);
  return null;
}
