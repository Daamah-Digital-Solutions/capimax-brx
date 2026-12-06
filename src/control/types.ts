export type Level = "full" | "view" | "masked" | "none";
export type Capability = "numbers" | "personal" | "id_documents" | "bank" | "edit" | "approve" | "export";

export interface Me {
  user: { id: string; email: string; name: string };
  grant: { role: string; role_name_en: string; role_name_ar: string; permissions: Record<Capability, Level> };
  capabilities: Capability[];
  modules: { code: string; en: string; ar: string }[];
  maker_checker: boolean;
  explorer: string;
  /** English / Arabic for stored values a column has no labels for (statuses, methods, kinds). */
  labels?: Record<string, [string, string]>;
}

export interface Period {
  from?: string;
  to?: string;
}

export interface QueryParams {
  columns?: string[];
  filters?: Record<string, unknown>;
  period?: Period;
  pin?: Record<string, unknown>;
  q?: string;
  sort?: string;
  page?: number;
  page_size?: number;
  include_test?: boolean;
  group_by?: string[];
  measures?: { fn: string; column?: string | null; as?: string }[];
  ids?: string[];
  where?: Record<string, unknown>;
  dq?: string;
}

export interface Drill {
  dataset?: string;
  params?: QueryParams;
  entity?: string;
  id?: string;
}

export interface ColumnMeta {
  key: string;
  en: string;
  ar: string;
  type: string;
  sortable: boolean;
  default: boolean;
  agg: string | null;
  link: [string, string] | null;
  masked: boolean;
  category: string;
  choices: Record<string, [string, string]>;
  groupable: boolean;
  description_en: string;
  description_ar: string;
}

export interface FilterMeta {
  key: string;
  en: string;
  ar: string;
  type: string;
  choices: Record<string, [string, string]>;
}

export interface DatasetMeta {
  key: string;
  en: string;
  ar: string;
  module: string;
  entity: string;
  description_en: string;
  description_ar: string;
  columns: ColumnMeta[];
  filters: FilterMeta[];
  default_sort: string;
  has_period: boolean;
  searchable: boolean;
}

export type Row = Record<string, unknown> & { _id: string; _links?: Record<string, { entity: string; id: string }> };

export interface QueryResult {
  total: number;
  page: number;
  page_size: number;
  rows: Row[];
  totals: Record<string, string | number | null>;
  columns: string[];
}

export interface GroupResult {
  groups: Record<string, unknown>[];
  by: string[];
  totals: Record<string, unknown>;
  /** [English, Arabic] for values that read differently per language (a property's name). */
  labels?: Record<string, Record<string, [string, string]>>;
}

export interface Kpi {
  code: string;
  group: string;
  en: string;
  ar: string;
  unit: string;
  value: string | number | null;
  restricted: boolean;
  period: Period;
  mode: string;
  drill: Drill | null;
  computed_at: string;
  numerator?: string | null;
  denominator?: string | null;
  compare?: { period: Period; value: string | number | null; change_pct?: string | null } | null;
  note_en?: string;
  note_ar?: string;
}

export interface KpiDefinition {
  code: string;
  group: string;
  group_en: string;
  group_ar: string;
  en: string;
  ar: string;
  definition_en: string;
  definition_ar: string;
  unit: string;
  source_en: string;
  source_ar: string;
  dataset: string;
  method_en: string;
  method_ar: string;
  refresh_en: string;
  refresh_ar: string;
  mode: string;
}

export interface ChartSeries {
  key: string;
  fn: string;
  column?: string | null;
  unit: string;
  en: string;
  ar: string;
}

export interface ChartRow {
  key: unknown;
  label_en: unknown;
  label_ar: unknown;
  values: Record<string, unknown>;
  share_pct: string | null;
  drill: Drill | null;
}

export interface Chart {
  key: string;
  en: string;
  ar: string;
  kind: "line" | "bar" | "donut" | string;
  dataset?: string;
  by?: string;
  series: ChartSeries[];
  rows: ChartRow[];
  totals?: Record<string, unknown>;
  restricted: boolean;
  drill?: Drill | null;
  note_en?: string;
  note_ar?: string;
}

export interface Job {
  id: string;
  ref: string;
  kind: string;
  status: "queued" | "running" | "done" | "failed" | string;
  title: string;
  progress: number;
  file_name: string;
  row_count: number | null;
  has_file: boolean;
  error: string;
  result: Record<string, unknown> | null;
  params: Record<string, unknown>;
  requested_by: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}
