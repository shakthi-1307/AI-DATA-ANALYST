import { useRef, useState } from 'react'
import type { Dataset } from '../types'
import type { Changer } from './PrepareTab'

const KEY = 'column'
type Mode = 'calculate' | 'date' | 'groups' | 'formula'

const DATE_PARTS = {
  year: { label: 'Year', formula: (date: string) => `year(${date})` },
  quarter: { label: 'Quarter', formula: (date: string) => `'Q' || quarter(${date})` },
  month: { label: 'Month', formula: (date: string) => `monthname(${date})` },
  weekday: { label: 'Day of the week', formula: (date: string) => `dayname(${date})` },
}
type DatePart = keyof typeof DATE_PARTS | 'days'

const quoteName = (name: string) => `"${name.replaceAll('"', '""')}"`
const quoteText = (text: string) => `'${text.replaceAll("'", "''")}'`
const isNumber = (text: string) => /^-?\d+(\.\d+)?$/.test(text.trim())

/** Builds a formula from simple choices. The server checks and calculates it. */
export default function ColumnBuilder({
  dataset,
  changer,
}: {
  dataset: Dataset
  changer: Changer
}) {
  const numbers = dataset.columns.filter((column) => column.kind === 'number')
  const dates = dataset.columns.filter((column) => column.kind === 'date')
  const modes: { id: Mode; label: string }[] = [
    ...(numbers.length ? [{ id: 'calculate' as const, label: 'Calculate' }] : []),
    ...(dates.length ? [{ id: 'date' as const, label: 'Part of a date' }] : []),
    ...(numbers.length ? [{ id: 'groups' as const, label: 'Groups from a number' }] : []),
    { id: 'formula', label: 'Own formula' },
  ]

  const [mode, setMode] = useState<Mode>(modes[0].id)
  const [label, setLabel] = useState('')
  const [left, setLeft] = useState(numbers[0]?.name ?? '')
  const [sign, setSign] = useState('*')
  const [right, setRight] = useState(numbers[1]?.name ?? '')
  const [amount, setAmount] = useState('')
  const [date, setDate] = useState(dates[0]?.name ?? '')
  const [part, setPart] = useState<DatePart>('month')
  const [until, setUntil] = useState(dates[1]?.name ?? '')
  const [source, setSource] = useState(numbers[0]?.name ?? '')
  const [limits, setLimits] = useState([{ below: '', name: '' }])
  const [rest, setRest] = useState('')
  const [formula, setFormula] = useState('')
  const area = useRef<HTMLTextAreaElement>(null)

  /** Every edit makes an open preview out of date. */
  const edit =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      set(value)
      changer.clear(KEY)
    }

  function build(): { formula: string } | { problem: string | null } {
    if (mode === 'calculate') {
      if (right) return { formula: `${quoteName(left)} ${sign} ${quoteName(right)}` }
      if (!isNumber(amount)) return { problem: amount ? 'Enter a plain number, such as 1.18.' : null }
      return { formula: `${quoteName(left)} ${sign} ${amount.trim()}` }
    }

    if (mode === 'date') {
      if (part !== 'days') return { formula: DATE_PARTS[part].formula(quoteName(date)) }
      if (date === until) return { problem: 'Choose two different dates.' }
      return { formula: `date_diff('day', ${quoteName(date)}, ${quoteName(until)})` }
    }

    if (mode === 'groups') {
      if (limits.some((item) => !item.below || !item.name.trim()) || !rest.trim()) {
        return { problem: null }
      }
      if (limits.some((item) => !isNumber(item.below))) {
        return { problem: 'Enter plain numbers, such as 5000.' }
      }
      if (limits.some((item, i) => i > 0 && Number(item.below) <= Number(limits[i - 1].below))) {
        return { problem: 'Each number must be higher than the one above it.' }
      }
      const name = quoteName(source)
      const cases = limits.map(
        (item) => `when ${name} < ${item.below.trim()} then ${quoteText(item.name.trim())}`,
      )
      // A missing number belongs to no group
      return {
        formula: `case when ${name} is null then null ${cases.join(' ')} else ${quoteText(rest.trim())} end`,
      }
    }

    return formula.trim() ? { formula: formula.trim() } : { problem: null }
  }

  function insert(name: string) {
    const box = area.current
    const start = box?.selectionStart ?? formula.length
    const end = box?.selectionEnd ?? formula.length
    edit(setFormula)(formula.slice(0, start) + name + formula.slice(end))
    requestAnimationFrame(() => {
      box?.focus()
      box?.setSelectionRange(start + name.length, start + name.length)
    })
  }

  const result = build()
  const picker = (
    id: string,
    text: string,
    options: typeof numbers,
    value: string,
    set: (value: string) => void,
    extra?: string,
  ) => (
    <label className="field">
      <span>{text}</span>
      <select id={id} value={value} onChange={(event) => edit(set)(event.target.value)}>
        {options.map((column) => (
          <option key={column.name} value={column.name}>
            {column.label}
          </option>
        ))}
        {extra && <option value="">{extra}</option>}
      </select>
    </label>
  )

  return (
    <section>
      <h2>Add a column</h2>
      <p>
        Create a new column from the ones you have, such as sales, the month, or price groups. You
        can use it in every question.
      </p>
      <div className="modes" role="group" aria-label="Kind of column">
        {modes.map((item) => (
          <button key={item.id} aria-pressed={mode === item.id} onClick={() => edit(setMode)(item.id)}>
            {item.label}
          </button>
        ))}
      </div>

      {mode === 'calculate' && (
        <div className="fields">
          {picker('left', 'Take', numbers, left, setLeft)}
          <label className="field">
            <span>Do</span>
            <select value={sign} onChange={(event) => edit(setSign)(event.target.value)}>
              <option value="*">× times</option>
              <option value="/">÷ divided by</option>
              <option value="+">+ plus</option>
              <option value="-">− minus</option>
            </select>
          </label>
          {picker('right', 'With', numbers, right, setRight, 'A number')}
          {!right && (
            <label className="field">
              <span>Number</span>
              <input
                inputMode="decimal"
                value={amount}
                maxLength={20}
                placeholder="1.18"
                onChange={(event) => edit(setAmount)(event.target.value)}
              />
            </label>
          )}
        </div>
      )}

      {mode === 'date' && (
        <div className="fields">
          {picker('date', 'Date', dates, date, setDate)}
          <label className="field">
            <span>Get</span>
            <select value={part} onChange={(event) => edit(setPart)(event.target.value as DatePart)}>
              {Object.entries(DATE_PARTS).map(([name, item]) => (
                <option key={name} value={name}>
                  {item.label}
                </option>
              ))}
              {dates.length > 1 && <option value="days">Days until another date</option>}
            </select>
          </label>
          {part === 'days' && picker('until', 'Until', dates, until, setUntil)}
        </div>
      )}

      {mode === 'groups' && (
        <div className="limits">
          {picker('source', 'Number', numbers, source, setSource)}
          {limits.map((item, index) => (
            <div key={index} className="fields">
              <label className="field">
                <span>Below</span>
                <input
                  inputMode="decimal"
                  value={item.below}
                  maxLength={20}
                  placeholder={index ? 'A higher number' : '1000'}
                  onChange={(event) =>
                    edit(setLimits)(
                      limits.map((old, i) =>
                        i === index ? { ...old, below: event.target.value } : old,
                      ),
                    )
                  }
                />
              </label>
              <label className="field">
                <span>Group name</span>
                <input
                  value={item.name}
                  maxLength={60}
                  placeholder={index ? 'Medium' : 'Low'}
                  onChange={(event) =>
                    edit(setLimits)(
                      limits.map((old, i) =>
                        i === index ? { ...old, name: event.target.value } : old,
                      ),
                    )
                  }
                />
              </label>
              {limits.length > 1 && (
                <button
                  aria-label={`Remove group ${index + 1}`}
                  onClick={() => edit(setLimits)(limits.filter((_, i) => i !== index))}
                >
                  Remove
                </button>
              )}
            </div>
          ))}
          <label className="field">
            <span>Everything else</span>
            <input
              value={rest}
              maxLength={60}
              placeholder="High"
              onChange={(event) => edit(setRest)(event.target.value)}
            />
          </label>
          {limits.length < 8 && (
            <button
              className="link"
              onClick={() => edit(setLimits)([...limits, { below: '', name: '' }])}
            >
              Add another group
            </button>
          )}
        </div>
      )}

      {mode === 'formula' && (
        <div className="own-formula">
          <label className="field">
            <span>Formula</span>
            <textarea
              ref={area}
              rows={2}
              maxLength={1000}
              spellCheck={false}
              value={formula}
              placeholder="round(quantity * unit_price * 0.9, 2)"
              onChange={(event) => edit(setFormula)(event.target.value)}
            />
          </label>
          <div className="row" role="group" aria-label="Insert a column">
            {dataset.columns.slice(0, 40).map((column) => (
              <button key={column.name} onClick={() => insert(column.name)}>
                {column.name}
              </button>
            ))}
          </div>
          <p className="quiet">
            Use + − * / and brackets, round, abs, coalesce, upper, lower, year, month, date_diff, or
            case when … then … else … end. Put text in single quotes.
          </p>
        </div>
      )}

      {'problem' in result && result.problem && (
        <p className="check-warning check" role="alert">
          {result.problem}
        </p>
      )}

      <div className="row align-end">
        <label className="field">
          <span>Name of the new column</span>
          <input
            value={label}
            maxLength={80}
            onChange={(event) => edit(setLabel)(event.target.value)}
          />
        </label>
        <button
          disabled={changer.busy || !label.trim() || !('formula' in result)}
          onClick={() =>
            'formula' in result &&
            changer.tryStep(KEY, { type: 'column', label: label.trim(), formula: result.formula })
          }
        >
          Preview the new column
        </button>
      </div>
      {changer.outcome(KEY)}
    </section>
  )
}
