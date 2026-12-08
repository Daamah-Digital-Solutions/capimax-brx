import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Search, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { capi } from "../api";
import { useControl } from "../ControlContext";
import type { QueryResult, Row } from "../types";

/** Find and choose one record of a dataset (investor, deposit, property…) by typing. */
export function RecordPicker({
  dataset,
  columns,
  filters,
  value,
  onChange,
  label,
  placeholder,
}: {
  dataset: string;
  columns: string[];
  filters?: Record<string, unknown>;
  value: Row | null;
  onChange: (r: Row | null) => void;
  label: (r: Row) => string;
  placeholder?: string;
}) {
  const { L } = useControl();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const res = useQuery({
    queryKey: ["control", "picker", dataset, debounced, filters],
    queryFn: () =>
      capi<QueryResult>(`/datasets/${dataset}/query/`, {
        body: { q: debounced || undefined, filters, columns, page_size: 8, include_test: true },
      }),
    enabled: !value,
  });
  if (value) {
    return (
      <div className="flex items-center justify-between rounded-lg border border-cc-green-500/50 bg-cc-green-50 px-3 py-2 text-sm">
        <span className="flex items-center gap-2">
          <Check className="h-4 w-4 text-cc-green-700" />
          {label(value)}
        </span>
        <button className="text-cc-mist-400 hover:text-cc-mist-700" onClick={() => onChange(null)} title={L("Change", "تغيير")}>
          <X className="h-4 w-4" />
        </button>
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-cc-mist-200">
      <div className="relative border-b border-cc-mist-100">
        <Search className="pointer-events-none absolute start-2.5 top-2.5 h-4 w-4 text-cc-mist-400" />
        <Input className="h-9 border-0 ps-8 shadow-none focus-visible:ring-0" value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder ?? L("Type to search…", "اكتب للبحث…")} />
      </div>
      <ul className="max-h-48 overflow-y-auto">
        {(res.data?.rows ?? []).map((r) => (
          <li key={r._id}>
            <button type="button" className={cn("block w-full px-3 py-1.5 text-start text-sm hover:bg-cc-mist-50")} onClick={() => onChange(r)}>
              {label(r)}
            </button>
          </li>
        ))}
        {res.data && res.data.rows.length === 0 && <li className="px-3 py-2 text-xs text-cc-mist-400">{L("No matching records.", "لا توجد سجلات مطابقة.")}</li>}
      </ul>
    </div>
  );
}
