import { useEffect, useRef } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Answer, Turn } from '../types'
import QuestionBox from './QuestionBox'
import { ResultChart, ResultTable, Working } from './ResultView'

interface Props {
  turns: Turn[]
  version: string
  busy: boolean
  aiReady: boolean
  questions: string[]
  onAsk: (question: string) => void
  onRetry: (turn: Turn) => void
  onStop: () => void
  onClear: () => void
}

export default function Ask(props: Props) {
  const { turns, version, busy, aiReady, questions, onAsk, onRetry, onStop, onClear } = props
  const last = useRef<HTMLElement>(null)

  useEffect(() => {
    last.current?.scrollIntoView({ block: 'start' })
  }, [turns.length])

  return (
    <div className="ask">
      {turns.length === 0 ? (
        <section className="ask-empty">
          <h2>What do you want to know?</h2>
          <p>
            Ask in your own words. You can follow up on an answer, for example with “now show that
            by month”.
          </p>
          <div className="row">
            {questions.map((question) => (
              <button key={question} disabled={!aiReady} onClick={() => onAsk(question)}>
                {question}
              </button>
            ))}
          </div>
        </section>
      ) : (
        <div className="turns">
          {turns.map((turn, index) => (
            <article key={turn.id} ref={index === turns.length - 1 ? last : undefined}>
              <h2>{turn.question}</h2>
              {turn.answer && (turn.version ?? '') !== version && (
                <p className="out-of-date">
                  You changed the data after this answer.
                  <button
                    className="link"
                    disabled={busy || !aiReady}
                    onClick={() => onRetry(turn)}
                  >
                    Ask again
                  </button>
                </p>
              )}
              {turn.answer ? (
                <AnswerView answer={turn.answer} />
              ) : turn.error ? (
                <div className="problem" role="alert">
                  <p>{turn.error}</p>
                  <button disabled={busy} onClick={() => onRetry(turn)}>
                    Ask again
                  </button>
                </div>
              ) : (
                <p className="waiting" role="status">
                  Writing a query and running it on your file
                </p>
              )}
            </article>
          ))}
        </div>
      )}

      <div className="composer">
        <QuestionBox
          onAsk={onAsk}
          onStop={onStop}
          busy={busy}
          disabled={!aiReady}
          followUp={turns.length > 0}
        />
        {turns.length > 0 && !busy && (
          <button className="link" onClick={onClear}>
            Clear this conversation
          </button>
        )}
      </div>
    </div>
  )
}

function AnswerView({ answer }: { answer: Answer }) {
  const result = answer.results.at(-1)

  return (
    <>
      <div className="answer">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            // An uploaded file could trick the AI into writing a link or an image
            // that sends data to another site, so neither one is active
            a: ({ children }) => <span>{children}</span>,
            img: () => null,
          }}
        >
          {answer.answer}
        </ReactMarkdown>
      </div>

      {answer.check && <NumberCheck check={answer.check} />}

      {result && (
        <>
          <ResultChart result={result} />
          {!result.chart && <ResultTable result={result} />}
          <Working
            results={answer.results}
            withTable={result.chart !== null}
            note={
              answer.retry_count > 0
                ? `The first query had an error. It was corrected and run again${answer.retry_count > 1 ? ' twice' : ''}.`
                : null
            }
          />
        </>
      )}
    </>
  )
}

function NumberCheck({ check }: { check: NonNullable<Answer['check']> }) {
  // Conversations saved before this check existed have no "wrong" list
  if (check.wrong?.length) {
    return (
      <p className="check check-warning">
        <span aria-hidden="true">!</span>
        Part of this answer does not match your data. {check.wrong.join(' ')}
      </p>
    )
  }

  if (check.unmatched.length) {
    return (
      <p className="check check-warning">
        <span aria-hidden="true">!</span>
        Not found in the query result: {check.unmatched.join(', ')}. Compare with the figures below
        before you use {check.unmatched.length > 1 ? 'them' : 'it'}.
      </p>
    )
  }

  if (!check.matched) return null

  return (
    <p className="check">
      <span aria-hidden="true">✓</span>
      {check.matched === 1
        ? 'The figure in this answer matches the query result.'
        : `All ${check.matched} figures in this answer match the query result.`}
    </p>
  )
}
