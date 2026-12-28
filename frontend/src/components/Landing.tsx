import { useEffect, useRef, useState } from 'react'
import type { CSSProperties, DragEvent } from 'react'
import { getDatasets, openSample, uploadFile } from '../api'
import { count } from '../format'
import type { Dataset, DatasetSummary, Health, Result } from '../types'
import RankedBars from './RankedBars'

const SAMPLES = [
  { name: 'sales', label: 'Store sales', question: 'Which city sells the most?', color: 'sun' },
  { name: 'employees', label: 'Employees', question: 'Which team are people leaving?', color: 'sky' },
  {
    name: 'marketing',
    label: 'Marketing campaigns',
    question: 'Which channel earns its money back?',
    color: 'pink',
  },
]

/** Real figures from the store sales sample, so that the example can be checked. */
const EXAMPLE: Result = {
  columns: [
    { name: 'city', label: 'City', kind: 'text', unit: null },
    { name: 'total_sales', label: 'Total sales', kind: 'number', unit: '₹' },
  ],
  rows: [
    { city: 'Mumbai', total_sales: 2606036 },
    { city: 'Bangalore', total_sales: 2536597 },
    { city: 'Delhi', total_sales: 1762654 },
    { city: 'Chennai', total_sales: 1742007 },
  ],
  truncated: false,
  sql: '',
  chart: { type: 'bar', label: 'city', value: 'total_sales', series: null },
}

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
    <main
      className={`landing${dragging ? ' over' : ''}${reading ? ' busy' : ''}`}
      onDragOver={(event) => {
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false)
      }}
      onDrop={drop}
    >
      <div className="hero">
        <div className="hero-text">
          <h1>
            <span>Ask your spreadsheet.</span> <span>Check every answer.</span>
          </h1>
          <p>
            Upload a CSV or Excel file. You get an overview, answers in plain language, and ideas
            to try. Each number comes with the query that produced it.
          </p>
          <div className="hero-action">
            {reading ? (
              <span className="waiting" role="status">
                Reading {reading}
              </span>
            ) : (
              <>
                <button className="primary" onClick={() => input.current?.click()}>
                  Choose a file
                </button>
                <span>
                  {dragging ? 'Drop it to start' : `or drop it on this page, up to ${limit} MB`}
                </span>
              </>
            )}
          </div>
          {(error ?? message) && (
            <p className="problem" role="alert">
              {error ?? message}
            </p>
          )}
        </div>
        <SheetArt raised={dragging} />
        <input
          ref={input}
          type="file"
          accept=".csv,.tsv,.txt,.xlsx,.xlsm"
          hidden
          onChange={(event) => choose(event.target.files)}
        />
      </div>

      <section className="samples">
        <h2>No file at hand? Open a sample</h2>
        <div className="sample-list">
          {SAMPLES.map((sample) => (
            <button
              key={sample.name}
              style={{ '--fill': `var(--bright-${sample.color})` } as CSSProperties}
              disabled={reading !== null}
              onClick={() => open(sample.label, () => openSample(sample.name), null)}
            >
              <strong>{sample.label}</strong>
              <span>{sample.question}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="example">
        <div className="example-text">
          <h2>Every answer shows its working</h2>
          <p>
            The AI writes a query, and the app runs it on your file. The app then compares the
            figures in the answer with the result, and warns you if one does not match.
          </p>
        </div>
        <div className="example-answer">
          <h3>Which city has the highest total sales?</h3>
          <p>Mumbai has the highest total sales, ₹26,06,036. Bangalore is close behind.</p>
          <RankedBars result={EXAMPLE} />
          <p className="check">
            <span aria-hidden="true">✓</span>
            The figure in this answer matches the query result.
          </p>
        </div>
      </section>

      <div className="landing-more">
        <section>
          <h2>What happens to your file</h2>
          <p>
            Only this browser can open it, and it is deleted after{' '}
            {health?.keep_files_hours ?? 24} hours. When you ask a question or look for ideas, the
            column names, common values and query results go to Groq, the AI service that writes the
            answer. Leave out anything you may not share.
          </p>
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
      </div>
    </main>
  )
}

const BARS = [
  { height: 3, color: 'sky' },
  { height: 5, color: 'coral' },
  { height: 2, color: 'sun' },
  { height: 4, color: 'pink' },
  { height: 6, color: 'green' },
  { height: 5, color: 'sky' },
]

/** A sheet whose cells form a bar chart. */
function SheetArt({ raised }: { raised: boolean }) {
  const cells = [<span key="corner" className="head" />]

  BARS.forEach((_, column) =>
    cells.push(
      <span key={`head-${column}`} className="head">
        {'ABCDEF'[column]}
      </span>,
    ),
  )

  for (let row = 1; row <= 7; row++) {
    cells.push(
      <span key={`row-${row}`} className="head">
        {row}
      </span>,
    )
    BARS.forEach(({ height, color }, column) => {
      const on = row > 7 - height - (raised ? 1 : 0)
      cells.push(
        <span
          key={`${row}-${column}`}
          className={on ? 'cell on' : 'cell'}
          style={
            {
              '--column': column,
              backgroundColor: on ? `var(--bright-${color})` : undefined,
            } as CSSProperties
          }
        />,
      )
    })
  }

  return (
    <div className="sheet-art" aria-hidden="true">
      {cells}
    </div>
  )
}
