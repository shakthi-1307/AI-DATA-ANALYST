import { formatNumber, formatShort } from '../format'
import type { Dataset } from '../types'
import QuestionBox from './QuestionBox'
import { ResultChart, Working } from './ResultView'
import SqlPanel from './SqlPanel'
import type { Sql } from './useSql'

interface Props {
  dataset: Dataset
  aiReady: boolean
  sql: Sql
  onAsk: (question: string) => void
  onPrepare: () => void
}

export default function Overview({ dataset, aiReady, sql, onAsk, onPrepare }: Props) {
  const { kpis, charts, questions } = dataset.overview

  return (
    <div className="split">
      <div className="overview">
        <button
          className="link to-sql"
          onClick={() => document.getElementById('sql-panel')?.scrollIntoView()}
        >
          Go to the SQL editor
        </button>
        <dl className="figures">
          {kpis.map((kpi) => (
            <div key={kpi.label}>
              <dt>{kpi.label}</dt>
              <dd title={formatNumber(kpi.value, kpi.unit)}>
                {Math.abs(kpi.value) >= 1_000_000
                  ? formatShort(kpi.value, kpi.unit, 2)
                  : formatNumber(kpi.value, kpi.unit)}
              </dd>
              {kpi.note && <dd className="figure-note">{kpi.note}</dd>}
            </div>
          ))}
        </dl>

        {dataset.problem_count > 0 && (
          <p className="to-check">
            {dataset.problem_count === 1
              ? 'One thing in this data is worth checking, because it can affect these numbers.'
              : `${dataset.problem_count} things in this data are worth checking, because they can affect these numbers.`}
            <button className="link" onClick={onPrepare}>
              Check the data
            </button>
          </p>
        )}

        <section className="ask-first">
          <QuestionBox onAsk={onAsk} disabled={!aiReady} />
          <div className="row">
            {questions.map((question) => (
              <button key={question} disabled={!aiReady} onClick={() => onAsk(question)}>
                {question}
              </button>
            ))}
          </div>
        </section>

        {charts.length ? (
          <div className="panels">
            {charts.map((chart) => (
              <section
                key={chart.id}
                className={chart.chart?.type === 'line' ? 'panel panel-wide' : 'panel'}
              >
                <h2>{chart.title}</h2>
                {chart.takeaway && <p>{chart.takeaway}</p>}
                <ResultChart result={chart} />
                {chart.note && <p className="quiet">{chart.note}</p>}
                <Working results={[chart]} />
              </section>
            ))}
          </div>
        ) : (
          <p className="empty">
            This file has no numbers, dates or groups to chart. You can still ask questions about it.
          </p>
        )}
      </div>
      <SqlPanel dataset={dataset} sql={sql} />
    </div>
  )
}
