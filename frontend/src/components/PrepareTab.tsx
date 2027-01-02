import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ApiError,
  applyStep,
  downloadAddress,
  getDataset,
  getPreparation,
  previewStep,
  undoStep,
} from '../api'
import { count, formatDate, formatNumber } from '../format'
import type {
  Cell,
  Dataset,
  MissingAction,
  MissingProblem,
  OutlierProblem,
  Preparation,
  Preview,
  Problem,
  SpellingProblem,
  Step,
} from '../types'
import ColumnBuilder from './ColumnBuilder'
import MergeValues from './MergeValues'

interface Props {
  dataset: Dataset
  onChange: (dataset: Dataset) => void
  onClose: (message?: string) => void
}

/** What every part of this tab needs to try a change and to make it. */
export interface Changer {
  busy: boolean
  /** Ask the server what a step would do. The key says which part asked. */
  tryStep: (key: string, step: Step) => void
  clear: (key: string) => void
  outcome: (key: string) => ReactNode
}

export default function PrepareTab({ dataset, onChange, onClose }: Props) {
  const { id, version } = dataset
  const [preparation, setPreparation] = useState<Preparation | null>(null)
  const [active, setActive] = useState<{ key: string; step: Step; preview: Preview } | null>(null)
  const [error, setError] = useState<{ key: string; text: string } | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const fail = useCallback(
    (key: string, problem: unknown) => {
      if (problem instanceof ApiError && problem.status === 404) return onClose(problem.message)
      setError({ key, text: (problem as Error).message })
    },
    [onClose],
  )

  useEffect(() => {
    let current = true

    async function load(): Promise<void> {
      const found = await getPreparation(id)
      if (!current) return
      if (found.version === version) return setPreparation(found)

      // Another tab changed the data. Show its version, or look again if it was just undone.
      const latest = await getDataset(id)
      if (!current) return
      if (latest.version === version) return load()
      onChange(latest)
    }

    load().catch((problem) => current && fail('page', problem))
    return () => {
      current = false
    }
  }, [id, version, fail, onChange])

  async function tryStep(key: string, step: Step) {
    if (busy) return
    setBusy(true)
    setActive(null)
    setError(null)
    setDone(null)
    try {
      setActive({ key, step, preview: await previewStep(id, step) })
    } catch (problem) {
      fail(key, problem)
    } finally {
      setBusy(false)
    }
  }

  /** Apply or undo, and show the new data everywhere. */
  async function change(key: string, run: () => Promise<Dataset>, message: string) {
    if (busy) return
    setBusy(true)
    setError(null)
    setDone(null)
    try {
      const next = await run()
      setActive(null)
      setDone(message)
      onChange(next)
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 409) {
        // Another tab changed the data. Show its version instead.
        setActive(null)
        await getDataset(id).then(onChange, (reason) => fail('page', reason))
        setError({ key: 'page', text: problem.message })
      } else {
        fail(key, problem)
      }
    } finally {
      setBusy(false)
    }
  }

  const changer: Changer = {
    busy,
    tryStep,
    clear: (key) => {
      if (active?.key === key) setActive(null)
      if (error?.key === key) setError(null)
    },
    outcome: (key) => (
      <>
        {error?.key === key && (
          <p className="problem" role="alert">
            {error.text}
          </p>
        )}
        {active?.key === key && (
          <PreviewView
            preview={active.preview}
            busy={busy}
            onCancel={() => setActive(null)}
            onApply={() =>
              change(key, () => applyStep(id, version, active.step), `${active.preview.summary}.`)
            }
          />
        )}
      </>
    ),
  }

  const ready = preparation?.version === version ? preparation : null
  const steps = preparation?.steps ?? []

  return (
    <div className="prepare">
      <section className="prepare-intro">
        <div>
          <h2>Clean this data and add columns</h2>
          <p>
            You decide about every change, and you see its effect first. The file you uploaded stays
            as it is, so you can undo any change.
          </p>
        </div>
        <a className="button" href={downloadAddress(id)} download>
          Download this data
        </a>
      </section>

      <div aria-live="polite">
        {done && (
          <p className="done">
            <span aria-hidden="true">✓</span> {done}
          </p>
        )}
        {error?.key === 'page' && <p className="problem">{error.text}</p>}
      </div>

      {steps.length > 0 && (
        <section>
          <h2>Your changes</h2>
          <ul className="steps">
            {steps.map((step) => (
              <li key={step.id}>
                <span>{step.summary}</span>
                <button
                  className="link"
                  disabled={busy || !ready}
                  aria-label={`Undo: ${step.summary}`}
                  onClick={() =>
                    change('steps', () => undoStep(id, version, step.id), 'The change was undone.')
                  }
                >
                  Undo
                </button>
              </li>
            ))}
          </ul>
          {changer.outcome('steps')}
          {steps.length > 1 && (
            <button
              disabled={busy || !ready}
              onClick={() =>
                change('steps', () => undoStep(id, version, null), 'All changes were undone.')
              }
            >
              Undo all changes
            </button>
          )}
        </section>
      )}

      <section>
        <h2>Worth checking</h2>
        {!preparation && !error && (
          <p className="waiting" role="status">
            Looking through your data
          </p>
        )}
        {preparation?.problems.length === 0 && (
          <p>
            No copies, spelling differences, empty values or unusual numbers were found. You can
            still merge values or add a column below.
          </p>
        )}
        {preparation?.problems.map((problem) => (
          // A new version can bring other groups, so its choices start again
          <ProblemView key={`${preparation.version}-${problem.id}`} problem={problem} changer={changer} />
        ))}
      </section>

      <MergeValues key={`merge-${version}`} dataset={dataset} changer={changer} />
      <ColumnBuilder key={`column-${version}`} dataset={dataset} changer={changer} />
    </div>
  )
}

function ProblemView({ problem, changer }: { problem: Problem; changer: Changer }) {
  return (
    <article className="to-fix">
      <h3>{problem.title}</h3>
      <p>{problem.detail}</p>
      {problem.type === 'duplicates' && (
        <div className="row">
          <button
            disabled={changer.busy}
            onClick={() => changer.tryStep(problem.id, { type: 'duplicates' })}
          >
            Preview removing the copies
          </button>
        </div>
      )}
      {problem.type === 'spelling' && <SpellingFix problem={problem} changer={changer} />}
      {problem.type === 'missing' && <MissingFix problem={problem} changer={changer} />}
      {problem.type === 'outliers' && <OutlierFix problem={problem} changer={changer} />}
      {changer.outcome(problem.id)}
    </article>
  )
}

const KINDS = {
  case: 'Same letters, written differently',
  known: 'Two names for the same thing',
  typo: 'Possibly a typing error',
}

function SpellingFix({ problem, changer }: { problem: SpellingProblem; changer: Changer }) {
  const [names, setNames] = useState(problem.groups.map((group) => group.to))
  // A possible typing error may be a real name, so it is not chosen in advance
  const [chosen, setChosen] = useState(problem.groups.map((group) => group.kind !== 'typo'))
  const groups = problem.groups
    .map((group, index) => ({
      to: names[index].trim(),
      values: group.values.map((item) => item.value),
      use: chosen[index],
    }))
    .filter((group) => group.use)
  const ready = groups.length > 0 && groups.every((group) => group.to)

  return (
    <>
      <ul className="groups">
        {problem.groups.map((group, index) => (
          <li key={group.values[0].value}>
            <label className="choice">
              <input
                type="checkbox"
                checked={chosen[index]}
                onChange={(event) => {
                  setChosen(chosen.map((old, i) => (i === index ? event.target.checked : old)))
                  changer.clear(problem.id)
                }}
              />
              <span>
                {group.values.map((item) => `${item.value} (${item.count})`).join(', ')}
                <small>{KINDS[group.kind]}</small>
              </span>
            </label>
            <label className="new-name">
              <span>Change to</span>
              <input
                value={names[index]}
                maxLength={200}
                disabled={!chosen[index]}
                onChange={(event) => {
                  setNames(names.map((old, i) => (i === index ? event.target.value : old)))
                  changer.clear(problem.id)
                }}
              />
            </label>
          </li>
        ))}
      </ul>
      <div className="row">
        <button
          disabled={changer.busy || !ready}
          onClick={() =>
            changer.tryStep(problem.id, {
              type: 'spelling',
              column: problem.column,
              groups: groups.map(({ to, values }) => ({ to, values })),
            })
          }
        >
          Preview this change
        </button>
      </div>
    </>
  )
}

const ACTIONS: Record<MissingAction, string> = {
  median: 'Fill with the middle value (median)',
  mean: 'Fill with the average',
  zero: 'Fill with 0',
  unknown: 'Fill with “Unknown”',
  common: 'Fill with the most common value',
  value: 'Fill with my own value',
  remove: 'Remove these rows',
  drop: 'Remove the whole column',
}

function MissingFix({ problem, changer }: { problem: MissingProblem; changer: Changer }) {
  const [action, setAction] = useState<MissingAction | ''>('')
  const [value, setValue] = useState('')
  const ready = action !== '' && (action !== 'value' || value.trim() !== '')

  return (
    <div className="row">
      <select
        aria-label={`What to do with empty values in ${problem.label}`}
        value={action}
        onChange={(event) => {
          setAction(event.target.value as MissingAction | '')
          changer.clear(problem.id)
        }}
      >
        <option value="">Keep them empty</option>
        {problem.actions.map((name) => (
          <option key={name} value={name}>
            {ACTIONS[name]}
          </option>
        ))}
      </select>
      {action === 'value' && (
        <input
          aria-label="Value to fill in"
          placeholder={problem.kind === 'number' ? 'A number' : 'A text'}
          inputMode={problem.kind === 'number' ? 'decimal' : 'text'}
          value={value}
          maxLength={200}
          onChange={(event) => {
            setValue(event.target.value)
            changer.clear(problem.id)
          }}
        />
      )}
      {action !== '' && (
        <button
          disabled={changer.busy || !ready}
          onClick={() =>
            changer.tryStep(problem.id, {
              type: 'missing',
              column: problem.column,
              action,
              value: action === 'value' ? value : '',
            })
          }
        >
          Preview this change
        </button>
      )}
    </div>
  )
}

function OutlierFix({ problem, changer }: { problem: OutlierProblem; changer: Changer }) {
  const send = (action: 'empty' | 'remove') =>
    changer.tryStep(problem.id, {
      type: 'outliers',
      column: problem.column,
      low: problem.low,
      high: problem.high,
      action,
    })

  return (
    <>
      <p>
        {problem.count > problem.examples.length ? 'For example: ' : ''}
        <strong>
          {problem.examples.map((value) => formatNumber(value, problem.unit)).join(', ')}
        </strong>
      </p>
      <div className="row">
        <button disabled={changer.busy} onClick={() => send('empty')}>
          Preview emptying {problem.count > 1 ? 'these values' : 'this value'}
        </button>
        <button disabled={changer.busy} onClick={() => send('remove')}>
          Preview removing {problem.count > 1 ? 'these rows' : 'this row'}
        </button>
      </div>
    </>
  )
}

function show(value: Cell, unit?: string | null) {
  if (value === null) return 'Empty'
  if (typeof value === 'number') return formatNumber(value, unit)
  return formatDate(String(value))
}

function PreviewView({
  preview,
  busy,
  onApply,
  onCancel,
}: {
  preview: Preview
  busy: boolean
  onApply: () => void
  onCancel: () => void
}) {
  const { removed, changed, added, numbers } = preview
  const table = removed ?? changed ?? added
  const gone = preview.rows_before - preview.rows_after
  const caption = removed
    ? gone > removed.rows.length
      ? `The first ${removed.rows.length} of ${count(gone, 'row')} to be removed`
      : gone === 1
        ? 'The row to be removed'
        : 'The rows to be removed'
    : changed
      ? 'What changes'
      : 'The new column in the first rows'

  return (
    <div className="preview" role="status">
      <p className="quiet">Preview. Your data has not changed yet.</p>
      <p>
        <strong>{preview.summary}.</strong>{' '}
        {gone > 0 &&
          `${count(preview.rows_after, 'row')} of ${preview.rows_before.toLocaleString('en-US')} stay.`}
        {!!preview.empty &&
          `It stays empty in ${count(preview.empty, 'row')}, where a value is missing.`}
      </p>

      {table && table.rows.length > 0 && (
        <div className="table-scroll" tabIndex={0} role="region" aria-label={caption}>
          <table>
            <caption>{caption}</caption>
            <thead>
              <tr>
                {table.columns.map((name, index) => (
                  <th key={index}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, index) => (
                <tr key={index}>
                  {row.map((cell, position) => (
                    <td key={position} className={cell === null ? 'quiet' : undefined}>
                      {show(cell, table.units[position])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {numbers.length > 0 && (
        <table className="effects">
          <caption>Effect on your numbers</caption>
          <thead>
            <tr>
              <th>Number</th>
              <th className="number">Before</th>
              <th className="number">After</th>
            </tr>
          </thead>
          <tbody>
            {numbers.map((item) => (
              <tr key={item.label}>
                <td>{item.label}</td>
                <td className="number">{show(item.before, item.unit)}</td>
                <td className="number">{show(item.after, item.unit)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <div className="row">
        <button className="primary" disabled={busy} onClick={onApply}>
          {busy ? 'Applying the change' : 'Apply this change'}
        </button>
        <button disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  )
}
