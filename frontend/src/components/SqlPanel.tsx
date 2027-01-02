import type { EditorView } from '@codemirror/view'
import { lazy, Suspense, useRef } from 'react'
import { count } from '../format'
import type { Dataset } from '../types'
import { ResultChart, ResultTable } from './ResultView'
import { quoteName } from './useSql'
import type { Sql } from './useSql'

// The editor is large, so it loads only when this view is opened
const SqlEditor = lazy(() => import('./SqlEditor'))
const KINDS = { number: 'number', date: 'date', text: 'text' }

export default function SqlPanel({ dataset, sql }: { dataset: Dataset; sql: Sql }) {
  const editor = useRef<EditorView | null>(null)
  const { result, busy, error } = sql

  function insert(name: string) {
    const view = editor.current
    if (!view) return
    const { from } = view.state.selection.main
    const before = view.state.sliceDoc(Math.max(0, from - 1), from)
    // Two names clicked one after the other must not become one word
    const space = /[\w"]/.test(before) ? ' ' : ''
    view.dispatch(view.state.replaceSelection(space + quoteName(name)))
    view.focus()
  }

  return (
    <aside className="sql-panel" id="sql-panel" aria-labelledby="sql-title">
      <section>
        <h2 id="sql-title">Query with SQL</h2>
        <p className="quiet">
          Your table is <code>uploaded_data</code>. Click a column to add it to your query. Nothing
          you run here can change your data.
        </p>
        <div className="sql-columns">
          {dataset.columns.map((column) => (
            <button key={column.name} title={column.label} onClick={() => insert(column.name)}>
              {column.name} <span>{KINDS[column.kind]}</span>
            </button>
          ))}
        </div>
      </section>

      <section aria-label="Query">
        <Suspense fallback={<div className="sql-editor" />}>
          <SqlEditor
            text={sql.text}
            columns={dataset.columns}
            editorRef={editor}
            onChange={sql.change}
            onRun={sql.run}
          />
        </Suspense>
        <div className="row">
          {busy === 'run' ? (
            <button onClick={sql.stop}>Stop</button>
          ) : (
            <button
              className="primary"
              disabled={busy !== null || !sql.text.trim()}
              onClick={sql.run}
            >
              Run query
            </button>
          )}
          <span className="quiet sql-keys">or press Ctrl + Enter</span>
        </div>
      </section>

      {busy && (
        <p className="waiting" role="status">
          {busy === 'run' ? 'Running your query' : 'Preparing your file'}
        </p>
      )}
      {error && (
        <pre className="problem sql-error" role="alert">
          {error}
        </pre>
      )}

      {result && busy !== 'run' && (
        <section aria-label="Result">
          <p role="status">
            <strong>
              {result.truncated
                ? `The first ${count(result.rows.length, 'row')}`
                : count(result.rows.length, 'row')}
            </strong>{' '}
            in {result.seconds} seconds
          </p>
          {result.version !== dataset.version && (
            <p className="out-of-date">
              The data was changed after this result.
              <button className="link" disabled={busy !== null} onClick={sql.run}>
                Run again
              </button>
            </p>
          )}
          <ResultTable
            key={`${result.sql}-${result.seconds}`}
            result={result}
            onDownload={sql.download}
          />
          <ResultChart result={result} />
        </section>
      )}
    </aside>
  )
}
