import { useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'

interface Props {
  onAsk: (question: string) => void
  onStop?: () => void
  busy?: boolean
  disabled?: boolean
  followUp?: boolean
}

export default function QuestionBox({ onAsk, onStop, busy, disabled, followUp }: Props) {
  const [text, setText] = useState('')
  const ready = text.trim().length >= 3 && !busy && !disabled

  function send(event?: FormEvent) {
    event?.preventDefault()
    if (!ready) return
    onAsk(text.trim())
    setText('')
  }

  function onKeyDown(event: KeyboardEvent) {
    // isComposing: Enter also confirms a word in Tamil, Hindi or Japanese keyboards
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      send()
    }
  }

  return (
    <form className="question-box" onSubmit={send}>
      <label htmlFor="question">
        {followUp ? 'Ask a follow-up question' : 'Ask a question about this file'}
      </label>
      <div>
        <textarea
          id="question"
          rows={1}
          maxLength={1000}
          value={text}
          disabled={disabled}
          placeholder={
            followUp ? 'For example: now show that by month' : 'For example: what changed last month?'
          }
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
        />
        {busy ? (
          <button type="button" onClick={onStop}>
            Stop
          </button>
        ) : (
          <button className="primary" disabled={!ready}>
            Ask
          </button>
        )}
      </div>
    </form>
  )
}
