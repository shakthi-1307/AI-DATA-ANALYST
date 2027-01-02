import { useCallback, useEffect, useState } from 'react'
import { getDataset, getHealth, uploadFile } from './api'
import Landing from './components/Landing'
import Workspace from './components/Workspace'
import { TABS } from './types'
import { applyTheme, readTheme } from './theme'
import type { Dataset, Health, Tab } from './types'

/** The address holds the file and the view, so refresh and Back work: #/<id>/ask */
function readAddress(): { id: string | null; tab: Tab } {
  const [id, tab] = window.location.hash.replace(/^#\/?/, '').split('/')
  return {
    id: /^[0-9a-f]{32}$/.test(id) ? id : null,
    tab: TABS.find((name) => name === tab) ?? 'overview',
  }
}

export default function App() {
  const [address, setAddress] = useState(readAddress)
  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [theme, setTheme] = useState(readTheme)
  const { id, tab } = address

  function switchTheme() {
    const next = theme === 'dark' ? 'light' : 'dark'
    applyTheme(next)
    setTheme(next)
  }

  useEffect(() => {
    getHealth().then(setHealth, (error: Error) => setMessage(error.message))
    const update = () => setAddress(readAddress())
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])

  const goTo = useCallback((nextId: string | null, nextTab: Tab = 'overview') => {
    window.location.hash = nextId ? `/${nextId}/${nextTab}` : '/'
    setAddress({ id: nextId, tab: nextTab })
    window.scrollTo(0, 0)
  }, [])

  const close = useCallback(
    (reason?: string) => {
      setDataset(null)
      setFile(null)
      setMessage(reason ?? null)
      goTo(null)
    },
    [goTo],
  )

  // Load the file named in the address, for example after a refresh
  useEffect(() => {
    if (!id || dataset?.id === id) return
    let current = true
    getDataset(id).then(
      (found) => {
        if (!current) return
        setDataset(found)
        setFile(null)
        setMessage(null)
      },
      (error: Error) => current && close(error.message),
    )
    return () => {
      current = false
    }
  }, [id, dataset?.id, close])

  function open(next: Dataset, source: File | null, nextTab: Tab = 'overview') {
    setDataset(next)
    setFile(source)
    setMessage(null)
    goTo(next.id, nextTab)
  }

  async function changeSheet(sheet: string) {
    if (!file) return
    try {
      open(await uploadFile(file, sheet), file, 'data')
    } catch (error) {
      close((error as Error).message)
    }
  }

  const shown = id && dataset?.id === id ? dataset : null

  return (
    <>
      <header className={shown ? 'top top-wide' : 'top'}>
        <a
          href="#/"
          onClick={(event) => {
            event.preventDefault()
            close()
          }}
        >
          <img src="/favicon.svg" alt="" />
          Analyst AI
        </a>
        <button onClick={switchTheme}>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</button>
      </header>
      {shown ? (
        <Workspace
          key={shown.id}
          dataset={shown}
          tab={tab}
          aiReady={health?.ai_ready ?? true}
          canChangeSheet={file !== null}
          onTab={(next) => goTo(shown.id, next)}
          onClose={close}
          onChangeSheet={changeSheet}
          onChangeData={setDataset}
        />
      ) : id ? (
        <main className="workspace">
          <p className="waiting" role="status">
            Opening your file
          </p>
        </main>
      ) : (
        <Landing
          health={health}
          message={message}
          onOpen={open}
          onOpenRecent={(recent) => goTo(recent)}
        />
      )}
    </>
  )
}
