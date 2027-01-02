import { lazy, Suspense, useState } from 'react'
import { formatCell, saveFile } from '../format'
import type { Result } from '../types'
import RankedBars from './RankedBars'

// The chart library is large, so it loads only when a chart is shown
const Charts = lazy(() => import('./Charts'))

export function ResultChart({ result }: { result: Result }) {
  if (!result.chart) return null
  if (result.chart.type === 'bar') return <RankedBars result={result} />

  return (
    <Suspense fallback={<div className="chart chart-loading" />}>
      <Charts result={result} />
    </Suspense>
  )
}

export function ResultTable({
  result,
  limit = 10,
  onDownload,
}: {
  result: Result
  limit?: number
  /** Replaces the download of only the rows on the page. */
  onDownload?: () => void
}) {
  const [all, setAll] = useState(false)
  const rows = all ? result.rows : result.rows.slice(0, limit)

  if (!result.rows.length) return <p className="quiet">The query found no rows.</p>

  return (
    <>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Result table">
        <table>
          <thead>
            <tr>
              {result.columns.map((column) => (
                <th key={column.name} className={column.kind === 'number' ? 'number' : undefined}>
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {result.columns.map((column) => (
                  <td key={column.name} className={column.kind === 'number' ? 'number' : undefined}>
                    {formatCell(row[column.name], column)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="table-actions">
        {result.rows.length > limit && (
          <button className="link" onClick={() => setAll(!all)}>
            {all ? `Show the first ${limit}` : `Show all ${result.rows.length} rows`}
          </button>
        )}
        <button className="link" onClick={onDownload ?? (() => downloadCsv(result))}>
          {onDownload ? 'Download all rows (CSV)' : 'Download table'}
        </button>
      </div>
      {result.truncated && (
        <p className="quiet">
          The result has more rows. Only the first {result.rows.length} are shown here.
        </p>
      )}
    </>
  )
}

function downloadCsv(result: Result) {
  const cell = (value: unknown) => {
    let text = value === null || value === undefined ? '' : String(value)
    // Excel would run a text cell that starts with one of these as a formula
    if (typeof value === 'string' && /^[=+\-@\t]/.test(text)) text = `'${text}`
    return `"${text.replaceAll('"', '""')}"`
  }
  const lines = [
    result.columns.map((column) => cell(column.label)).join(','),
    ...result.rows.map((row) => result.columns.map((column) => cell(row[column.name])).join(',')),
  ]
  // The first character tells Excel that the file is UTF-8
  const content = ['\ufeff' + lines.join('\r\n')]
  saveFile(new Blob(content, { type: 'text/csv;charset=utf-8' }), 'result.csv')
}

/** The part that lets a user check a number: the table and the query behind it. */
export function Working({
  results,
  note,
  withTable = true,
}: {
  results: Result[]
  note?: string | null
  withTable?: boolean
}) {
  const [copied, setCopied] = useState(false)
  const sql = results.map((result) => result.sql.trim()).join('\n\n')

  async function copy() {
    try {
      await navigator.clipboard.writeText(sql)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      setCopied(false)
    }
  }

  return (
    <details className="working">
      <summary>Show working</summary>
      <div className="working-body">
        {note && <p>{note}</p>}
        {withTable && <ResultTable result={results[results.length - 1]} />}
        <div className="sql">
          <div className="sql-head">
            <span>
              {results.length > 1 ? 'Queries that were run' : 'Query that was run'}
            </span>
            <button className="link" onClick={copy}>
              {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
          <pre tabIndex={0}>
            <code>{sql}</code>
          </pre>
        </div>
      </div>
    </details>
  )
}
