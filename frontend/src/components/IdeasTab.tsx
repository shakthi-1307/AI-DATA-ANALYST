import { useState } from 'react'
import type { FormEvent } from 'react'
import type { Ideas } from '../types'
import { ResultChart, ResultTable, Working } from './ResultView'

interface Props {
  ideas: Ideas | null
  busy: boolean
  error: string | null
  aiReady: boolean
  onFind: (goal: string) => void
  onStop: () => void
}

export default function IdeasTab({ ideas, busy, error, aiReady, onFind, onStop }: Props) {
  const [goal, setGoal] = useState(ideas?.goal ?? '')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!busy) onFind(goal.trim())
  }

  return (
    <div className="ideas">
      <form className="goal" onSubmit={submit}>
        <label htmlFor="goal">What do you want to improve? (optional)</label>
        <div>
          <input
            id="goal"
            value={goal}
            maxLength={300}
            disabled={!aiReady || busy}
            placeholder="For example: fewer returns, or more repeat customers"
            onChange={(event) => setGoal(event.target.value)}
          />
          {busy ? (
            <button type="button" onClick={onStop}>
              Stop
            </button>
          ) : (
            <button className="primary" disabled={!aiReady}>
              {ideas ? 'Find new ideas' : 'Find ideas'}
            </button>
          )}
        </div>
      </form>

      {busy && (
        <p className="waiting" role="status">
          Running several analyses and checking the numbers. This can take a minute
        </p>
      )}

      {error && !busy && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}

      {!ideas && !busy && !error && (
        <section className="ask-empty">
          <h2>Ideas you can trace back to your data</h2>
          <p>
            Each idea starts from a figure in your file and shows the query behind it. An idea with
            a number that does not match your data is left out.
          </p>
        </section>
      )}

      {ideas && !busy && (
        <>
          <p className="ideas-summary">{ideas.summary}</p>
          {ideas.ideas.map((idea) => (
            <article key={idea.title} className="idea">
              <div className="idea-text">
                <h2>{idea.title}</h2>
                <h3>What the data shows</h3>
                <p>{idea.finding}</p>
                <h3>What to try</h3>
                <p>{idea.suggestion}</p>
                <h3>Check first</h3>
                <p>{idea.check}</p>
              </div>
              <div className="idea-evidence">
                <h3>{idea.evidence.question}</h3>
                <ResultChart result={idea.evidence} />
                {!idea.evidence.chart && <ResultTable result={idea.evidence} limit={6} />}
                <Working results={[idea.evidence]} withTable={idea.evidence.chart !== null} />
              </div>
            </article>
          ))}
          <p className="quiet">
            {ideas.dropped > 0 &&
              `${ideas.dropped} ${ideas.dropped > 1 ? 'ideas were' : 'idea was'} left out because the numbers did not match your data. `}
            The figures come from your file. What to try is a suggestion from AI, so use your own
            judgement.
          </p>
        </>
      )}
    </div>
  )
}
