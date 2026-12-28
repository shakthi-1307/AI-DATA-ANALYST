import { useEffect, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import { getDatasets, openSample, uploadFile } from '../api'
import { count } from '../format'
import type { Dataset, DatasetSummary, Health } from '../types'

const SAMPLES = [
  { name: 'sales', label: 'Store sales' },
  { name: 'employees', label: 'Employees' },
  { name: 'marketing', label: 'Marketing campaigns' },
]
const COLUMNS = ['A', 'B', 'C', 'D', 'E', 'F']

interface Props {
  health: Health | null
  message: string | null
  onOpen: (dataset: Dataset, file: File | null) => void
  onOpenRecent: (id: string) => void
}

export default function Landing({ health, message, onOpen, onOpenRecent }: Props) {
  const input = useRef<HTMLInputElement>(null)
  const [reading, setReading] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [recent, setRecent] = useState<DatasetSummary[]>([])
  const limit = health?.max_file_mb ?? 20

  useEffect(() => {
    getDatasets().then(setRecent, () => setRecent([]))
  }, [])

  async function open(name: string, load: () => Promise<Dataset>, file: File | null) {
    if (reading) return
    setReading(name)
    setError(null)

    try {
      onOpen(await load(), file)
    } catch (problem) {
      setError((problem as Error).message)
      setReading(null)
    }
  }

  function choose(files: FileList | null) {
    const file = files?.[0]
    if (!file) return

    if (!/\.(csv|tsv|txt|xlsx|xlsm)$/i.test(file.name)) {
      setError(
        /\.xls$/i.test(file.name)
          ? 'This is an old Excel format. Save it as .xlsx or .csv and upload it again.'
          : 'Upload a .csv, .tsv or .xlsx file.',
      )
    } else if (file.size > limit * 1024 * 1024) {
      setError(`This file is larger than ${limit} MB.`)
    } else {
      open(file.name, () => uploadFile(file), file)
    }

    // Allow the same file to be chosen again after a fix
    if (input.current) input.current.value = ''
  }

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    choose(event.dataTransfer.files)
  }

  return (
    <main className="landing">
      <div className="landing-intro">
        <h1>
          <span>Ask your spreadsheet.</span> <span>Check every answer.</span>
        </h1>
        <p>
          Upload a CSV or Excel file to get an overview, answers in plain language, and ideas to
          try. Each number comes with the query that produced it.
        </p>
      </div>

      <div
        className={`pad${dragging ? ' pad-over' : ''}${reading ? ' pad-busy' : ''}`}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false)
        }}
        onDrop={drop}
      >
        <div className="pad-columns" aria-hidden="true">
          <span />
          {COLUMNS.map((letter) => (
            <span key={letter}>{letter}</span>
          ))}
        </div>
        <div className="pad-body">
          <div className="pad-numbers" aria-hidden="true">
            {[1, 2, 3, 4, 5, 6, 7].map((number) => (
              <span key={number}>{number}</span>
            ))}
          </div>
          <div className="pad-sheet">
            {reading ? (
              <div className="pad-message" role="status">
                <strong>Reading {reading}</strong>
                <span>Finding the columns, dates and totals.</span>
              </div>
            ) : (
              <div className="pad-message">
                <strong>{dragging ? 'Drop it here' : 'Drop a file on the sheet'}</strong>
                <button className="primary" onClick={() => input.current?.click()}>
                  Choose a file
                </button>
                <span>CSV or Excel, up to {limit} MB</span>
              </div>
            )}
          </div>
        </div>
        <input
          ref={input}
          type="file"
          accept=".csv,.tsv,.txt,.xlsx,.xlsm"
          hidden
          onChange={(event) => choose(event.target.files)}
        />
      </div>

      {(error ?? message) && (
        <p className="problem" role="alert">
          {error ?? message}
        </p>
      )}

      <div className="landing-more">
        <section>
          <h2>Try it with a sample</h2>
          <div className="row">
            {SAMPLES.map((sample) => (
              <button
                key={sample.name}
                disabled={reading !== null}
                onClick={() => open(sample.label, () => openSample(sample.name), null)}
              >
                {sample.label}
              </button>
            ))}
          </div>
        </section>

        {recent.length > 0 && (
          <section>
            <h2>Your recent files</h2>
            <ul className="recent">
              {recent.slice(0, 5).map((item) => (
                <li key={item.id}>
                  <button className="link" onClick={() => onOpenRecent(item.id)}>
                    {item.filename}
                  </button>
                  <span>{count(item.row_count, 'row')}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section>
          <h2>What happens to your file</h2>
          <p>
            Only this browser can open it, and it is deleted after{' '}
            {health?.keep_files_hours ?? 24} hours. When you ask a question or look for ideas, the
            column names, common values and query results go to Groq, the AI service that writes the
            answer. Leave out anything you may not share.
          </p>
        </section>
      </div>
    </main>
  )
}
