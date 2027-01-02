import { useCallback, useEffect, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { ApiError, askQuestion, deleteDataset, findIdeas, getDataset } from '../api'
import { count } from '../format'
import { TABS } from '../types'
import type { Dataset, Ideas, Tab, Turn } from '../types'
import Ask from './Ask'
import DataTab from './DataTab'
import IdeasTab from './IdeasTab'
import Overview from './Overview'
import PrepareTab from './PrepareTab'
import { useSql } from './useSql'

const NAMES: Record<Tab, string> = {
  overview: 'Overview',
  ask: 'Ask',
  ideas: 'Ideas',
  prepare: 'Prepare',
  data: 'Data',
}

interface Props {
  dataset: Dataset
  tab: Tab
  aiReady: boolean
  canChangeSheet: boolean
  onTab: (tab: Tab) => void
  onClose: (message?: string) => void
  onChangeSheet: (sheet: string) => void
  onChangeData: (dataset: Dataset) => void
}

const storageKey = (id: string) => `turns-${id}`

function loadTurns(id: string): Turn[] {
  try {
    const turns = JSON.parse(sessionStorage.getItem(storageKey(id)) ?? '[]') as Turn[]
    return turns.filter((turn) => turn.answer || turn.error)
  } catch {
    return []
  }
}

const isAbort = (error: unknown) => error instanceof DOMException && error.name === 'AbortError'

export default function Workspace(props: Props) {
  const { dataset, tab, aiReady, canChangeSheet, onTab, onClose, onChangeSheet, onChangeData } =
    props
  const [turns, setTurns] = useState<Turn[]>(() => loadTurns(dataset.id))
  const [ideas, setIdeas] = useState<Ideas | null>(dataset.ideas)
  const [ideasError, setIdeasError] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  const [finding, setFinding] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const sql = useSql(dataset, onClose)
  const askControl = useRef<AbortController | null>(null)
  const ideasControl = useRef<AbortController | null>(null)

  useEffect(() => {
    try {
      sessionStorage.setItem(storageKey(dataset.id), JSON.stringify(turns.slice(-20)))
    } catch {
      // The browser storage is full or turned off. The conversation still works.
    }
  }, [turns, dataset.id])

  useEffect(
    () => () => {
      askControl.current?.abort()
      ideasControl.current?.abort()
    },
    [],
  )

  // On a phone the tabs scroll sideways
  useEffect(() => {
    document.getElementById(`tab-${tab}`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [tab])

  const changeData = useCallback(
    (next: Dataset) => {
      // Ideas come from the old numbers, also those that are still being written
      ideasControl.current?.abort()
      setIdeas(next.ideas)
      setIdeasError(null)
      onChangeData(next)
    },
    [onChangeData],
  )

  // The same file can be open in two browser tabs. When the user comes back to
  // this one, show the changes that were made in the other one.
  const { id, version } = dataset
  useEffect(() => {
    let current = true
    const refresh = () => {
      if (document.visibilityState !== 'visible') return
      getDataset(id).then(
        (latest) => current && latest.version !== version && changeData(latest),
        () => {}, // The next action explains what is wrong
      )
    }
    document.addEventListener('visibilitychange', refresh)
    return () => {
      current = false
      document.removeEventListener('visibilitychange', refresh)
    }
  }, [id, version, changeData])

  async function ask(question: string, replace?: Turn) {
    if (asking) return
    const earlier = replace ? turns.filter((turn) => turn.id !== replace.id) : turns
    const turn: Turn = {
      id: `${Date.now()}-${earlier.length}`,
      question,
      answer: null,
      error: null,
      version: dataset.version,
    }
    const control = new AbortController()
    askControl.current = control
    setTurns([...earlier, turn])
    setAsking(true)
    onTab('ask')

    const finish = (change: Partial<Turn>) =>
      setTurns((all) => all.map((item) => (item.id === turn.id ? { ...item, ...change } : item)))

    try {
      finish({
        answer: await askQuestion(dataset.id, dataset.version, question, earlier, control.signal),
      })
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return onClose(error.message)
      finish({ error: isAbort(error) ? 'You stopped this question.' : (error as Error).message })
    } finally {
      setAsking(false)
    }
  }

  async function find(goal: string) {
    const control = new AbortController()
    ideasControl.current = control
    setFinding(true)
    setIdeasError(null)

    try {
      setIdeas(await findIdeas(dataset.id, goal, control.signal))
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return onClose(error.message)
      if (!isAbort(error)) setIdeasError((error as Error).message)
    } finally {
      setFinding(false)
    }
  }

  async function remove() {
    try {
      await deleteDataset(dataset.id)
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 404)) {
        setConfirming(false)
        return onClose('The file could not be deleted. Open it and try again.')
      }
    }
    sessionStorage.removeItem(storageKey(dataset.id))
    sql.forget()
    onClose()
  }

  function moveTab(event: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key]
    if (!step) return
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length]
    onTab(next)
    document.getElementById(`tab-${next}`)?.focus()
  }

  return (
    <main className="workspace">
      <header className="file">
        <div>
          <h1>{dataset.filename}</h1>
          <p>
            {count(dataset.row_count, 'row')}, {count(dataset.columns.length, 'column')}
            {dataset.sheet && dataset.sheets.length > 1 && `, sheet “${dataset.sheet}”`}
          </p>
        </div>
        {confirming ? (
          <div className="row" role="alert">
            <span>Delete this file and its answers?</span>
            <button className="danger" onClick={remove}>
              Delete file
            </button>
            <button onClick={() => setConfirming(false)}>Keep it</button>
          </div>
        ) : (
          <div className="row">
            <button onClick={() => onClose()}>Open another file</button>
            <button onClick={() => setConfirming(true)}>Delete file</button>
          </div>
        )}
      </header>

      <div className="tabs" role="tablist" aria-label="Views" onKeyDown={moveTab}>
        {TABS.map((name) => (
          <button
            key={name}
            id={`tab-${name}`}
            role="tab"
            aria-selected={tab === name}
            aria-controls="view"
            tabIndex={tab === name ? 0 : -1}
            onClick={() => onTab(name)}
          >
            {NAMES[name]}
          </button>
        ))}
      </div>

      {!aiReady && (
        <p className="problem">
          The overview works, but questions and ideas need an AI key. Add GROQ_API_KEY to the .env
          file and restart the server.
        </p>
      )}

      <div id="view" role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === 'overview' && (
          <Overview
            dataset={dataset}
            aiReady={aiReady}
            sql={sql}
            onAsk={ask}
            onPrepare={() => onTab('prepare')}
          />
        )}
        {tab === 'ask' && (
          <Ask
            turns={turns}
            version={dataset.version}
            busy={asking}
            aiReady={aiReady}
            questions={dataset.overview.questions}
            onAsk={ask}
            onRetry={(turn) => ask(turn.question, turn)}
            onStop={() => askControl.current?.abort()}
            onClear={() => setTurns([])}
          />
        )}
        {tab === 'ideas' && (
          <IdeasTab
            ideas={ideas}
            busy={finding}
            error={ideasError}
            aiReady={aiReady}
            onFind={find}
            onStop={() => ideasControl.current?.abort()}
          />
        )}
        {tab === 'prepare' && (
          <PrepareTab dataset={dataset} onChange={changeData} onClose={onClose} />
        )}
        {tab === 'data' && (
          <DataTab
            key={dataset.version}
            dataset={dataset}
            canChangeSheet={canChangeSheet}
            onChangeSheet={onChangeSheet}
          />
        )}
      </div>
    </main>
  )
}
