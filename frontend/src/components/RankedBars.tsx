import { formatCell, formatNumber } from '../format'
import type { Result } from '../types'

const MAX_BARS = 15

/** A ranking as rows of name, bar and value, so long names stay readable. */
export default function RankedBars({ result }: { result: Result }) {
  const { label, value } = result.chart!
  const labelColumn = result.columns.find((column) => column.name === label)
  const unit = result.columns.find((column) => column.name === value)?.unit
  const rows = result.rows.slice(0, MAX_BARS)
  const values = rows.map((row) => (typeof row[value] === 'number' ? (row[value] as number) : 0))
  const low = Math.min(0, ...values)
  const range = Math.max(0, ...values) - low || 1
  const zero = (-low / range) * 100

  return (
    <>
      <ol className="ranked">
        {rows.map((row, index) => {
          const name = row[label] === null ? 'Not given' : formatCell(row[label], labelColumn)
          const width = (Math.abs(values[index]) / range) * 100
          return (
            <li key={index}>
              <span className="ranked-name" title={name}>
                {name}
              </span>
              <span className="ranked-track" aria-hidden="true">
                <i
                  className={values[index] < 0 ? 'negative' : undefined}
                  style={{
                    width: `${width}%`,
                    left: `${values[index] < 0 ? zero - width : zero}%`,
                  }}
                />
              </span>
              <span className="ranked-value">
                {typeof row[value] === 'number' ? formatNumber(row[value], unit) : 'No data'}
              </span>
            </li>
          )
        })}
      </ol>
      {result.rows.length > MAX_BARS && (
        <p className="quiet">
          The chart shows the first {MAX_BARS}. The table has all {result.rows.length}.
        </p>
      )}
    </>
  )
}
