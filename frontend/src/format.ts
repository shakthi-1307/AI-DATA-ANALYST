import type { Cell, ResultColumn } from './types'

/** Rupees are grouped the Indian way: 12,34,567 */
const locale = (unit?: string | null) => (unit === '₹' ? 'en-IN' : 'en-US')

function withUnit(text: string, value: number, unit?: string | null) {
  if (!unit) return text
  if (unit === '%') return `${text}%`
  return value < 0 ? `-${unit}${text.replace('-', '')}` : `${unit}${text}`
}

export function formatNumber(value: number, unit?: string | null) {
  const size = Math.abs(value)
  const digits = Number.isInteger(value) || size >= 10_000 ? 0 : size >= 1 ? 2 : 4
  return withUnit(
    value.toLocaleString(locale(unit), { maximumFractionDigits: digits }),
    value,
    unit,
  )
}

/** Short form for chart axes and headline figures: 1.2M, or 12 L for rupees */
export function formatShort(value: number, unit?: string | null, digits = 1) {
  if (Math.abs(value) < 10_000) return formatNumber(value, unit)
  return withUnit(
    value.toLocaleString(locale(unit), { notation: 'compact', maximumFractionDigits: digits }),
    value,
    unit,
  )
}

const MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')
const DATE = /^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}:\d{2}))?/

export function formatDate(text: string, grain?: string) {
  const match = DATE.exec(text)
  if (!match) return text

  const [, year, month, day, time] = match
  const monthIndex = Number(month) - 1

  if (grain === 'year') return year
  if (grain === 'quarter') return `Q${Math.floor(monthIndex / 3) + 1} ${year}`
  if (grain === 'month') return `${MONTHS[monthIndex]} ${year}`

  const shown = `${Number(day)} ${MONTHS[monthIndex]} ${year}`
  return time && time !== '00:00' ? `${shown}, ${time}` : shown
}

/** Work out whether a list of dates is one per year, quarter, month or day. */
export function findGrain(values: Cell[]) {
  const dates = values.map((value) => DATE.exec(String(value))).filter((match) => match !== null)
  if (!dates.length || dates.some((match) => match[3] !== '01')) return 'day'
  if (dates.every((match) => match[2] === '01') && dates.length > 1) return 'year'
  return 'month'
}

export function formatCell(value: Cell, column?: ResultColumn) {
  if (value === null || value === undefined) return '–'
  if (typeof value === 'number') {
    // Years and codes are not amounts, so they get no separators
    if (column && /(^|_)(year|id|code|zip|pin)(_|$)/i.test(column.name)) return String(value)
    return formatNumber(value, column?.unit)
  }
  if (typeof value === 'string' && column?.kind === 'date') return formatDate(value)
  return String(value)
}

/** Save data from the page as a file. */
export function saveFile(content: Blob, name: string) {
  const url = URL.createObjectURL(content)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export const count = (value: number, word: string) =>
  `${value.toLocaleString('en-US')} ${word}${value === 1 ? '' : 's'}`
