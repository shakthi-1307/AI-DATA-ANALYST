import { useRef, useState } from 'react'
import { getValues } from '../api'
import type { Dataset } from '../types'
import type { Changer } from './PrepareTab'

const KEY = 'merge'
const SHOWN = 100

/** Lets a user say that values mean the same, when no rule can know it. */
export default function MergeValues({ dataset, changer }: { dataset: Dataset; changer: Changer }) {
  const [column, setColumn] = useState('')
  const [values, setValues] = useState<{ value: string; count: number }[]>([])
  const [chosen, setChosen] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const latest = useRef('')
  const columns = dataset.columns.filter(
    (item) => item.kind === 'text' && !item.formula && item.distinct > 1 && item.distinct <= 1000,
  )

  if (!columns.length) return null

  function open(next: string) {
    latest.current = next
    setColumn(next)
    setValues([])
    setChosen([])
    setSearch('')
    setName('')
    setError(null)
    changer.clear(KEY)
    if (!next) return
    getValues(dataset.id, next).then(
      // Ignore a slow answer for a column that is no longer chosen
      (found) => latest.current === next && setValues(found),
      (problem: Error) => latest.current === next && setError(problem.message),
    )
  }

  function choose(value: string, on: boolean) {
    const next = on ? [...chosen, value] : chosen.filter((item) => item !== value)
    // Suggest the first choice as the name, until the user types another
    if (!name || chosen.includes(name)) setName(next[0] ?? '')
    setChosen(next)
    changer.clear(KEY)
  }

  const found = values.filter((item) => item.value.toLowerCase().includes(search.toLowerCase()))
  // Merging needs two values, or one value with a new name
  const ready =
    name.trim() !== '' && (chosen.length > 1 || (chosen.length === 1 && chosen[0] !== name.trim()))

  return (
    <section>
      <h2>Merge or rename values</h2>
      <p>Use this when two names mean the same, but the app cannot know it.</p>
      <div className="row">
        <select aria-label="Column" value={column} onChange={(event) => open(event.target.value)}>
          <option value="">Choose a column</option>
          {columns.map((item) => (
            <option key={item.name} value={item.name}>
              {item.label}
            </option>
          ))}
        </select>
        {values.length > 12 && (
          <input
            aria-label="Search the values"
            placeholder="Search the values"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        )}
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      {values.length > 0 && (
        <>
          <div className="value-list" role="group" aria-label="Values">
            {found.slice(0, SHOWN).map((item) => (
              <label key={item.value} className="choice">
                <input
                  type="checkbox"
                  checked={chosen.includes(item.value)}
                  onChange={(event) => choose(item.value, event.target.checked)}
                />
                <span>
                  {item.value} ({item.count.toLocaleString('en-US')})
                </span>
              </label>
            ))}
            {!found.length && <p className="quiet">No value contains “{search}”.</p>}
          </div>
          {found.length > SHOWN && (
            <p className="quiet">
              The first {SHOWN} of {found.length} values are shown. Search to find others.
            </p>
          )}
          {chosen.length > 0 && (
            <div className="row">
              <label className="new-name">
                <span>
                  Change {chosen.length === 1 ? 'this value' : `these ${chosen.length} values`} to
                </span>
                <input
                  value={name}
                  maxLength={200}
                  onChange={(event) => {
                    setName(event.target.value)
                    changer.clear(KEY)
                  }}
                />
              </label>
              <button
                disabled={changer.busy || !ready}
                onClick={() =>
                  changer.tryStep(KEY, {
                    type: 'spelling',
                    column,
                    groups: [{ to: name.trim(), values: chosen }],
                  })
                }
              >
                Preview this change
              </button>
            </div>
          )}
        </>
      )}
      {changer.outcome(KEY)}
    </section>
  )
}
