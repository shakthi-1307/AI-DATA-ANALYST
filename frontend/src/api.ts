import type {
  Answer,
  Dataset,
  DatasetSummary,
  Health,
  Ideas,
  Preparation,
  Preview,
  Row,
  SqlResult,
  Step,
  Turn,
} from './types'

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function send(path: string, options?: RequestInit): Promise<Response> {
  let response: Response

  try {
    response = await fetch(`/api${path}`, options)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('The server could not be reached. Check that it is running.', 0)
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? body.detail : null
    throw new ApiError(
      detail ??
        (response.status === 422
          ? 'Check what you entered, then try again.'
          : 'The server had a problem. Try again.'),
      response.status,
    )
  }

  return response
}

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await send(path, options)
  if (response.status === 204) return undefined as T

  return response.json().catch((error) => {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('The server had a problem. Try again.', response.status)
  })
}

const json = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
  signal,
})

export const getHealth = () => call<Health>('/health')
export const getDatasets = () => call<DatasetSummary[]>('/datasets')
export const getDataset = (id: string) => call<Dataset>(`/datasets/${id}`)
export const openSample = (name: string) =>
  call<Dataset>(`/samples/${name}`, { method: 'POST' })
export const deleteDataset = (id: string) =>
  call<void>(`/datasets/${id}`, { method: 'DELETE' })
export const getRows = (id: string, offset: number, limit: number) =>
  call<Row[]>(`/datasets/${id}/rows?offset=${offset}&limit=${limit}`)

export function uploadFile(file: File, sheet?: string) {
  const form = new FormData()
  form.append('file', file)
  if (sheet) form.append('sheet', sheet)
  return call<Dataset>('/datasets', { method: 'POST', body: form })
}

export const getPreparation = (id: string) => call<Preparation>(`/datasets/${id}/prepare`)
export const getValues = (id: string, column: string) =>
  call<{ value: string; count: number }[]>(
    `/datasets/${id}/prepare/values?column=${encodeURIComponent(column)}`,
  )
export const previewStep = (id: string, step: Step) =>
  call<Preview>(`/datasets/${id}/prepare/preview`, json({ step }))
export const applyStep = (id: string, version: string, step: Step) =>
  call<Dataset>(`/datasets/${id}/prepare/apply`, json({ version, step }))
export const undoStep = (id: string, version: string, stepId: string | null) =>
  call<Dataset>(`/datasets/${id}/prepare/undo`, json({ version, step_id: stepId }))
export const downloadAddress = (id: string) => `/api/datasets/${id}/download`

export const runSql = (id: string, sql: string, signal: AbortSignal) =>
  call<SqlResult>(`/datasets/${id}/sql`, json({ sql }, signal))
export const downloadSql = (id: string, sql: string) =>
  send(`/datasets/${id}/sql/download`, json({ sql })).then((response) => response.blob())

export function askQuestion(
  id: string,
  version: string,
  question: string,
  turns: Turn[],
  signal: AbortSignal,
) {
  // Earlier answers make follow-up questions work
  const history = turns
    .filter((turn) => turn.answer?.status === 'ok')
    .slice(-4)
    .map((turn) => ({
      question: turn.question,
      // Old numbers must not be repeated after the data was changed
      answer:
        (turn.version ?? '') === version
          ? turn.answer!.answer.slice(0, 3000)
          : '(The data was changed after this answer, so its numbers are out of date.)',
      sql: turn.answer!.results.at(-1)?.sql.slice(0, 4000) ?? null,
    }))

  return call<Answer>(`/datasets/${id}/ask`, json({ question, history }, signal))
}

export const findIdeas = (id: string, goal: string, signal: AbortSignal) =>
  call<Ideas>(`/datasets/${id}/ideas`, json({ goal }, signal))
