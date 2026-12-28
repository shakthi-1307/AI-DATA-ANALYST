export type Cell = string | number | boolean | null
export type Row = Record<string, Cell>

export interface ResultColumn {
  name: string
  label: string
  kind: 'number' | 'date' | 'text'
  unit: string | null
}

export interface ChartSpec {
  type: 'bar' | 'line' | 'histogram' | 'grouped'
  label: string
  value: string
  series: string | null
  grain?: string
  step?: number
  label_unit?: string | null
}

/** A query result with everything needed to show and check it. */
export interface Result {
  columns: ResultColumn[]
  rows: Row[]
  truncated: boolean
  sql: string
  chart: ChartSpec | null
}

export interface OverviewChart extends Result {
  id: string
  title: string
  takeaway: string | null
  note: string | null
}

export interface Kpi {
  label: string
  value: number
  unit: string | null
  note: string | null
  sql: string
}

export interface Column {
  name: string
  label: string
  unit: string | null
  type: string
  kind: 'number' | 'date' | 'text'
  role: 'measure' | 'category' | 'date' | 'year' | 'id' | 'text'
  missing: number
  distinct: number
  min: Cell
  max: Cell
  mean: number | null
  top: { value: Cell; count: number }[]
}

export interface Idea {
  title: string
  finding: string
  suggestion: string
  check: string
  evidence: Result & { question: string }
}

export interface Ideas {
  summary: string
  ideas: Idea[]
  dropped: number
  goal: string
}

export interface Dataset {
  id: string
  filename: string
  created_at: number
  expires_at: number
  row_count: number
  columns: Column[]
  notes: string[]
  sheets: string[]
  sheet: string | null
  overview: { kpis: Kpi[]; charts: OverviewChart[]; questions: string[] }
  ideas: Ideas | null
}

export interface DatasetSummary {
  id: string
  filename: string
  row_count: number
  created_at: number
}

export interface Answer {
  question: string
  answer: string
  status: 'ok' | 'failed'
  results: Result[]
  retry_count: number
  check: { matched: number; unmatched: string[]; wrong: string[] } | null
}

export interface Turn {
  id: string
  question: string
  answer: Answer | null
  error: string | null
}

export interface Health {
  ai_ready: boolean
  max_file_mb: number
  keep_files_hours: number
}

export const TABS = ['overview', 'ask', 'ideas', 'data'] as const
export type Tab = (typeof TABS)[number]
