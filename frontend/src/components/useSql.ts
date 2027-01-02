import { useEffect, useRef, useState } from 'react'
import { ApiError, downloadSql, runSql } from '../api'
import { saveFile } from '../format'
import type { Dataset, SqlResult } from '../types'

const storageKey = (id: string) => `sql-${id}`

/** A first query that works for every file and shows a chart when it can. */
function firstQuery({ columns }: Dataset) {
  const group = columns.find((column) => column.role === 'category')
  if (!group) return 'SELECT *\nFROM uploaded_data\nLIMIT 10'
  const name = quoteName(group.name)
  return `SELECT ${name}, count(*) AS row_count\nFROM uploaded_data\nGROUP BY ${name}\nORDER BY row_count DESC`
}

/** Simple names are easier to read without quotes. */
export const quoteName = (name: string) =>
  /^[a-z_][a-z0-9_]*$/.test(name) ? name : `"${name.replaceAll('"', '""')}"`

function load(dataset: Dataset) {
  try {
    return sessionStorage.getItem(storageKey(dataset.id)) ?? firstQuery(dataset)
  } catch {
    return firstQuery(dataset)
  }
}

/** Keeps the query and its result while the user visits another view. */
export function useSql(dataset: Dataset, onClose: (message?: string) => void) {
  const { id } = dataset
  const [text, setText] = useState(() => load(dataset))
  const [result, setResult] = useState<SqlResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<'run' | 'download' | null>(null)
  const control = useRef<AbortController | null>(null)

  useEffect(() => () => control.current?.abort(), [])

  function change(next: string) {
    setText(next)
    try {
      sessionStorage.setItem(storageKey(id), next)
    } catch {
      // The browser storage is full or turned off. The editor still works.
    }
  }

  function fail(problem: unknown) {
    if (problem instanceof ApiError && problem.status === 404) return onClose(problem.message)
    setError((problem as Error).message)
  }

  async function run() {
    if (busy) return
    const current = new AbortController()
    control.current = current
    setBusy('run')
    setError(null)

    try {
      setResult(await runSql(id, text, current.signal))
    } catch (problem) {
      // An old table below an error would look like the answer to the new query
      setResult(null)
      if (current.signal.aborted) setError('You stopped this query.')
      else fail(problem)
    } finally {
      setBusy(null)
    }
  }

  /** Downloads the query of the table on the page, also if the text was edited since. */
  async function download() {
    if (busy || !result) return
    setBusy('download')
    setError(null)

    try {
      saveFile(await downloadSql(id, result.sql), 'query result.csv')
    } catch (problem) {
      fail(problem)
    } finally {
      setBusy(null)
    }
  }

  return {
    text,
    result,
    error,
    busy,
    change,
    run,
    download,
    stop: () => control.current?.abort(),
    forget: () => sessionStorage.removeItem(storageKey(id)),
  }
}

export type Sql = ReturnType<typeof useSql>
