// Control Center API (/api/control/…). Every call is authenticated; the UI language is sent so
// labels, file titles and PDFs come back in Arabic or English.
import { authedFetch, parseResponse } from "@/integrations/api/client";

let currentLang: "ar" | "en" = "en";
export function setControlLang(lang: "ar" | "en") {
  currentLang = lang;
}

const base = "/control";

/** The UI language travels as ?lang= (a custom header would need a CORS change on the API). */
function withLang(path: string) {
  return `${base}${path}${path.includes("?") ? "&" : "?"}lang=${currentLang}`;
}

export async function capi<T = unknown>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const res = await authedFetch(withLang(path), {
    method: opts.method ?? (opts.body !== undefined ? "POST" : "GET"),
    headers: { "Content-Type": "application/json" },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  return (await parseResponse(res)) as T;
}

export async function cupload<T = unknown>(path: string, form: FormData): Promise<T> {
  const res = await authedFetch(withLang(path), {
    method: "POST",
    body: form,
  });
  return (await parseResponse(res)) as T;
}

function fileNameFrom(res: Response, fallback: string) {
  const cd = res.headers.get("Content-Disposition") || "";
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd);
  if (star) return decodeURIComponent(star[1]);
  const plain = /filename="?([^";]+)"?/i.exec(cd);
  return plain ? plain[1] : fallback;
}

/** Download a file from the API and save it (the server audits every download). */
export async function cdownload(path: string, fallbackName = "download") {
  const res = await authedFetch(withLang(path));
  const blob = await res.blob();
  const name = fileNameFrom(res, fallbackName);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

/** Open a file inline (document preview) in a new tab. */
export async function cpreview(path: string) {
  const win = window.open("", "_blank");
  try {
    const res = await authedFetch(withLang(path));
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    if (win) win.location.href = url;
    else window.location.href = url;
  } catch (e) {
    win?.close();
    throw e;
  }
}

export function errorMessage(e: unknown): string {
  if (e && typeof e === "object" && "message" in e) return String((e as Error).message);
  return String(e);
}
