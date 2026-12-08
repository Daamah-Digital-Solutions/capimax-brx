import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, FileText, Loader2, Sheet } from "lucide-react";
import { toast } from "sonner";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { AR_RECORDS, countLabel, fmtNumber } from "../format";
import type { DatasetMeta, Job, QueryParams } from "../types";
import { Btn } from "./Page";

interface Props {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  meta: DatasetMeta;
  params: QueryParams;
  total: number;
  selected: string[];
  pageIds: string[];
  title: string;
}

/** M13-C4: download everything matching the filters (beyond the page shown), only the selected
 * rows, or the page — with the chosen columns, as Excel, CSV or PDF. Built in the background. */
export function ExportDialog({ open, onOpenChange, meta, params, total, selected, pageIds, title }: Props) {
  const { L, pick, lang } = useControl();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [format, setFormat] = useState<"xlsx" | "csv" | "pdf">("xlsx");
  const [scope, setScope] = useState<"all" | "selected" | "page">("all");
  const [cols, setCols] = useState<string[]>(params.columns ?? []);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (open) {
      setCols(params.columns ?? meta.columns.filter((c) => c.default).map((c) => c.key));
      setScope(selected.length ? "selected" : "all");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const submit = async () => {
    setBusy(true);
    try {
      const { page: _p, page_size: _s, ...rest } = params;
      void _p; void _s;
      const body: Record<string, unknown> = { ...rest, columns: cols, format, lang, title };
      if (scope === "selected") body.ids = selected;
      if (scope === "page") body.ids = pageIds;
      const job = await capi<Job>(`/datasets/${meta.key}/export/`, { body });
      qc.invalidateQueries({ queryKey: ["control", "jobs"] });
      onOpenChange(false);
      toast.success(L("Your file is being prepared", "جارٍ تجهيز ملفك"), {
        description: `${job.ref} · ${L("It will appear in the downloads centre.", "سيظهر في مركز التنزيلات.")}`,
        action: { label: L("Open downloads", "فتح التنزيلات"), onClick: () => navigate("/control/downloads") },
      });
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const formats: [typeof format, string, React.ElementType][] = [
    ["xlsx", "Excel", FileSpreadsheet],
    ["csv", "CSV", Sheet],
    ["pdf", "PDF", FileText],
  ];
  const n = scope === "all" ? total : scope === "selected" ? selected.length : pageIds.length;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl rounded-3xl border-cc-mist-200 p-7">
        <DialogHeader>
          <DialogTitle className="text-[18px] font-extrabold text-cc-ink-900">{L("Export", "تصدير")} · {title}</DialogTitle>
          <DialogDescription className="text-[13px] leading-relaxed text-cc-mist-500">
            {L(
              "The file states the platform, period, filters, currency and extraction date. Your role's masking applies to the file too.",
              "يذكر الملف اسم المنصة والفترة والفلاتر والعملة وتاريخ الاستخراج. ويُطبَّق حجب صلاحيتك على الملف أيضاً.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-2.5">
            {formats.map(([k, t, Icon]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFormat(k)}
                className={cn(
                  "flex flex-col items-center gap-1.5 rounded-2xl border p-4 text-[13px] font-semibold transition",
                  format === k ? "border-cc-green-500 bg-cc-green-50 text-cc-ink-900 ring-2 ring-cc-green-500/20" : "border-cc-mist-200 text-cc-mist-600 hover:border-cc-green-300",
                )}
              >
                <Icon className={cn("h-6 w-6", format === k ? "text-cc-green-600" : "text-cc-mist-400")} />
                {t}
              </button>
            ))}
          </div>
          <div className="space-y-1.5">
            <div className="text-[12px] font-semibold text-cc-mist-600">{L("Which records", "أي السجلات")}</div>
            {(
              [
                ["all", L(`All matching records (${fmtNumber(total)}) — not only this page`, `كل السجلات المطابقة (${fmtNumber(total)}) — وليس هذه الصفحة فقط`), true],
                ["selected", L(`Selected rows (${selected.length})`, `الصفوف المحددة (${selected.length})`), selected.length > 0],
                ["page", L(`This page (${pageIds.length})`, `هذه الصفحة (${pageIds.length})`), pageIds.length > 0],
              ] as [typeof scope, string, boolean][]
            ).map(([k, t, ok]) => (
              <label key={k} className={cn("flex cursor-pointer items-center gap-2.5 rounded-xl border border-cc-mist-200 px-3.5 py-2.5 text-[13px] text-cc-ink-800 transition", !ok && "cursor-not-allowed opacity-40", scope === k && "border-cc-green-500 bg-cc-green-50 font-semibold")}>
                <input type="radio" name="scope" className="accent-[#2FAD6F]" disabled={!ok} checked={scope === k} onChange={() => setScope(k)} />
                {t}
              </label>
            ))}
          </div>
          <div>
            <div className="mb-1.5 flex items-center justify-between text-[12px] font-semibold text-cc-mist-600">
              <span>{L("Columns", "الأعمدة")} ({cols.length})</span>
              <span className="flex gap-3 font-semibold">
                <button className="text-cc-green-700 hover:text-cc-green-600" onClick={() => setCols(meta.columns.map((c) => c.key))}>{L("All", "الكل")}</button>
                <button className="text-cc-mist-500 hover:text-cc-ink-900" onClick={() => setCols(meta.columns.filter((c) => c.default).map((c) => c.key))}>{L("Default", "الافتراضي")}</button>
              </span>
            </div>
            <div className="grid max-h-48 grid-cols-2 gap-1 overflow-y-auto rounded-2xl border border-cc-mist-200 bg-cc-mist-50/60 p-2.5">
              {meta.columns.map((c) => (
                <label key={c.key} className="flex cursor-pointer items-center gap-2 rounded-lg px-1.5 py-1 text-[12px] text-cc-ink-800 hover:bg-white">
                  <Checkbox
                    checked={cols.includes(c.key)}
                    onCheckedChange={(v) => setCols(v ? meta.columns.filter((x) => cols.includes(x.key) || x.key === c.key).map((x) => x.key) : cols.filter((k) => k !== c.key))}
                  />
                  {pick(c)}
                  {c.masked && <span className="text-cc-mist-400">•</span>}
                </label>
              ))}
            </div>
          </div>
        </div>
        <DialogFooter className="gap-2 sm:gap-2">
          <Btn variant="ghost" onClick={() => onOpenChange(false)}>{L("Cancel", "إلغاء")}</Btn>
          <Btn variant="primary" disabled={busy || !cols.length || n === 0} onClick={submit}>
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            {`${L("Prepare file", "تجهيز الملف")} (${countLabel(n, ["record", "records"], AR_RECORDS)})`}
          </Btn>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
