import { useEffect, useState } from 'react'
import { getRows } from '../api'
import { count, formatCell } from '../format'
import type { Column, Dataset, ResultColumn, Row } from '../types'

const PAGE = 50
const ROLES: Record<Column['role'], string> = {
  measure: 'Number',
  category: 'Group',
  date: 'Date',
  year: 'Year',
  id: 'Code or ID',
  text: 'Text',
}

interface Props {
  dataset: Dataset
  canChangeSheet: boolean
  onChangeSheet: (sheet: string) => void
}

export default function DataTab({ dataset, canChangeSheet, onChangeSheet }: Props) {
  const [rows, setRows] = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    getRows(dataset.id, 0, PAGE)
      .then((found) => current && setRows(found))
      .catch((problem: Error) => current && setError(problem.message))
      .finally(() => current && setLoading(false))
    return () => {
      current = false
    }
  }, [dataset.id])

  async function loadMore() {
    setLoading(true)
    setError(null)
    try {
      const found = await getRows(dataset.id, rows.length, PAGE)
      setRows([...rows, ...found])
    } catch (problem) {
      setError((problem as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="data">
      {dataset.sheets.length > 1 && (
        <p className="sheet-choice">
          <label htmlFor="sheet">Sheet</label>
          <select
            id="sheet"
            value={dataset.sheet ?? ''}
            disabled={!canChangeSheet}
            onChange={(event) => onChangeSheet(event.target.value)}
          >
            {dataset.sheets.map((sheet) => (
              <option key={sheet}>{sheet}</option>
            ))}
          </select>
          {!canChangeSheet && (
            <span className="quiet">Upload the file again to use another sheet.</span>
          )}
        </p>
      )}

      {dataset.notes.length > 0 && (
        <section>
          <h2>What to know about this file</h2>
          <ul className="notes">
            {dataset.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}

      <section>
        <h2>Columns</h2>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Columns">
          <table>
            <thead>
              <tr>
                <th>Column</th>
                <th>Used as</th>
                <th className="number">Missing</th>
                <th className="number">Different values</th>
                <th>Contains</th>
              </tr>
            </thead>
            <tbody>
              {dataset.columns.map((column) => (
                <tr key={column.name}>
                  <td>{column.label}</td>
                  <td>{ROLES[column.role]}</td>
                  <td className="number">{column.missing.toLocaleString('en-US')}</td>
                  <td className="number">{column.distinct.toLocaleString('en-US')}</td>
                  <td className="wrap">{contents(column)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2>Rows</h2>
        <p className="quiet">
          {rows.length.toLocaleString('en-US')} of {count(dataset.row_count, 'row')} shown
        </p>
        {rows.length > 0 && (
          <div className="table-scroll table-tall" tabIndex={0} role="region" aria-label="Rows">
            <table>
              <thead>
                <tr>
                  {dataset.columns.map((column) => (
                    <th key={column.name} className={column.kind === 'number' ? 'number' : undefined}>
                      {column.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row, index) => (
                  <tr key={index}>
                    {dataset.columns.map((column) => (
                      <td
                        key={column.name}
                        className={column.kind === 'number' ? 'number' : undefined}
                      >
                        {formatCell(row[column.name], column as ResultColumn)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {error && (
          <p className="problem" role="alert">
            {error}
          </p>
        )}
        {rows.length < dataset.row_count && (
          <button disabled={loading} onClick={loadMore}>
            {loading ? 'Loading rows' : 'Load more rows'}
          </button>
        )}
      </section>
    </div>
  )
}

function contents(column: Column) {
  const show = (value: Column['min']) => formatCell(value, column as ResultColumn)

  if (column.top.length) {
    const shown = column.top.slice(0, 5).map((item) => String(item.value))
    const more = column.distinct - shown.length
    return shown.join(', ') + (more > 0 ? ` and ${more.toLocaleString('en-US')} more` : '')
  }
  if (column.min !== null) return `${show(column.min)} to ${show(column.max)}`
  return column.distinct ? 'Text' : 'Empty'
}
