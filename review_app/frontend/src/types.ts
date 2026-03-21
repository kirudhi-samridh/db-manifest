export interface ColumnMeta {
  name: string
  data_type: string
  is_nullable: boolean
  is_primary_key: boolean
  is_unique: boolean
  confidence: 'HIGH' | 'MEDIUM' | 'LOW'
  aggregatable: string[]
  groupable: boolean
  filterable: boolean
  is_time_dimension: boolean
  time_grains: string[]
  likely_enum: boolean
  enum_values: Record<string, string>
  is_foreign_key: boolean
  joins_to_table?: string
  joins_to_column?: string
  skip: boolean
  skip_reason?: string
  exclude: boolean
  exclude_reason?: string
  never_aggregate: boolean
  value_range?: { min: unknown; max: unknown; avg: unknown }
  human_label?: string
  business_description?: string
  aliases: string[]
  review_flags: string[]
}

export interface MetricDefinition {
  name: string
  human_terms: string[]
  formula: string
  requires_tables: string[]
  description?: string
  review_flag?: string
  // user-defined
  group_by?: string[]          // columns in GROUP BY (e.g. employee_id, region)
  filter_dimensions?: string[] // optional WHERE parameters (e.g. date_range, status)
}

export interface MandatoryFilter {
  column: string
  reason: string
  always_apply: boolean        // true = auto-inject in every query
}

export interface JoinPath {
  from_table: string
  from_column: string
  to_table: string
  to_column: string
}

export interface TableMeta {
  name: string
  schema: string
  row_count?: number
  business_purpose?: string
  typical_questions: string[]
  claude_notes?: string
  columns: ColumnMeta[]
  join_paths: JoinPath[]
  metrics: MetricDefinition[]
  mandatory_filters: MandatoryFilter[]  // user-defined mandatory WHERE filters
  review_flags: string[]
  _reviewed?: boolean        // UI tracking field
  _reviewed_date?: string    // ISO timestamp set when marked reviewed
}

export interface Manifest {
  db_type: string
  db_name: string
  schema: string
  generated_at: string
  review_status: string
  tables: TableMeta[]
  review_summary: Record<string, unknown>
}

export interface RunInfo {
  id: string
  generated_at: string
  db_name: string
  db_type: string
  tables_total: number
  tables_reviewed: number
  review_status: string
}
