import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Eye, Loader2, Wrench } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { capi, cdownload, cpreview, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import type { Row } from "../types";
import { Btn } from "./Page";
import { StatusBadge } from "./StatusBadge";

/** Preview / download an archived document — separate permissions, every access logged (M03-C7). */
export function DocumentActions({ row, hero }: { row: Row; refresh?: () => void; hero?: boolean }) {
  const { L, can } = useControl();
  const [busy, setBusy] = useState<"" | "view" | "download">("");
  const kept = row.archive === undefined || row.archive === "archived";
  if (!can("id_documents", "view")) return <span className={hero ? "text-[12px] text-white/50" : "text-[11px] text-cc-mist-300"}>{L("No access", "لا صلاحية")}</span>;
  if (!kept) return <span className={hero ? "text-[12px] text-white/60" : "text-[11px] text-cc-mist-400"}>{L("Not kept at Capimax", "غير محفوظ لدى كابيماكس")}</span>;
  const run = async (kind: "view" | "download") => {
    setBusy(kind);
    try {
      if (kind === "view") await cpreview(`/documents/${row._id}/view/`);
      else await cdownload(`/documents/${row._id}/download/`, "document");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  if (hero) {
    // On the document's own page: the two actions, side by side in the header.
    return (
      <div className="flex flex-wrap gap-2">
        <Btn variant="accent" onClick={() => run("view")} disabled={!!busy}>
          {busy === "view" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}
          {L("Preview", "معاينة")}
        </Btn>
        {can("id_documents", "full") && (
          <Btn variant="secondary" onClick={() => run("download")} disabled={!!busy}>
            {busy === "download" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
            {L("Download", "تنزيل")}
          </Btn>
        )}
      </div>
    );
  }
  return (
    <div className="flex justify-end gap-1">
      <Button size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs" onClick={() => run("view")} disabled={!!busy}>
        {busy === "view" ? <Loader2 className="h-3 w-3 animate-spin" /> : <Eye className="h-3 w-3" />}
        {L("Preview", "معاينة")}
      </Button>
      {can("id_documents", "full") && (
        <Button size="sm" variant="outline" className="h-7 px-2" onClick={() => run("download")} disabled={!!busy} title={L("Download", "تنزيل")}>
          {busy === "download" ? <Loader2 className="h-3 w-3 animate-spin" /> : <Download className="h-3 w-3" />}
        </Button>
      )}
    </div>
  );
}

/** Work an exception: assign an owner, record the action taken and its result (M12-C5). */
export function ExceptionActions({ row, refresh, hero }: { row: Row; refresh: () => void; hero?: boolean }) {
  const { L, can } = useControl();
  const [open, setOpen] = useState(false);
  if (!(can("edit", "full") || can("approve", "full"))) return null;
  return (
    <>
      {hero ? (
        <Btn variant="accent" onClick={() => setOpen(true)}>
          <Wrench className="h-4 w-4" />
          {L("Work this exception", "معالجة الاستثناء")}
        </Btn>
      ) : (
        <Button size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs" onClick={() => setOpen(true)}>
          <Wrench className="h-3 w-3" />
          {L("Work", "معالجة")}
        </Button>
      )}
      {open && <ExceptionDialog row={row} onClose={() => setOpen(false)} onDone={refresh} />}
    </>
  );
}

function ExceptionDialog({ row, onClose, onDone }: { row: Row; onClose: () => void; onDone: () => void }) {
  const { L } = useControl();
  const staff = useQuery({ queryKey: ["control", "staff-dir"], queryFn: () => capi<{ id: string; email: string }[]>("/staff/directory/") });
  const [assignee, setAssignee] = useState<string>("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const status = String(row.status ?? "");
  const act = async (action: string, extra: Record<string, unknown> = {}) => {
    setBusy(action);
    try {
      await capi(`/exceptions/${row._id}/action/`, { body: { action, note, ...extra } });
      toast.success(L("Saved — recorded in the audit trail.", "تم الحفظ — وسُجّل في سجل التدقيق."));
      onDone();
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {String(row.ref ?? L("Exception", "استثناء"))} {status && <StatusBadge value={status} />}
          </DialogTitle>
          <DialogDescription>{String(row.subject ?? row.kind ?? "")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div>
            <div className="mb-1 text-xs font-medium text-cc-mist-600">{L("Owner", "المسؤول")}</div>
            <div className="flex gap-2">
              <Select value={assignee} onValueChange={setAssignee}>
                <SelectTrigger className="h-9 flex-1 text-sm">
                  <SelectValue placeholder={row.assignee ? String(row.assignee) : L("Choose a staff member", "اختر موظفاً")} />
                </SelectTrigger>
                <SelectContent>
                  {(staff.data ?? []).map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.email}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button variant="outline" disabled={!assignee || !!busy} onClick={() => act("assign", { assignee_id: assignee })}>
                {L("Assign", "إسناد")}
              </Button>
            </div>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-cc-mist-600">{L("Action taken / result", "الإجراء المتخذ / النتيجة")}</div>
            <Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder={L("What was done and what came of it…", "ما الذي تم وما نتيجته…")} />
          </div>
        </div>
        <DialogFooter className="flex-wrap gap-2 sm:justify-between">
          <div className="flex gap-2">
            {(status === "resolved" || status === "dismissed") && (
              <Button variant="outline" disabled={!!busy} onClick={() => act("reopen")}>
                {L("Reopen", "إعادة فتح")}
              </Button>
            )}
            {status === "open" && (
              <Button variant="outline" disabled={!!busy} onClick={() => act("start")}>
                {L("Start working", "بدء المعالجة")}
              </Button>
            )}
            <Button variant="outline" disabled={!note.trim() || !!busy} onClick={() => act("note")}>
              {L("Add note", "إضافة ملاحظة")}
            </Button>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" className="text-cc-mist-600" disabled={note.trim().length < 5 || !!busy} onClick={() => act("dismiss")}>
              {L("Dismiss", "استبعاد")}
            </Button>
            <Button className="bg-cc-green-600 hover:bg-cc-green-700" disabled={note.trim().length < 5 || !!busy} onClick={() => act("resolve")}>
              {busy === "resolve" && <Loader2 className="me-1 h-4 w-4 animate-spin" />}
              {L("Resolve", "حلّ")}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Work a support request: its owner, the transaction it is about, its status (M12-C3). */
export function TicketActions({ row, refresh, hero }: { row: Row; refresh: () => void; hero?: boolean }) {
  const { L, can } = useControl();
  const [open, setOpen] = useState(false);
  if (!can("edit", "full")) return null;
  return (
    <>
      {hero ? (
        <Btn variant="accent" onClick={() => setOpen(true)}>
          <Wrench className="h-4 w-4" />
          {L("Work this request", "معالجة الطلب")}
        </Btn>
      ) : (
        <Button size="sm" variant="outline" className="h-7 gap-1 px-2 text-xs" onClick={() => setOpen(true)}>
          <Wrench className="h-3 w-3" />
          {L("Work", "معالجة")}
        </Button>
      )}
      {open && <TicketDialog row={row} onClose={() => setOpen(false)} onDone={refresh} />}
    </>
  );
}

const TICKET_STATUSES: [string, string, string][] = [
  ["open", "Open", "مفتوح"],
  ["pending", "Pending", "معلق"],
  ["resolved", "Resolved", "تم الحل"],
];

function TicketDialog({ row, onClose, onDone }: { row: Row; onClose: () => void; onDone: () => void }) {
  const { L } = useControl();
  const staff = useQuery({ queryKey: ["control", "staff-dir"], queryFn: () => capi<{ id: string; email: string }[]>("/staff/directory/") });
  const [assignee, setAssignee] = useState("");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState("");
  const status = String(row.status ?? "");
  const linked = row.linked ? String(row.linked) : "";
  const act = async (action: string, extra: Record<string, unknown> = {}) => {
    setBusy(action);
    try {
      await capi(`/tickets/${row._id}/action/`, { body: { action, ...extra } });
      toast.success(L("Saved — recorded in the audit trail.", "تم الحفظ — وسُجّل في سجل التدقيق."));
      onDone();
      onClose();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy("");
    }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            {String(row.reference ?? row.ref ?? L("Request", "طلب"))} {status && <StatusBadge value={status} />}
          </DialogTitle>
          <DialogDescription>{String(row.subject ?? "")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div>
            <div className="mb-1 text-xs font-medium text-cc-mist-600">{L("Owner", "المسؤول")}</div>
            <div className="flex gap-2">
              <Select value={assignee} onValueChange={setAssignee}>
                <SelectTrigger className="h-9 flex-1 text-sm">
                  <SelectValue placeholder={row.assignee ? String(row.assignee) : L("Choose a staff member", "اختر موظفاً")} />
                </SelectTrigger>
                <SelectContent>
                  {(staff.data ?? []).map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.email}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button variant="outline" disabled={!assignee || !!busy} onClick={() => act("assign", { assignee_id: assignee })}>
                {L("Assign", "إسناد")}
              </Button>
              {row.assignee && (
                <Button variant="outline" className="text-cc-mist-600" disabled={!!busy} onClick={() => act("assign", { assignee_id: "" })}>
                  {L("Remove", "إزالة")}
                </Button>
              )}
            </div>
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-cc-mist-600">
              {L("Linked transaction", "المعاملة المرتبطة")}
              {linked && <span className="ms-2 font-mono text-cc-ink-900" dir="ltr">{linked}</span>}
            </div>
            <div className="flex gap-2">
              <Input
                value={ref}
                onChange={(e) => setRef(e.target.value)}
                dir="ltr"
                className="h-9 flex-1 font-mono text-sm"
                placeholder={L("Its reference, e.g. INV-… / PAY-… / WDR-…", "مرجعها، مثل INV-… / PAY-… / WDR-…")}
              />
              <Button variant="outline" disabled={!ref.trim() || !!busy} onClick={() => act("link", { ref: ref.trim() })}>
                {L("Link", "ربط")}
              </Button>
              {linked && (
                <Button variant="outline" className="text-cc-mist-600" disabled={!!busy} onClick={() => act("unlink")}>
                  {L("Unlink", "فك الربط")}
                </Button>
              )}
            </div>
          </div>
        </div>
        <DialogFooter className="flex-wrap gap-2 sm:justify-end">
          {TICKET_STATUSES.filter(([v]) => v !== status).map(([v, en, ar]) => (
            <Button
              key={v}
              variant={v === "resolved" ? "default" : "outline"}
              className={v === "resolved" ? "bg-cc-green-600 hover:bg-cc-green-700" : undefined}
              disabled={!!busy}
              onClick={() => act("status", { status: v })}
            >
              {busy === "status" && <Loader2 className="me-1 h-4 w-4 animate-spin" />}
              {L(`Mark ${en.toLowerCase()}`, `تحويل إلى: ${ar}`)}
            </Button>
          ))}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
