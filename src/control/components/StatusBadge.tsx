import { cn } from "@/lib/utils";
import { useControl } from "../ControlContext";

/** Labels for a status shown without one, so a badge never prints a raw value. */
const LABELS: Record<string, [string, string]> = {
  pending: ["Pending", "قيد الانتظار"], processing: ["Processing", "قيد التنفيذ"], completed: ["Completed", "مكتمل"],
  approved: ["Approved", "معتمد"], rejected: ["Rejected", "مرفوض"], failed: ["Failed", "فشل"],
  cancelled: ["Cancelled", "ملغي"], paid: ["Paid", "مدفوع"], scheduled: ["Scheduled", "مجدول"],
  draft: ["Draft", "مسودة"], declared: ["Declared", "معلن"], open: ["Open", "مفتوح"],
  in_progress: ["In progress", "قيد المعالجة"], resolved: ["Resolved", "محلول"], dismissed: ["Dismissed", "مستبعد"],
  active: ["Active", "نشط"], credited: ["Credited", "مضاف للرصيد"], succeeded: ["Succeeded", "ناجح"],
  submitted: ["Submitted", "مقدم"], queued: ["Queued", "في الانتظار"], running: ["Running", "قيد التشغيل"],
  done: ["Ready", "جاهز"], expired: ["Expired", "منتهي"], reversed: ["Reversed", "معكوس"],
  refunded: ["Refunded", "مسترد"], matched: ["Matched", "مطابق"], unmatched: ["Unmatched", "غير مطابق"],
};

const GOOD = /^(completed|complete|approved|paid|credited|done|resolved|active|verified|issued|confirmed|executed|settled|success|succeeded|matched|archived|published|kept|live|minted|sold|funded|true|yes)$/;
const WAIT = /^(pending|queued|submitted|in_progress|open|accrued|running|processing|requested|draft|review|under_review|scheduled|partial|partially_paid|listed|reserved|awaiting.*|new|due|upcoming|sumsub_only|only_at_sumsub)$/;
const BAD = /^(failed|rejected|overdue|defaulted|cancelled|canceled|expired|dismissed|forfeited|reversed|refunded|blocked|suspended|missing|error|retrieval_failed|declined|disputed|inactive|false|no)$/;

export function statusTone(v: string) {
  const s = (v || "").toLowerCase();
  if (GOOD.test(s)) return "good";
  if (BAD.test(s)) return "bad";
  if (WAIT.test(s)) return "wait";
  return "neutral";
}

export function StatusBadge({ value, label, className }: { value: string; label?: string; className?: string }) {
  const { L, valueLabel } = useControl();
  const tone = statusTone(value);
  const known = LABELS[(value || "").toLowerCase()];
  const shown = label ?? (known ? L(known[0], known[1]) : valueLabel(value) ?? (value || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium leading-5",
        tone === "good" && "border-emerald-200 bg-emerald-50 text-emerald-700",
        tone === "wait" && "border-amber-200 bg-amber-50 text-amber-700",
        tone === "bad" && "border-rose-200 bg-rose-50 text-rose-700",
        tone === "neutral" && "border-slate-200 bg-slate-50 text-slate-600",
        className,
      )}
    >
      <span
        className={cn(
          "h-1.5 w-1.5 rounded-full",
          tone === "good" && "bg-emerald-500",
          tone === "wait" && "bg-amber-500",
          tone === "bad" && "bg-rose-500",
          tone === "neutral" && "bg-slate-400",
        )}
      />
      {shown}
    </span>
  );
}
