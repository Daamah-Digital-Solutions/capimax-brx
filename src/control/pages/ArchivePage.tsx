import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, CheckCircle2, CloudOff, Loader2, Play, Save, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { dataPath } from "../drill";
import { fmtDateTime, fmtNumber } from "../format";
import { Btn, ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import type { GroupResult } from "../types";

interface Policy {
  retention_years: number;
  legal_basis: string;
  archive_sumsub: boolean;
  archive_local_uploads: boolean;
  auto_archive_new: boolean;
  expiry_warning_days: number;
  updated_by: string;
  updated_at: string | null;
}

interface ArchiveJob {
  id: string;
  status: string;
  error?: string;
  result?: { local?: Record<string, Record<string, number>>; sumsub?: Record<string, number | boolean> };
}

const STATUS: Record<string, { en: string; ar: string; icon: typeof Archive; tone: string }> = {
  archived: { en: "Copy kept at Capimax", ar: "نسخة محفوظة لدى كابيماكس", icon: CheckCircle2, tone: "text-cc-green-600 bg-cc-green-50" },
  provider_only: { en: "Only at Sumsub", ar: "لدى Sumsub فقط", icon: CloudOff, tone: "text-cc-ink-700 bg-cc-mist-100" },
  failed: { en: "Retrieval failed", ar: "تعذّر الاسترجاع", icon: TriangleAlert, tone: "text-cc-red-600 bg-cc-red-100" },
};

/** M03-S5: how long verification documents are kept, which sources are archived, and running it. */
export default function ArchivePage() {
  const { L, can, me } = useControl();
  const qc = useQueryClient();
  const [running, setRunning] = useState(false);
  const pol = useQuery({ queryKey: ["control", "archive-policy"], queryFn: () => capi<Policy>("/archive/policy/") });
  const summary = useQuery({
    queryKey: ["control", "archive-summary"],
    queryFn: () => capi<GroupResult>("/datasets/documents/group/", { body: { group_by: ["archive"], measures: [{ fn: "count" }], include_test: true } }),
  });
  const expiring = useQuery({
    queryKey: ["control", "archive-expiring"],
    queryFn: () => capi<GroupResult>("/datasets/documents/group/", { body: { filters: { expiring: true }, measures: [{ fn: "count" }], include_test: true } }),
  });
  const expired = useQuery({
    queryKey: ["control", "archive-expired"],
    queryFn: () => capi<GroupResult>("/datasets/documents/group/", { body: { filters: { expired: true }, measures: [{ fn: "count" }], include_test: true } }),
  });
  const [f, setF] = useState<Policy | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (pol.data) setF(pol.data);
  }, [pol.data]);

  const isGM = me?.grant.role === "general_manager";
  const canEdit = isGM || (can("id_documents", "full") && can("edit", "full"));
  const canRun = can("id_documents", "full");

  if (pol.isLoading || !f) return pol.error ? <ErrorBox error={pol.error} /> : <Loading />;
  const save = async () => {
    setBusy(true);
    try {
      const { updated_by: _u, updated_at: _a, ...body } = f;
      await capi("/archive/policy/", { method: "PUT", body });
      toast.success(L("Archiving settings saved.", "حُفظت إعدادات الأرشفة."));
      qc.invalidateQueries({ queryKey: ["control", "archive-policy"] });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  // Archiving is a background job: wait for it, say what it did, then refresh the counts.
  const runNow = async () => {
    setRunning(true);
    try {
      let job = await capi<ArchiveJob>("/archive/run/", { body: {} });
      toast.message(L("Archiving started…", "بدأت الأرشفة…"));
      for (let i = 0; i < 240 && (job.status === "queued" || job.status === "running"); i++) {
        await new Promise((r) => setTimeout(r, 1500));
        job = await capi<ArchiveJob>(`/jobs/${job.id}/`);
      }
      if (job.status === "done") {
        const local = Object.values(job.result?.local ?? {}).reduce<Record<string, number>>((acc, c) => {
          for (const [k, v] of Object.entries(c ?? {})) acc[k] = (acc[k] ?? 0) + Number(v || 0);
          return acc;
        }, {});
        const ss = job.result?.sumsub ?? {};
        const kept = (local.archived ?? 0) + (local.new_version ?? 0) + Number(ss.archived ?? 0);
        const failed = (local.failed ?? 0) + Number(ss.failed ?? 0);
        const same = (local.refreshed ?? 0) + (local.skipped ?? 0) + Number(ss.refreshed ?? 0) + Number(ss.skipped ?? 0);
        const desc = [
          L(`${fmtNumber(kept)} new copies kept`, `${fmtNumber(kept)} نسخة جديدة محفوظة`),
          // "skipped" = the kept copy is already the same file; "refreshed" = only its details changed
          L(`${fmtNumber(same)} already kept, up to date`, `${fmtNumber(same)} محفوظة ومحدَّثة مسبقاً`),
          failed ? L(`${fmtNumber(failed)} failed`, `تعذّر ${fmtNumber(failed)}`) : "",
          ss.not_configured ? L("Sumsub is not connected on this server", "Sumsub غير متصل على هذا الخادم") : "",
        ].filter(Boolean).join(" · ");
        (failed ? toast.warning : toast.success)(L("Archiving finished", "انتهت الأرشفة"), { description: desc });
      } else if (job.status === "failed") {
        toast.error(job.error || L("Archiving failed.", "تعذرت الأرشفة."));
      }
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setRunning(false);
      for (const k of ["archive-summary", "archive-expiring", "archive-expired", "group", "query"]) qc.invalidateQueries({ queryKey: ["control", k] });
    }
  };
  const groups = summary.data?.groups ?? [];
  const total = Number(summary.data?.totals?.m0 ?? 0);
  const count = (k: string) => Number(groups.find((g) => g.archive === k)?.m0 ?? 0);
  const tiles: { key: string; en: string; ar: string; n: number; icon: typeof Archive; tone: string; to: string }[] = [
    ...Object.entries(STATUS).map(([k, s]) => ({
      key: k,
      en: s.en,
      ar: s.ar,
      n: count(k),
      icon: s.icon,
      tone: s.tone,
      to: dataPath("documents", { filters: { archive: [k] }, include_test: true }, { en: s.en, ar: s.ar }),
    })),
    {
      key: "expiring",
      en: `Expiring within ${f.expiry_warning_days} days`,
      ar: `تنتهي خلال ${f.expiry_warning_days} يوماً`,
      n: Number(expiring.data?.totals?.m0 ?? 0),
      icon: TriangleAlert,
      tone: "text-cc-amber-600 bg-cc-amber-100",
      to: dataPath("documents", { filters: { expiring: true }, include_test: true }, { en: "Expiring soon", ar: "تنتهي قريباً" }),
    },
    {
      key: "expired",
      en: "Expired",
      ar: "منتهية",
      n: Number(expired.data?.totals?.m0 ?? 0),
      icon: TriangleAlert,
      tone: "text-cc-red-600 bg-cc-red-100",
      to: dataPath("documents", { filters: { expired: true }, include_test: true }, { en: "Expired", ar: "منتهية" }),
    },
  ];

  return (
    <div>
      <PageHeader
        code="M03-S5"
        title={L("Archiving settings", "إعدادات الأرشفة")}
        intro={L(
          "Copies of verification documents are kept at Capimax for the retention period below, independent of Sumsub. Every preview and download is recorded in the access log.",
          "تُحفظ نسخ مستندات التحقق لدى كابيماكس طوال مدة الاحتفاظ أدناه، بشكل مستقل عن Sumsub. وتُسجَّل كل معاينة وتنزيل في سجل الوصول.",
        )}
        actions={
          canRun && (
            <Btn variant="primary" disabled={running} onClick={runNow}>
              {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {running ? L("Archiving…", "جارٍ الأرشفة…") : L("Run archiving now", "تشغيل الأرشفة الآن")}
            </Btn>
          )
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <div className="cc-hero rounded-2xl p-4 text-white shadow-sm">
          <div className="text-xs text-white/60">{L("Verification documents", "مستندات التحقق")}</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{summary.isLoading ? "…" : fmtNumber(total)}</div>
        </div>
        {tiles.map((t) => (
          <Link key={t.key} to={t.to} className="group cc-card p-4 shadow-sm transition hover:border-cc-green-500/60">
            <div className="flex items-center gap-2 text-xs text-cc-mist-500">
              <span className={`rounded-md p-1 ${t.tone}`}>
                <t.icon className="h-3.5 w-3.5" />
              </span>
              {L(t.en, t.ar)}
            </div>
            <div className="mt-1 text-2xl font-semibold tabular-nums text-cc-ink-900 group-hover:text-cc-green-700">{fmtNumber(t.n)}</div>
          </Link>
        ))}
      </div>

      <section className="cc-card p-5 shadow-sm">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-semibold text-cc-ink-900">{L("Retention policy", "سياسة الاحتفاظ")}</h2>
          {f.updated_at && (
            <span className="text-xs text-cc-mist-400">
              {L("Last changed", "آخر تعديل")} {fmtDateTime(f.updated_at)} {f.updated_by && `· ${f.updated_by}`}
            </span>
          )}
        </div>
        <fieldset disabled={!canEdit} className="grid gap-5 lg:grid-cols-2">
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <Field label={L("Keep documents for (years)", "مدة الاحتفاظ (سنوات)")}>
                <Input type="number" min={1} max={50} value={f.retention_years} onChange={(e) => setF({ ...f, retention_years: Number(e.target.value) })} />
              </Field>
              <Field label={L("Warn before expiry (days)", "التنبيه قبل الانتهاء (أيام)")}>
                <Input type="number" min={1} max={365} value={f.expiry_warning_days} onChange={(e) => setF({ ...f, expiry_warning_days: Number(e.target.value) })} />
              </Field>
            </div>
            <Field label={L("Legal basis for keeping the documents", "السند القانوني للاحتفاظ بالمستندات")}>
              <Textarea rows={4} value={f.legal_basis} onChange={(e) => setF({ ...f, legal_basis: e.target.value })} />
            </Field>
          </div>
          <div className="space-y-3">
            {(
              [
                ["archive_sumsub", "Archive documents verified through Sumsub", "أرشفة المستندات الموثقة عبر Sumsub", "A copy is fetched from Sumsub and stored privately at Capimax.", "تُجلب نسخة من Sumsub وتُحفظ بشكل خاص لدى كابيماكس."],
                ["archive_local_uploads", "Archive documents uploaded on the platform", "أرشفة المستندات المرفوعة على المنصة", "Company and partner documents uploaded directly.", "مستندات الشركات والشركاء المرفوعة مباشرة."],
                ["auto_archive_new", "Archive automatically every night", "الأرشفة التلقائية كل ليلة", "After 03:00 UTC, new and changed documents are copied in and any that failed are tried again. Off: only when someone runs archiving now.", "بعد الساعة 03:00 بتوقيت UTC تُنسخ المستندات الجديدة والمعدلة ويُعاد محاولة ما فشل. عند الإيقاف: فقط عند تشغيل الأرشفة يدوياً."],
              ] as const
            ).map(([k, en, ar, den, dar]) => (
              <label key={k} className="flex items-start justify-between gap-4 rounded-xl border border-cc-mist-100 p-3">
                <span>
                  <span className="block text-sm font-medium text-cc-ink-900">{L(en, ar)}</span>
                  <span className="block text-xs text-cc-mist-500">{L(den, dar)}</span>
                </span>
                <Switch checked={f[k]} onCheckedChange={(v) => setF({ ...f, [k]: v })} />
              </label>
            ))}
          </div>
        </fieldset>
        {canEdit ? (
          <div className="mt-5 flex justify-end">
            <Btn variant="primary" disabled={busy} onClick={save}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {L("Save settings", "حفظ الإعدادات")}
            </Btn>
          </div>
        ) : (
          <p className="mt-4 text-xs text-cc-mist-400">{L("Your role can view these settings but not change them.", "يمكن لدورك عرض هذه الإعدادات دون تعديلها.")}</p>
        )}
      </section>
    </div>
  );
}
