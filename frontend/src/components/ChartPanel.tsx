
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from "recharts";

import { useState } from "react";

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

  const [selectedChart, setSelectedChart] = useState<
  "auto" | "bar" | "line" | "horizontal"
    >("auto");
  
  if (data.length < 2) return null

  const columns = Object.keys(data[0])

  const numericColumn = columns.find((column) =>
    data.every((row) => isNumeric(row[column])),
  )

  const labelColumn = columns.find((column) =>
    column !== numericColumn &&
    data.every((row) =>
      typeof row[column] === 'string' && !isNumeric(row[column]),
    ),
  )

  if (!numericColumn || !labelColumn) return null

  const isTimeSeries =
    /date|month|year|week|quarter|period|time/i.test(labelColumn)

  const chartData = data.map((row) => ({
    label: String(row[labelColumn]),
    value: Number(row[numericColumn]),
  }))

  const isRanking = chartData.length > 5 && !isTimeSeries;

  const activeChart =
  selectedChart === "auto"
    ? isTimeSeries
      ? "line"
      : isRanking
        ? "horizontal"
        : "bar"
      : selectedChart;
  
  <div className="chart-controls">
    {(["auto", "bar", "line", "horizontal"] as const).map((type) => (
      <button
        key={type}
        className={selectedChart === type ? "chart-active" : ""}
        onClick={() => setSelectedChart(type)}
      >
        {type.charAt(0).toUpperCase() + type.slice(1)}
      </button>
    ))}
  </div>

  return (
    <div className="result-card">
      <div className="card-heading">
        <strong>
          {isTimeSeries ? 'Trend analysis' : 'Data visualization'}
        </strong>
      </div>

      <ResponsiveContainer width="100%" height={300}>
        {activeChart === "line" ? (
          <LineChart data={chartData}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="label" />
            <YAxis />
            <Tooltip />
            <Line
              type="monotone"
              dataKey="value"
              name={numericColumn.replaceAll('_', ' ')}
              stroke="#6258df"
              strokeWidth={3}
            />
          </LineChart>
        ) : (
          <BarChart
            data={chartData}
            layout={activeChart === "horizontal" ? "vertical" : "horizontal"}
          >
            <CartesianGrid strokeDasharray="3 3" />

            <XAxis
              type={isRanking ? "number" : "category"}
              dataKey={isRanking ? "value" : "label"}
            />

            <YAxis
              type={isRanking ? "category" : "number"}
              dataKey={isRanking ? "label" : "value"}
              width={isRanking ? 120 : 60}
            />

            <Tooltip />

            <Bar
              dataKey="value"
              name={numericColumn.replace(/_/g, " ")}
              fill="#6366f1"
              radius={4}
            />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  )
}

export default ChartPanel
