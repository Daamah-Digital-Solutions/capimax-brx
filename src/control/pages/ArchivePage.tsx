import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, CheckCircle2, CloudOff, Loader2, Play, Save, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { dataPath } from "../drill";
import { fmtDateTime, fmtNumber } from "../format";
import { ErrorBox, Field, Loading, PageHeader } from "../components/Page";
import { useStartJob } from "../useJob";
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

const STATUS: Record<string, { en: string; ar: string; icon: typeof Archive; tone: string }> = {
  archived: { en: "Copy kept at Capimax", ar: "نسخة محفوظة لدى كابيماكس", icon: CheckCircle2, tone: "text-emerald-600 bg-emerald-50" },
  provider_only: { en: "Only at Sumsub", ar: "لدى Sumsub فقط", icon: CloudOff, tone: "text-sky-600 bg-sky-50" },
  failed: { en: "Archiving failed", ar: "تعذرت الأرشفة", icon: TriangleAlert, tone: "text-rose-600 bg-rose-50" },
};

/** M03-S5: how long verification documents are kept, which sources are archived, and running it. */
export default function ArchivePage() {
  const { L, can, me } = useControl();
  const qc = useQueryClient();
  const startJob = useStartJob();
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
      to: dataPath("documents", { filters: { archive: [k] }, include_test: true }, L(s.en, s.ar)),
    })),
    {
      key: "expiring",
      en: `Expiring within ${f.expiry_warning_days} days`,
      ar: `تنتهي خلال ${f.expiry_warning_days} يوماً`,
      n: Number(expiring.data?.totals?.m0 ?? 0),
      icon: TriangleAlert,
      tone: "text-amber-600 bg-amber-50",
      to: dataPath("documents", { filters: { expiring: true }, include_test: true }, L("Expiring soon", "تنتهي قريباً")),
    },
    {
      key: "expired",
      en: "Expired",
      ar: "منتهية",
      n: Number(expired.data?.totals?.m0 ?? 0),
      icon: TriangleAlert,
      tone: "text-rose-600 bg-rose-50",
      to: dataPath("documents", { filters: { expired: true }, include_test: true }, L("Expired", "منتهية")),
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
            <Button className="gap-1.5 bg-[#0f2744] hover:bg-[#163a63]" onClick={() => startJob("/archive/run/", {})}>
              <Play className="h-4 w-4" />
              {L("Run archiving now", "تشغيل الأرشفة الآن")}
            </Button>
          )
        }
      />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <div className="rounded-2xl border border-slate-200 bg-[#0f2744] p-4 text-white shadow-sm">
          <div className="text-xs text-white/60">{L("Verification documents", "مستندات التحقق")}</div>
          <div className="mt-1 text-2xl font-semibold tabular-nums">{summary.isLoading ? "…" : fmtNumber(total)}</div>
        </div>
        {tiles.map((t) => (
          <Link key={t.key} to={t.to} className="group rounded-2xl border border-slate-200 bg-white p-4 shadow-sm transition hover:border-[#c9a227]/60">
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <span className={`rounded-md p-1 ${t.tone}`}>
                <t.icon className="h-3.5 w-3.5" />
              </span>
              {L(t.en, t.ar)}
            </div>
            <div className="mt-1 text-2xl font-semibold tabular-nums text-[#0b1f3a] group-hover:text-[#9a7a12]">{fmtNumber(t.n)}</div>
          </Link>
        ))}
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-semibold text-[#0b1f3a]">{L("Retention policy", "سياسة الاحتفاظ")}</h2>
          {f.updated_at && (
            <span className="text-xs text-slate-400">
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
                ["auto_archive_new", "Archive new documents automatically", "أرشفة المستندات الجديدة تلقائياً", "On approval, without waiting for the scheduled run.", "عند الاعتماد، دون انتظار التشغيل المجدول."],
              ] as const
            ).map(([k, en, ar, den, dar]) => (
              <label key={k} className="flex items-start justify-between gap-4 rounded-xl border border-slate-100 p-3">
                <span>
                  <span className="block text-sm font-medium text-slate-800">{L(en, ar)}</span>
                  <span className="block text-xs text-slate-500">{L(den, dar)}</span>
                </span>
                <Switch checked={f[k]} onCheckedChange={(v) => setF({ ...f, [k]: v })} />
              </label>
            ))}
          </div>
        </fieldset>
        {canEdit ? (
          <div className="mt-5 flex justify-end">
            <Button className="gap-1.5 bg-[#0f2744] hover:bg-[#163a63]" disabled={busy} onClick={save}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {L("Save settings", "حفظ الإعدادات")}
            </Button>
          </div>
        ) : (
          <p className="mt-4 text-xs text-slate-400">{L("Your role can view these settings but not change them.", "يمكن لدورك عرض هذه الإعدادات دون تعديلها.")}</p>
        )}
      </section>
    </div>
  );
}
