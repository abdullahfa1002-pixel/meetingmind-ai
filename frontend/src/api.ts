import axios from 'axios'

const apiOrigin = (import.meta.env.VITE_API_ORIGIN ?? '').replace(/\/+$/, '')
export const BASE = `${apiOrigin}/api/v1`
export const recordingFormats = '.mp3,.wav,.m4a,.mp4,.webm,.ogg,.flac,.aac,.mov,.mkv'
export const api = axios.create({ baseURL: BASE, withCredentials: Boolean(apiOrigin) })
const readApi = axios.create({ baseURL: BASE, withCredentials: Boolean(apiOrigin), timeout: 12000 })
const transient = (error: unknown) => axios.isAxiosError(error) && (!error.response
  || [502, 503, 504].includes(error.response.status))
export const workspaceSignIn = (error: unknown) =>
  axios.isAxiosError(error) && error.response?.status === 401 ? `${apiOrigin}/access` : null

export async function get<T>(path: string): Promise<T> {
  for (const delay of [250, 500]) {
    try { return (await readApi.get<T>(path)).data }
    catch (error) {
      if (!transient(error)) throw error
      await new Promise(resolve => window.setTimeout(resolve, delay))
    }
  }
  return (await readApi.get<T>(path)).data
}

export function errorMessage(error: unknown) {
  if (axios.isAxiosError(error)) {
    const detail: unknown = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) return detail.map(item => item.msg).join(' ')
    if (transient(error)) return 'The MeetingMind backend is temporarily unavailable. Recordings, search, and AI reports need an active connection.'
    if (!error.response) return 'Could not reach the server. Check that the backend is running.'
  }
  return error instanceof Error ? error.message : 'That action could not be completed.'
}

export const statuses = ['Pending', 'In Progress', 'Completed'] as const
export type Status = typeof statuses[number]
export const outputLanguages = [
  ['mixed', 'Original mixed language'], ['roman', 'Roman Urdu'], ['en', 'English'], ['original', 'Original transcript'],
] as const
export type OutputLanguage = typeof outputLanguages[number][0]
export const contentTypes = [
  ['auto', 'Detect automatically'], ['meeting', 'Meeting'], ['lecture', 'University lecture'],
  ['conversation', 'General conversation'],
  ['interview', 'Interview'], ['podcast', 'Podcast'], ['training', 'Training session'],
  ['seminar', 'Seminar'], ['presentation', 'Presentation'],
] as const
export type ContentType = typeof contentTypes[number][0]
export type Evidence = { segment_id?: number; start: number; end: number; text: string; original?: string; uncertain?: boolean }
export type Segment = Evidence & { id: number }
export type Job = { status: string; stage: string; error: string | null; elapsed?: number; started_at?: string | null;
  cancel_requested?: boolean; timings?: Record<string, number | boolean> }
export type Meeting = {
  id: string; title: string; date: string; duration: number; language: string | null; demo: boolean;
  participants: string[]; media: string | null; job: Job
  output_language?: OutputLanguage; processing_mode?: string; content_type?: ContentType
}
export type LanguageOption = { id: string; label: string }
export type Task = {
  id: number; meeting_id: string; title: string; description: string; assignee: string | null
  deadline: string | null; deadline_text: string | null; priority: string; status: Status; evidence: Evidence | null
  start_date?: string | null; start_text?: string | null
}
export type Minutes = {
  content_type?: ContentType; title?: string; overview?: string;
  interview_exchanges?: Evidence[];
  definitions?: Evidence[]; explanations?: Evidence[]; examples?: Evidence[]; takeaways?: Evidence[];
  progression?: { term: string; evidence: Evidence }[];
  quick: Evidence[]; sections: { start: number; end: number; topics: string[]; items: Evidence[] }[];
  discussion: Evidence[]; agenda: Evidence[]; problems: Evidence[]; solutions: Evidence[]; conclusions: Evidence[];
  coverage: { chunks: number; covered_segments: number; total_segments: number };
}
export type Details = Meeting & {
  summary: { text: string; mode: string; topics: string[]; highlights: Evidence[]; questions: Evidence[];
    next_meeting: Evidence[]; structured?: Minutes } | null
  tasks: Task[]; decisions: { id: number; evidence: Evidence }[]; keywords: { term: string; count: number }[]
}
export type Settings = {
  language: string; whisper_model: string; device: string; assistant_model: string; storage: string; max_upload: number
  cpu_threads: number; source_languages?: LanguageOption[]; generation_languages?: LanguageOption[]
}
export const languageLabel = (code: string | null | undefined) => {
  if (!code) return '—'
  if (code === 'mixed') return 'Mixed languages'
  try { return new Intl.DisplayNames(['en'], { type: 'language' }).of(code) ?? code }
  catch { return code }
}
export type Chat = { id: number; question: string; answer: string; evidence: Evidence[]; mode: string }
export const stamp = (seconds: number) => {
  const whole = Math.max(0, Math.floor(seconds))
  const minutes = String(Math.floor(whole / 60) % 60).padStart(2, '0')
  const remaining = String(whole % 60).padStart(2, '0')
  return whole >= 3600 ? `${Math.floor(whole / 3600)}:${minutes}:${remaining}` : `${minutes}:${remaining}`
}
export const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10)
export const dateLabel = (date: string) => new Date(date + 'T00:00:00').toLocaleDateString(undefined, {
  day: 'numeric', month: 'short', year: 'numeric',
})
export const active = (job: Job) => ['queued', 'running'].includes(job.status)
