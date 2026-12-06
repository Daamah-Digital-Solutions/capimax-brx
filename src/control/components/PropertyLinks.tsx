import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2, Loader2, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { capi, errorMessage } from "../api";
import { useControl } from "../ControlContext";
import type { QueryResult } from "../types";

interface Links {
  property: { id: string; slug: string; name: string };
  project: string | null;
  developer_account: string | null;
  owners: { id: string; owner: string; owner_name: string; share_percent: string; role: string; since: string | null }[];
}

export function useParties(dataset: "developers" | "owners") {
  return useQuery({
    queryKey: ["control", "parties", dataset],
    queryFn: () => capi<QueryResult>(`/datasets/${dataset}/query/`, { body: { page_size: 500, include_test: true } }),
    staleTime: 60_000,
  });
}

export function partyName(r: Record<string, unknown>) {
  return String(r.company ?? r.name ?? r.company_name ?? r.contact ?? r.email ?? r.ref ?? r._id);
}

/** DF-02: link a property to its project, developer account and actual owners (shares ≤ 100 %). */
export function PropertyLinksPanel({ slug }: { slug: string }) {
  const { L, can } = useControl();
  const qc = useQueryClient();
  const editable = can("edit", "full");
  const links = useQuery({ queryKey: ["control", "links", slug], queryFn: () => capi<Links>(`/property-links/${slug}/`) });
  const projects = useQuery({ queryKey: ["control", "projects"], queryFn: () => capi<{ id: string; name: string; name_ar?: string }[]>("/projects/") });
  const devs = useParties("developers");
  const owners = useParties("owners");
  const [owner, setOwner] = useState("");
  const [share, setShare] = useState("100");
  const [busy, setBusy] = useState(false);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["control", "links", slug] });
    qc.invalidateQueries({ queryKey: ["control", "profile"] });
  };
  const patch = async (body: Record<string, unknown>) => {
    setBusy(true);
    try {
      await capi(`/property-links/${slug}/`, { method: "PATCH", body });
      toast.success(L("Linked — recorded in the audit trail.", "تم الربط — وسُجّل في سجل التدقيق."));
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const addOwner = async () => {
    setBusy(true);
    try {
      await capi(`/property-links/${slug}/owners/`, { body: { owner, share_percent: share } });
      setOwner("");
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const removeOwner = async (id: string) => {
    try {
      await capi(`/property-links/${slug}/owners/?link=${id}`, { method: "DELETE" });
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const d = links.data;
  if (!d) return null;
  const total = d.owners.reduce((a, o) => a + Number(o.share_percent || 0), 0);
  return (
    <section className="mt-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
        <Link2 className="h-3.5 w-3.5" />
        {L("Project, developer & owners", "المشروع والمطور والملاك")}
        {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      </h2>
      <div className="grid gap-4 md:grid-cols-3">
        <div>
          <div className="mb-1 text-[11px] text-slate-400">{L("Project", "المشروع")}</div>
          <Select disabled={!editable || busy} value={d.project ?? "__none"} onValueChange={(v) => patch({ project: v === "__none" ? null : v })}>
            <SelectTrigger className="h-9 text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__none">{L("— Not linked —", "— غير مربوط —")}</SelectItem>
              {(projects.data ?? []).map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {L(p.name, p.name_ar || p.name)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <div className="mb-1 text-[11px] text-slate-400">{L("Developer account", "حساب المطور")}</div>
          <Select disabled={!editable || busy} value={d.developer_account ?? "__none"} onValueChange={(v) => patch({ developer_account: v === "__none" ? null : v })}>
            <SelectTrigger className="h-9 text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__none">{L("— Not linked —", "— غير مربوط —")}</SelectItem>
              {(devs.data?.rows ?? []).map((r) => (
                <SelectItem key={r._id} value={r._id}>
                  {partyName(r)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div>
          <div className="mb-1 flex justify-between text-[11px] text-slate-400">
            <span>{L("Owners", "الملاك")}</span>
            <span className={total > 100 ? "text-rose-600" : ""}>{total}% / 100%</span>
          </div>
          <ul className="space-y-1">
            {d.owners.map((o) => (
              <li key={o.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-2 py-1 text-sm">
                <span className="truncate">{o.owner_name}</span>
                <span className="flex items-center gap-2">
                  <span className="tabular-nums text-slate-500">{Number(o.share_percent)}%</span>
                  {editable && (
                    <button className="text-slate-300 hover:text-rose-600" onClick={() => removeOwner(o.id)} title={L("Remove", "إزالة")}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </span>
              </li>
            ))}
            {!d.owners.length && <li className="text-xs text-slate-400">{L("No owner linked yet.", "لم يُربط مالك بعد.")}</li>}
          </ul>
          {editable && (
            <div className="mt-2 flex gap-1">
              <Select value={owner} onValueChange={setOwner}>
                <SelectTrigger className="h-8 flex-1 text-xs">
                  <SelectValue placeholder={L("Owner account", "حساب المالك")} />
                </SelectTrigger>
                <SelectContent>
                  {(owners.data?.rows ?? []).map((r) => (
                    <SelectItem key={r._id} value={r._id}>
                      {partyName(r)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Input className="h-8 w-16 text-xs" type="number" min={1} max={100} value={share} onChange={(e) => setShare(e.target.value)} />
              <Button size="sm" className="h-8" disabled={!owner || busy} onClick={addOwner}>
                {L("Add", "إضافة")}
              </Button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
