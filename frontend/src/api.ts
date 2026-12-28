import type { Answer, Dataset, DatasetSummary, Health, Ideas, Row, Turn } from './types'

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function call<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response

  try {
    response = await fetch(`/api${path}`, options)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError('The server could not be reached. Check that it is running.', 0)
  }

  if (response.status === 204) return undefined as T

  const body = await response.json().catch(() => null)

  if (!response.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : null
    throw new ApiError(
      detail ??
        (response.status === 422
          ? 'Check what you entered, then try again.'
          : 'The server had a problem. Try again.'),
      response.status,
    )
  }

  return body as T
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

export function askQuestion(id: string, question: string, turns: Turn[], signal: AbortSignal) {
  // Earlier answers make follow-up questions work
  const history = turns
    .filter((turn) => turn.answer?.status === 'ok')
    .slice(-4)
    .map((turn) => ({
      question: turn.question,
      answer: turn.answer!.answer.slice(0, 3000),
      sql: turn.answer!.results.at(-1)?.sql.slice(0, 4000) ?? null,
    }))

  return call<Answer>(`/datasets/${id}/ask`, json({ question, history }, signal))
}

export const findIdeas = (id: string, goal: string, signal: AbortSignal) =>
  call<Ideas>(`/datasets/${id}/ideas`, json({ goal }, signal))
