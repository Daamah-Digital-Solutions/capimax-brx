export type Level = "full" | "view" | "masked" | "none";
export type Capability = "numbers" | "personal" | "id_documents" | "bank" | "edit" | "approve" | "export";

export interface Me {
  user: { id: string; email: string; name: string };
  grant: {
    role: string; role_name_en: string; role_name_ar: string; permissions: Record<Capability, Level>;
    /** The four registers (fees, assets, expenses, rights): the actions the role may take in each. */
    registers?: Record<string, string[]>;
  };
  capabilities: Capability[];
  modules: { code: string; en: string; ar: string }[];
  maker_checker: boolean;
  explorer: string;
  /** English / Arabic for stored values a column has no labels for (statuses, methods, kinds). */
  labels?: Record<string, [string, string]>;
  /** M15-C3: English / Arabic names of the fields an audit diff or access detail names. */
  field_labels?: Record<string, [string, string]>;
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
  /** false when the list has no test records to leave out (the "Test data" switch is hidden) */
  has_test?: boolean;
  searchable: boolean;
}

export type Row = Record<string, unknown> & {
  _id: string;
  /** The record the row opens when it is not the row itself (several rows of one person or report). */
  _open?: string | null;
  _links?: Record<string, { entity: string; id: string }>;
  /** currency of an amount that is not in USD (by column key) */
  _ccy?: Record<string, string>;
  /** a count that opens the records it counts (by column key) */
  _drills?: Record<string, Drill>;
};

export interface QueryResult {
  total: number;
  page: number;
  page_size: number;
  rows: Row[];
  totals: Record<string, string | number | null>;
  columns: string[];
  /** The drill-down pins the list is narrowed to, in words ("Bought units in Marina Bay"). */
  pins?: { key: string; en: string; ar: string; value_en: string; value_ar: string }[];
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
  numerator_unit?: string;
  denominator_unit?: string;
  compare?: { period: Period; value: string | number | null; change_pct?: string | null } | null;
  note_en?: string;
  note_ar?: string;
  /** A second figure shown under the KPI (e.g. how many records the amount covers). */
  extra?: { value: string | number | null; unit: string; en?: string; ar?: string } | null;
  /** The parts a KPI adds up (e.g. investor wallets + provider balances). */
  parts?: { en: string; ar: string; value: string | number | null; drill?: Drill | null }[];
  /** Datasets that cannot take the chosen scope — the figure is then unavailable. */
  scope_not_applied?: string[];
  /** Why the figure is unavailable for this period (M14-C3: unavailable is never zero). */
  unavailable_en?: string;
  unavailable_ar?: string;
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
  /** Per-series records when the series come from different sources (e.g. upfront vs installments). */
  series_drill?: Record<string, Drill | null>;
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
  /** Bars stacked by series (e.g. revenue by month, one segment per source). */
  stacked?: boolean;
  series_drill?: Record<string, Drill | null>;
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
