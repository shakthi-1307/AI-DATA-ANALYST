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

/** The result of a query that the user wrote. */
export interface SqlResult extends Result {
  seconds: number
  version: string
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
  formula: string | null
}

export type MissingAction =
  | 'median'
  | 'mean'
  | 'zero'
  | 'unknown'
  | 'common'
  | 'value'
  | 'remove'
  | 'drop'

export interface SpellingGroup {
  kind: 'case' | 'known' | 'typo'
  to: string
  values: { value: string; count: number }[]
}

interface ProblemBase {
  id: string
  title: string
  detail: string
  count: number
}

export type SpellingProblem = ProblemBase & {
  type: 'spelling'
  column: string
  groups: SpellingGroup[]
}
export type MissingProblem = ProblemBase & {
  type: 'missing'
  column: string
  label: string
  kind: Column['kind']
  actions: MissingAction[]
}
export type OutlierProblem = ProblemBase & {
  type: 'outliers'
  column: string
  unit: string | null
  examples: number[]
  low: number
  high: number
}
export type Problem =
  | (ProblemBase & { type: 'duplicates' })
  | SpellingProblem
  | MissingProblem
  | OutlierProblem

export type Step =
  | { type: 'duplicates' }
  | { type: 'spelling'; column: string; groups: { to: string; values: string[] }[] }
  | { type: 'missing'; column: string; action: MissingAction; value: string }
  | { type: 'outliers'; column: string; low: number; high: number; action: 'empty' | 'remove' }
  | { type: 'column'; label: string; formula: string }

export interface Preparation {
  version: string
  problems: Problem[]
  steps: { id: string; type: Step['type']; summary: string }[]
}

interface PreviewTable {
  columns: string[]
  units: (string | null)[]
  rows: Cell[][]
}

export interface Preview {
  summary: string
  rows_before: number
  rows_after: number
  removed: PreviewTable | null
  changed: PreviewTable | null
  added: PreviewTable | null
  empty?: number
  numbers: { label: string; unit: string | null; before: number | null; after: number | null }[]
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
  /** Changes with every cleaning step. Empty for the file as it was uploaded. */
  version: string
  problem_count: number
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
  /** The version of the data that was asked. Missing in older conversations. */
  version?: string
}

export interface Health {
  ai_ready: boolean
  max_file_mb: number
  keep_files_hours: number
}

export const TABS = ['overview', 'ask', 'ideas', 'prepare', 'data'] as const
export type Tab = (typeof TABS)[number]
