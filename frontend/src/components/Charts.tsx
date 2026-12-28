import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { findGrain, formatDate, formatNumber, formatShort } from '../format'
import type { Cell, Result } from '../types'

const COLORS = [1, 2, 3, 4, 5].map((slot) => `var(--series-${slot})`)
const HEIGHT = 260

interface TooltipProps {
  active?: boolean
  label?: string
  payload?: { name: string; value: number | null; color: string }[]
  unit: string | null
}

function ChartTooltip({ active, label, payload, unit }: TooltipProps) {
  if (!active || !payload?.length) return null

  return (
    <div className="chart-tooltip">
      <strong>{label}</strong>
      {payload.map((item) => (
        <div key={item.name}>
          <i style={{ background: item.color }} />
          <span>{item.name}</span>
          <b>{item.value === null ? 'No data' : formatNumber(item.value, unit)}</b>
        </div>
      ))}
    </div>
  )
}

/** Turn rows of (month, channel, sales) into one entry per month. */
function pivot(result: Result, name: (value: Cell) => string) {
  const { label, value, series } = result.chart!
  const names: string[] = []
  const points = new Map<string, Record<string, Cell>>()

  for (const row of result.rows) {
    const key = name(row[label])
    // An index as the key, because a value such as "a.b" would confuse the chart
    const seriesName = series ? String(row[series] ?? 'Not given') : ''
    if (!names.includes(seriesName)) names.push(seriesName)
    const point = points.get(key) ?? { name: key }
    point[`s${names.indexOf(seriesName)}`] = row[value]
    points.set(key, point)
  }

  return { names, points: [...points.values()] }
}

/** Lines, histograms and grouped bars. Simple rankings use RankedBars instead. */
export default function Charts({ result }: { result: Result }) {
  const chart = result.chart!
  const column = result.columns.find((item) => item.name === chart.value)
  const unit = column?.unit ?? null
  const grain = chart.grain ?? findGrain(result.rows.map((row) => row[chart.label]))
  const isDate = result.columns.find((item) => item.name === chart.label)?.kind === 'date'

  const name = (value: Cell) => {
    if (value === null) return 'Not given'
    if (chart.type === 'histogram' && typeof value === 'number') {
      return `${formatShort(value, chart.label_unit)} to ${formatShort(value + (chart.step ?? 0), chart.label_unit)}`
    }
    return isDate ? formatDate(String(value), grain) : String(value)
  }

  const { names, points } = pivot(result, name)
  const labelOf = (index: number) => names[index] || column?.label || 'Value'
  const axis = {
    tick: { fill: 'var(--ink-soft)', fontSize: 12 },
    tickLine: false,
    axisLine: { stroke: 'var(--rule-strong)' },
  }
  const shared = (
    <>
      <CartesianGrid stroke="var(--rule)" vertical={false} />
      <XAxis dataKey="name" minTickGap={24} {...axis} />
      <YAxis
        width={64}
        {...axis}
        axisLine={false}
        tickFormatter={(value: number) => formatShort(value, unit)}
      />
      <Tooltip
        content={<ChartTooltip unit={unit} />}
        cursor={{ stroke: 'var(--rule-strong)', fill: 'var(--wash)' }}
        isAnimationActive={false}
      />
      {names.length > 1 && (
        <Legend
          iconType="plainline"
          itemSorter={null}
          formatter={(text: string) => <span className="legend-text">{text}</span>}
        />
      )}
    </>
  )

  return (
    <div className="chart" role="img" aria-label={`Chart of ${column?.label ?? 'the result'}`}>
      <ResponsiveContainer width="100%" height={HEIGHT}>
        {chart.type === 'line' ? (
          <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
            {shared}
            {names.map((_, index) => (
              <Line
                key={index}
                dataKey={`s${index}`}
                name={labelOf(index)}
                stroke={COLORS[index]}
                strokeWidth={2}
                dot={points.length <= 14 ? { r: 3, fill: COLORS[index], strokeWidth: 0 } : false}
                activeDot={{ r: 5, stroke: 'var(--sheet)', strokeWidth: 2 }}
                isAnimationActive={false}
              />
            ))}
          </LineChart>
        ) : (
          <BarChart
            data={points}
            margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
            barGap={2}
            barCategoryGap={chart.type === 'histogram' ? 2 : '22%'}
          >
            {shared}
            {names.map((_, index) => (
              <Bar
                key={index}
                dataKey={`s${index}`}
                name={labelOf(index)}
                fill={COLORS[index]}
                radius={[3, 3, 0, 0]}
                maxBarSize={chart.type === 'histogram' ? 80 : 24}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  )
}
