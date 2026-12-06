import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet, FileText, Loader2, Sheet } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import { AR_RECORDS, countLabel, fmtNumber } from "../format";
import type { DatasetMeta, Job, QueryParams } from "../types";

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
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{L("Export", "تصدير")} · {title}</DialogTitle>
          <DialogDescription>
            {L(
              "The file states the platform, period, filters, currency and extraction date. Your role's masking applies to the file too.",
              "يذكر الملف اسم المنصة والفترة والفلاتر والعملة وتاريخ الاستخراج. ويُطبَّق حجب صلاحيتك على الملف أيضاً.",
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-2">
            {formats.map(([k, t, Icon]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFormat(k)}
                className={cn(
                  "flex flex-col items-center gap-1 rounded-xl border p-3 text-sm",
                  format === k ? "border-[#c9a227] bg-[#fdf8e6] font-semibold text-[#7a5c00]" : "border-slate-200 text-slate-600 hover:border-slate-400",
                )}
              >
                <Icon className="h-5 w-5" />
                {t}
              </button>
            ))}
          </div>
          <div className="space-y-1.5">
            <div className="text-xs font-semibold text-slate-600">{L("Which records", "أي السجلات")}</div>
            {(
              [
                ["all", L(`All matching records (${fmtNumber(total)}) — not only this page`, `كل السجلات المطابقة (${fmtNumber(total)}) — وليس هذه الصفحة فقط`), true],
                ["selected", L(`Selected rows (${selected.length})`, `الصفوف المحددة (${selected.length})`), selected.length > 0],
                ["page", L(`This page (${pageIds.length})`, `هذه الصفحة (${pageIds.length})`), pageIds.length > 0],
              ] as [typeof scope, string, boolean][]
            ).map(([k, t, ok]) => (
              <label key={k} className={cn("flex items-center gap-2 rounded-lg border px-3 py-2 text-sm", !ok && "opacity-40", scope === k && "border-[#0f2744] bg-slate-50")}>
                <input type="radio" name="scope" disabled={!ok} checked={scope === k} onChange={() => setScope(k)} />
                {t}
              </label>
            ))}
          </div>
          <div>
            <div className="mb-1.5 flex items-center justify-between text-xs font-semibold text-slate-600">
              <span>{L("Columns", "الأعمدة")} ({cols.length})</span>
              <span className="space-x-2 font-normal rtl:space-x-reverse">
                <button className="hover:underline" onClick={() => setCols(meta.columns.map((c) => c.key))}>{L("All", "الكل")}</button>
                <button className="hover:underline" onClick={() => setCols(meta.columns.filter((c) => c.default).map((c) => c.key))}>{L("Default", "الافتراضي")}</button>
              </span>
            </div>
            <div className="grid max-h-48 grid-cols-2 gap-1 overflow-y-auto rounded-lg border p-2">
              {meta.columns.map((c) => (
                <label key={c.key} className="flex items-center gap-2 text-xs">
                  <Checkbox
                    checked={cols.includes(c.key)}
                    onCheckedChange={(v) => setCols(v ? meta.columns.filter((x) => cols.includes(x.key) || x.key === c.key).map((x) => x.key) : cols.filter((k) => k !== c.key))}
                  />
                  {pick(c)}
                  {c.masked && <span className="text-slate-400">•</span>}
                </label>
              ))}
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{L("Cancel", "إلغاء")}</Button>
          <Button disabled={busy || !cols.length || n === 0} onClick={submit} className="bg-[#0f2744] hover:bg-[#163a63]">
            {busy && <Loader2 className="me-2 h-4 w-4 animate-spin" />}
            {`${L("Prepare file", "تجهيز الملف")} (${countLabel(n, ["record", "records"], AR_RECORDS)})`}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
