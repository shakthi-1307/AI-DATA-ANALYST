import type { Completion, CompletionContext, CompletionResult } from '@codemirror/autocomplete'
import { SQLDialect } from '@codemirror/lang-sql'
import type { Column } from '../types'
import { quoteName } from './useSql'

/** Only the words that are useful in a query that reads one table. */
const KEYWORDS =
  'select from where group by having order limit offset distinct as and or not in is null like ilike ' +
  'between case when then else end asc desc nulls first last with recursive union all intersect ' +
  'except join left right full inner outer cross on using over partition qualify rows range ' +
  'preceding following unbounded current row filter exists exclude replace sample interval true false'
const TYPES = 'integer bigint double decimal varchar date timestamp time boolean'

export const DuckDB = SQLDialect.define({
  keywords: KEYWORDS,
  types: TYPES,
  doubleDollarQuotedStrings: true,
  operatorChars: '*+-%<>!=&|~^/:',
})

const FUNCTIONS: Record<string, string> = {
  count: 'number of rows',
  sum: 'total',
  avg: 'average',
  median: 'middle value',
  min: 'lowest',
  max: 'highest',
  round: 'round(x, 2)',
  abs: 'without minus',
  coalesce: 'first value that is not empty',
  nullif: 'empty if equal',
  upper: 'capital letters',
  lower: 'small letters',
  trim: 'without spaces around',
  length: 'number of letters',
  contains: "contains(text, 'a')",
  concat: 'join text',
  year: 'year of a date',
  month: 'month of a date',
  monthname: 'name of the month',
  dayname: 'name of the weekday',
  date_trunc: "date_trunc('month', date)",
  date_diff: "date_diff('day', from, to)",
  stddev: 'spread',
  corr: 'correlation of two columns',
  quantile_cont: 'quantile_cont(x, 0.9)',
  row_number: 'row_number() over (...)',
  rank: 'rank() over (...)',
  lag: 'value of the row before',
  lead: 'value of the next row',
}

/** Suggests the user's columns first, then the table, functions and keywords. */
export function suggest(columns: Column[]) {
  const options: Completion[] = [
    ...columns.map((column) => ({
      label: column.name,
      detail: column.kind,
      type: 'property',
      boost: 50,
      apply: quoteName(column.name),
    })),
    { label: 'uploaded_data', detail: 'your table', type: 'class', boost: 40 },
    ...Object.entries(FUNCTIONS).map(([label, detail]) => ({
      label,
      detail,
      type: 'function',
      boost: 10,
      apply: `${label}(`,
    })),
    ...`${KEYWORDS} ${TYPES}`
      .toUpperCase()
      .split(' ')
      .map((label) => ({ label, type: 'keyword' })),
  ]

  return (context: CompletionContext): CompletionResult | null => {
    const word = context.matchBefore(/[\p{L}_][\p{L}\p{N}_]*/u)
    if (!word && !context.explicit) return null

    // No suggestions inside text or a comment
    const before = context.state.doc.lineAt(context.pos)
    const line = before.text.slice(0, context.pos - before.from)
    const unquoted = line.replace(/'[^']*'/g, '')
    if (unquoted.includes("'") || unquoted.includes('--')) return null

    return { from: word?.from ?? context.pos, options, validFor: /^[\p{L}\p{N}_]*$/u }
  }
}
