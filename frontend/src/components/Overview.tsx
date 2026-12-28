import { formatNumber, formatShort } from '../format'
import type { Dataset } from '../types'
import QuestionBox from './QuestionBox'
import { ResultChart, Working } from './ResultView'

interface Props {
  dataset: Dataset
  aiReady: boolean
  onAsk: (question: string) => void
}

export default function Overview({ dataset, aiReady, onAsk }: Props) {
  const { kpis, charts, questions } = dataset.overview

  return (
    <div className="overview">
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
  )
}
