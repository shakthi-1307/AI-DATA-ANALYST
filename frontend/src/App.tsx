
import { useState } from 'react'
import './App.css'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import ChartPanel from './components/ChartPanel'

interface DatabaseResult {
  success: boolean
  row_count?: number
  results?: Record<string, unknown>[]
  stage?: string
  error?: string
}

interface AnalyticsResponse {
  question: string
  answer: string
  sql_queries: string[]
  database_results: DatabaseResult[]
  retry_count: number
}

const API_URL = 'http://127.0.0.1:8000'

const suggestions = [
  'Which product category generates the highest gross sales?',
  'What is the total revenue from completed payments?',
  'Which city has the highest number of customers?',
  'What is the average order value based on completed payments?',
]

function App() {
  const [question, setQuestion] = useState('')
  const [response, setResponse] = useState<AnalyticsResponse | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [showSql, setShowSql] = useState(false)

  async function askQuestion(value: string) {
    if (!value.trim() || loading) return

    setQuestion(value)
    setLoading(true)
    setError('')
    setResponse(null)
    setShowSql(false)

    try {
      const result = await fetch(`${API_URL}/api/analytics/ask`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ question: value }),
      })

      if (!result.ok) {
        const errorData = await result.json()
        throw new Error(
          errorData.detail || 'Something went wrong while processing your question.',
        )
      }

      const data: AnalyticsResponse = await result.json()
      setResponse(data)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to connect to the analytics server.',
      )
    } finally {
      setLoading(false)
    }
  }

  const databaseRows =
    response?.database_results.flatMap((item) => item.results ?? []) ?? []

  const columns = databaseRows.length > 0
    ? Object.keys(databaseRows[0])
    : []

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">A</div>
          <div>
            <h2>Analyst AI</h2>
            <span>Analytics workspace</span>
          </div>
        </div>

        <div className="sidebar-section">
          <span className="section-label">WORKSPACE</span>
          <button className="nav-item active">
            <span>⌂</span> Ask Analytics
          </button>
          <button className="nav-item" disabled>
            <span>◷</span> Query History
            <small>Coming soon</small>
          </button>
        </div>

        <div className="sidebar-bottom">
          <div className="connection-indicator">
            <span className="status-dot" />
            <div>
              <strong>Analytics API</strong>
              <span>Development mode</span>
            </div>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div>
            <span className="breadcrumb">Workspace /</span>
            <strong> Ask Analytics</strong>
          </div>
          <span className="version-label">AI DATA ANALYST</span>
        </header>

        <section className="workspace">
          <div className="welcome">
            <div className="eyebrow">YOUR DATA, YOUR QUESTIONS</div>
            <h1>Understand your data<br />with natural language.</h1>
            <p>
              Ask business questions and get data-backed answers,
              generated SQL, and query results.
            </p>
          </div>

          <div className="question-panel">
            <label htmlFor="question">What would you like to analyze?</label>

            <textarea
              id="question"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  askQuestion(question)
                }
              }}
              placeholder="e.g. Which product category generates the highest gross sales?"
              rows={3}
              disabled={loading}
            />

            <div className="input-footer">
              <span>Press Enter to analyze · Shift + Enter for a new line</span>
              <button
                className="ask-button"
                onClick={() => askQuestion(question)}
                disabled={loading || !question.trim()}
              >
                {loading ? 'Analyzing...' : 'Analyze →'}
              </button>
            </div>
          </div>

          {!response && !loading && !error && (
            <div className="suggestions">
              <h3>Try asking</h3>
              <div className="suggestion-grid">
                {suggestions.map((suggestion) => (
                  <button
                    key={suggestion}
                    className="suggestion-card"
                    onClick={() => askQuestion(suggestion)}
                  >
                    <span>↗</span>
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          )}

          {loading && (
            <div className="loading-panel">
              <div className="loader" />
              <div>
                <strong>Analyzing your data</strong>
                <p>Generating SQL and querying your database...</p>
              </div>
            </div>
          )}

          {error && (
            <div className="error-panel">
              <strong>Analysis failed</strong>
              <p>{error}</p>
              <button onClick={() => askQuestion(question)}>Try again</button>
            </div>
          )}

          {response && (
            <section className="results-section">
              <div className="result-heading">
                <div>
                  <span className="eyebrow">ANALYSIS COMPLETE</span>
                  <h2>Analysis result</h2>
                </div>
                <span className="success-label">● Completed</span>
              </div>

              <div className="answer-card">
                <div className="card-heading">
                  <span className="answer-icon">✦</span>
                  <strong>AI Analysis</strong>
                </div>
                <div className="answer-content">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {response.answer}
                  </ReactMarkdown>
                </div>
              </div>

              <div className="metadata-row">
                <span>{response.sql_queries.length} SQL query(s)</span>
                <span>{databaseRows.length} result row(s)</span>
                <span>{response.retry_count} retries</span>
              </div>

              <ChartPanel data={databaseRows} />

              <div className="result-card">
                <div className="card-heading">
                  <strong>Query results</strong>
                
              <div className="result-card">
                <div className="card-heading">
                  <strong>Query results</strong>
                  <span className="row-count">
                    {databaseRows.length} rows
                  </span>
                </div>

                {databaseRows.length > 0 ? (
                  <div className="table-wrapper">
                    <table>
                      <thead>
                        <tr>
                          {columns.map((column) => (
                            <th key={column}>{column.replaceAll('_', ' ')}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {databaseRows.map((row, index) => (
                          <tr key={index}>
                            {columns.map((column) => (
                              <td key={column}>{String(row[column] ?? '—')}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="empty-results">No result rows returned.</p>
                )}
              </div>

              {response.sql_queries.length > 0 && (
                <div className="result-card sql-card">
                  <button
                    className="sql-toggle"
                    onClick={() => setShowSql(!showSql)}
                  >
                    <strong>Generated SQL</strong>
                    <span>{showSql ? 'Hide ↑' : 'Show ↓'}</span>
                  </button>

                  {showSql && (
                    <pre>
                      <code>{response.sql_queries.join('\n\n')}</code>
                    </pre>
                  )}
                </div>
              )}
            </section>
          )}
        </section>
      </main>
    </div>
  )
}

export default App
