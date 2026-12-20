import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts'

interface ChartPanelProps {
  data: Record<string, unknown>[]
}

function isNumeric(value: unknown): boolean {
  if (typeof value === 'number') return Number.isFinite(value)

  return (
    typeof value === 'string' &&
    value.trim() !== '' &&
    Number.isFinite(Number(value))
  )
}

function ChartPanel({ data }: ChartPanelProps) {
  if (data.length < 2) return null

  const columns = Object.keys(data[0])

  const numericColumn = columns.find((column) =>
    data.every((row) => isNumeric(row[column])),
  )

  const categoryColumn = columns.find((column) =>
    column !== numericColumn &&
    data.every((row) =>
      typeof row[column] === 'string' && !isNumeric(row[column]),
    ),
  )

  if (!numericColumn || !categoryColumn) return null

  const chartData = data.map((row) => ({
    category: String(row[categoryColumn]),
    value: Number(row[numericColumn]),
  }))

  return (
    <div className="result-card">
      <div className="card-heading">
        <strong>Data visualization</strong>
      </div>

      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={chartData}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="category" />
          <YAxis />
          <Tooltip />
          <Bar
            dataKey="value"
            name={numericColumn.replaceAll('_', ' ')}
            fill="#6258df"
            radius={[6, 6, 0, 0]}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

export default ChartPanel