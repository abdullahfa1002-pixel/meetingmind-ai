import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Sparkles } from 'lucide-react'
import { api, BASE, get, stamp, type Evidence, type OutputLanguage } from './api'
import { Badge, Busy, ErrorBox, Source, useAction } from './components'

type Purpose = 'report' | 'assistant' | 'study'
type Provider = { id: string; label: string; external: boolean; configured: boolean; model: string }
type Passage = { paragraph: string; sources: Evidence[] }
type Note = Passage & { kind: string; title: string }
type Proposal = { original_phrase: string; replacement: string; corrected: string; reason: string; source: Evidence }
type Card = { question: string; answer: string; choices: string[]; sources: Evidence[];
  answer_index?: number | null; explanation?: string; difficulty?: string; topic?: string; origin?: string }
type Result = {
  title?: string; overview?: Passage[]; overview_origin?: string; topics?: { title: string; notes: Note[] }[];
  corrections?: Proposal[]; answer?: string; general_knowledge?: string; sources?: Evidence[];
  retrieval?: string; cards?: Card[];
  requested?: number; limitation?: string; extractive_evidence?: Evidence[];
  extractive_topics?: { term: string; source: Evidence; section: number }[];
  coverage?: { chunks: number; processed_segments: number; cited_segments: number;
    cited_thirds: number[]; uncited_windows: { start: number; end: number }[]; invalid_responses?: number };
  topic_audit?: { range: string; concepts: { term: string; represented: boolean; source: Evidence }[] }[];
}
type Generation = {
  id: number; status: string; provider: string; model: string; language: string; prompt: string;
  processed: number; total: number; elapsed: number; error: string | null; result: Result | null;
  current_validation?: boolean;
  stage?: string; study_kind?: string;
  diagnostics?: { seconds: Record<string, number>; rejections: Record<string, number>;
    backend_peak_sample_mib: number; runner_peak_sample_mib: number };
}

const baseLanguages = [['mixed', 'Original mixed language'], ['roman', 'Roman Urdu'], ['en', 'English']]
const studyTypes = ['mcq', 'short questions', 'long questions', 'flashcards', 'true/false', 'exam revision notes',
  'concept explanation', 'quiz']
const busy = (state: string) => ['queued', 'running'].includes(state)

export function generationPreference() {
  try {
    return JSON.parse(localStorage.getItem('meetingmind.generation') || '{}') as { provider?: string; model?: string }
  } catch {
    return {}
  }
}

export function Intelligence({ path, policy, purpose, ready, seek, suggestions = [], sourceLanguage }: {
  path: string; policy: OutputLanguage; purpose: Purpose; ready: boolean;
  seek: (item: Evidence) => void; suggestions?: string[]; sourceLanguage?: string | null;
}) {
  const [providerId, setProviderId] = useState(() => generationPreference()?.provider || '')
  const [modelOverride, setModelOverride] = useState(() => generationPreference()?.model || '')
  const [languageOverride, setLanguageOverride] = useState('')
  const [consent, setConsent] = useState(false)
  const [corrections, setCorrections] = useState(false)
  const [general, setGeneral] = useState(false)
  const [prompt, setPrompt] = useState('')
  const [studyKind, setStudyKind] = useState(studyTypes[0])
  const [count, setCount] = useState(5)
  const [difficulty, setDifficulty] = useState('medium')
  const [detailLevel, setDetailLevel] = useState('standard')
  const [complexity, setComplexity] = useState('standard')
  const [followup, setFollowup] = useState<number>()
  const [selected, setSelected] = useState<number>()
  const action = useAction()
  const endpoint = `${path}/generations`
  const providers = useQuery({ queryKey: ['generation-providers'], queryFn: () => get<Provider[]>('/generation/providers') })
  const provider = providers.data?.find(item => item.id === providerId)
  const languageSettings = useQuery({ queryKey: ['generation-language-options'],
    queryFn: () => get<{ generation_languages?: { id: string; label: string }[] }>('/settings') })
  const languages = [...baseLanguages, ...(languageSettings.data?.generation_languages ?? [])
    .filter(item => item.id !== 'en').map(item => [item.id, item.label])]
  useEffect(() => {
    try { localStorage.setItem('meetingmind.generation', JSON.stringify({ provider: providerId, model: modelOverride })) }
    catch { /* The current tab still retains its selection when browser storage is unavailable. */ }
  }, [providerId, modelOverride])
  const connection = useQuery({
    queryKey: ['generation-models', providerId], enabled: false, retry: false,
    queryFn: () => get<{ status: string; models: string[] }>(`/generation/providers/${providerId}/models`),
  })
  const history = useQuery({ queryKey: ['generations', path, purpose], enabled: ready,
    queryFn: () => get<Generation[]>(`${endpoint}?purpose=${purpose}`) })
  const id = selected ?? history.data?.[0]?.id
  const detail = useQuery({ queryKey: ['generation', path, id], enabled: id !== undefined,
    queryFn: () => get<Generation>(`${endpoint}/${id}`),
    refetchInterval: query => query.state.data && busy(query.state.data.status) ? 1400 : false })
  const run = detail.data
  const language = languageOverride || (sourceLanguage && !['en', 'ur', 'mixed'].includes(sourceLanguage)
    && languages.some(([code]) => code === sourceLanguage) ? sourceLanguage : policy === 'original' ? 'mixed' : policy)
  const title = { report: 'Generative notes', assistant: 'Generative assistant', study: 'Generative study tools' }[purpose]

  async function submit() {
    const response = await action.run(() => api.post<Generation>(endpoint, {
      provider: providerId, model: modelOverride.trim() || null, purpose, language, allow_external: consent,
      corrections: purpose === 'report' && corrections, general_knowledge: purpose === 'assistant' && general,
      prompt, study_kind: studyKind, count, difficulty, detail: detailLevel, complexity, previous_id: followup ?? null,
    }), undefined, false)
    setConsent(false)
    if (response) {
      setSelected(response.data.id)
      void history.refetch()
      if (id === response.data.id) void detail.refetch()
    }
  }

  return <section className="panel stack">
    <div className="panel-head"><h2 className="actions"><Sparkles size={19} /> {title}</h2></div>
    {!ready && <p className="notice">Saved transcript analysis is required before generating.</p>}
    {providers.error && <ErrorBox error={providers.error} retry={() => void providers.refetch()} />}
    <form className="stack" onSubmit={(event: FormEvent<HTMLFormElement>) => {
      event.preventDefault()
      void submit()
    }}>
      <div className="form-grid">
        <label>Provider<select required value={providerId} onChange={event => {
          setProviderId(event.target.value)
          setConsent(false)
          setModelOverride('')
        }}><option value="">Choose a provider</option>
          {providers.data?.map(item => <option key={item.id} value={item.id} disabled={!item.configured}>
            {item.label}{item.configured ? '' : ' (backend configuration required)'}
          </option>)}</select></label>
        {provider && <label>Model<input value={modelOverride} onChange={event => {
          setModelOverride(event.target.value)
          setConsent(false)
        }} placeholder={provider.model} maxLength={120} list="generation-models" /></label>}
        <datalist id="generation-models">{connection.data?.models.map(item => <option key={item} value={item} />)}</datalist>
        <label>Generation language<select value={language} onChange={event => {
          setLanguageOverride(event.target.value)
          setConsent(false)
        }}>{languages.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        {purpose !== 'study' && <>
          <label>Length<select value={detailLevel} onChange={event => { setDetailLevel(event.target.value); setConsent(false) }}>
            <option value="concise">Concise</option><option value="standard">Standard</option><option value="detailed">Detailed</option>
          </select></label>
          <label>Explanation style<select value={complexity} onChange={event => { setComplexity(event.target.value); setConsent(false) }}>
            <option value="plain">Plain language</option><option value="standard">Standard</option><option value="technical">Technical</option>
          </select></label>
        </>}
        {purpose === 'study' && <label>Study activity<select value={studyKind} onChange={event => {
          setStudyKind(event.target.value)
          setConsent(false)
        }}>
          {studyTypes.map(item => <option key={item} value={item}>{item === 'mcq' ? 'MCQs' : item}</option>)}
        </select></label>}
        {purpose === 'study' && <>
          <label>Number of items<input type="number" min={1} max={20} required value={count || ''} onChange={event => {
            setCount(Number(event.target.value))
            setConsent(false)
          }} /></label>
          <label>Difficulty<select value={difficulty} onChange={event => {
            setDifficulty(event.target.value)
            setConsent(false)
          }}>{['easy', 'medium', 'hard'].map(item => <option key={item}>{item}</option>)}</select></label>
        </>}
      </div>
      {provider?.configured && <div className="actions"><button type="button" disabled={connection.isFetching}
        onClick={() => void connection.refetch()}>Test connection and list models</button>
        {connection.data && <span role="status">Connected · {connection.data.models.length} models</span>}
        {connection.error && <ErrorBox error={connection.error} />}
      </div>}
      <label>{purpose === 'assistant' ? 'Question' : 'Focus topic (optional)'}
        <input required={purpose === 'assistant'} minLength={purpose === 'assistant' ? 3 : undefined} maxLength={1000}
          value={prompt} onChange={event => { setPrompt(event.target.value); setConsent(false) }} /></label>
      {followup && <p>Following up on saved answer {followup} <button type="button" onClick={() => {
        setFollowup(undefined)
        setConsent(false)
      }}>Start new question</button></p>}
      {purpose === 'assistant' && suggestions.length > 0 && <div className="actions">{suggestions.map(item =>
        <button type="button" key={item} onClick={() => {
          setPrompt(item)
          setConsent(false)
          if (item.includes('simple Roman Urdu')) setLanguageOverride('roman')
        }}>{item}</button>)}</div>}
      {purpose === 'report' && <label className="inline-check"><input type="checkbox" checked={corrections}
        onChange={event => { setCorrections(event.target.checked); setConsent(false) }} /> Suggest technical transcript corrections for review</label>}
      {purpose === 'assistant' && <label className="inline-check"><input type="checkbox" checked={general}
        onChange={event => { setGeneral(event.target.checked); setConsent(false) }} /> Include separately labeled general knowledge</label>}
      {provider?.external && <label className="inline-check"><input type="checkbox" required checked={consent}
        onChange={event => setConsent(event.target.checked)} /> Allow {provider.label} to receive
        {purpose === 'report' ? ' this transcript' : ' relevant transcript excerpts and my request'} for this operation</label>}
      <div className="actions"><button className="primary" disabled={!ready || !provider?.configured || action.busy || (provider.external && !consent)}>
        {action.busy ? <Busy /> : <Sparkles size={16} />} {purpose === 'report' ? 'Generate report' : purpose === 'study' ? 'Generate study material' : 'Generate answer'}
      </button></div>
    </form>
    {history.data && history.data.length > 1 && <label>Saved {purpose === 'report' ? 'reports' : 'requests'}
      <select value={id ?? ''} onChange={event => {
        setSelected(Number(event.target.value))
        setConsent(false)
      }}>
        {history.data.map(item => <option key={item.id} value={item.id}>{item.model} · {item.language} · {item.id === run?.id ? run.status : item.status}
          {item.current_validation === false ? ' · earlier evidence checks' : ''}
          {item.prompt ? ` · ${item.prompt.slice(0, 60)}` : ''}</option>)}
      </select></label>}
    {detail.error && <ErrorBox error={detail.error} retry={() => void detail.refetch()} />}
    {run && <div className="stack">
      <div className="actions" role="status"><Badge status={`${run.provider} · ${run.model} · ${run.language}`} />
        <span>{run.stage ?? run.status}{run.total > 0 ? ` · ${run.processed}/${run.total} ${purpose === 'study' ? 'items' : 'processed'}` : ''} · {run.elapsed}s</span>
        {busy(run.status) && <><Busy /><button disabled={action.busy} onClick={async () => {
          await action.run(() => api.post(`${endpoint}/${run.id}/cancel`), undefined, false)
          void detail.refetch()
          void history.refetch()
        }}>Cancel</button></>}
        {run.current_validation && (['failed', 'cancelled'].includes(run.status) || run.status === 'partial' &&
          (purpose === 'report' || purpose === 'study' && run.processed < run.total)) && <button
          disabled={action.busy || (providers.data?.some(item => item.id === run.provider && item.external) &&
            (providerId !== run.provider || !consent))}
          onClick={async () => {
            await action.run(() => api.post(`${endpoint}/${run.id}/retry`, { allow_external: providerId === run.provider && consent }))
            setConsent(false)
            void detail.refetch()
            void history.refetch()
          }}>{run.status === 'partial' ? 'Retry missing items' : 'Retry this request'}</button>}
        {purpose === 'report' && run.result && ['ready', 'partial'].includes(run.status) && <a className="button" href={`${BASE}${endpoint}/${run.id}/download`}>
          <Download size={16} /> Download notes</a>}
        {purpose === 'assistant' && run.result && ['ready', 'partial'].includes(run.status) && <button onClick={() => {
          setFollowup(run.id); setPrompt(''); setConsent(false)
        }}>Ask a follow-up</button>}
        {purpose === 'study' && !!run.result?.cards?.length && <>
          <a className="button" href={`${BASE}${endpoint}/${run.id}/study.csv`}>Export CSV</a>
          <a className="button" href={`${BASE}${path}/export/pdf?study_run=${run.id}&output_language=${policy}`}>Export study PDF</a>
          <button onClick={() => void action.run(async () => {
            await navigator.clipboard.writeText(run.result?.cards?.map(card =>
              [card.question, ...card.choices, card.answer, card.explanation].filter(Boolean).join('\n')).join('\n\n') || '')
          }, 'Study material copied')}>Copy study material</button>
        </>}
      </div>
      {run.result && run.current_validation === false && <p className="notice">
        This result used earlier evidence checks. Generate again for the current checks.
      </p>}
      {run.error && <p role="alert">{run.error}</p>}
      {run.result && <GeneratedContent key={run.id} result={run.result} seek={seek}
        quiz={['quiz', 'mcq', 'true/false'].includes(run.study_kind ?? '')} />}
      {run.diagnostics && <details><summary>Generation diagnostics</summary>
        <p>{Object.entries(run.diagnostics.seconds).map(([label, value]) => `${label} ${value}s`).join(' · ')}</p>
        <p>Backend peak sampled memory {run.diagnostics.backend_peak_sample_mib} MiB
          {!!run.diagnostics.runner_peak_sample_mib && ` · Runner ${run.diagnostics.runner_peak_sample_mib} MiB`}</p>
        <ul>{Object.entries(run.diagnostics.rejections).map(([label, value]) => <li key={label}>{label.replaceAll('_', ' ')} · {value}</li>)}</ul>
      </details>}
    </div>}
  </section>
}

function GeneratedContent({ result, seek, quiz }: { result: Result; seek: (item: Evidence) => void; quiz: boolean }) {
  const [picks, setPicks] = useState<Record<number, number>>({})
  const [reveal, setReveal] = useState(false)
  function citations(sources: Evidence[]) {
    return sources.length > 0 && <details><summary>Transcript sources</summary>
      {sources.map((source, index) => <Source key={`${source.segment_id}-${index}`} item={source} onSeek={seek} />)}
    </details>
  }
  function block(text: ReactNode, sources: Evidence[]) {
    return <><p dir="auto">{text}</p>{citations(sources)}</>
  }
  return <div className="stack">
    {result.title && <h2 dir="auto">{result.title}</h2>}
    {result.coverage && <div>
      <p>{result.coverage.processed_segments} transcript segments reviewed in {result.coverage.chunks} chunks.
        {' '}{result.coverage.cited_segments} segments cited across {result.coverage.cited_thirds.length} of 3 time ranges.</p>
      {Boolean(result.coverage.invalid_responses) && <p>{result.coverage.invalid_responses} provider responses could not be parsed.</p>}
      {result.coverage.uncited_windows.length > 0 && <details><summary>Ranges without validated notes</summary>
        <ul>{result.coverage.uncited_windows.map((window, index) =>
          <li key={index}>{stamp(window.start)} to {stamp(window.end)}</li>)}</ul></details>}
      {(result.coverage.uncited_windows.length > 0 || result.coverage.cited_thirds.length < 3) &&
        <p className="notice">Some parts of the recording have no validated notes. Review the listed ranges in the transcript or try a different model.</p>}
    </div>}
    {result.topic_audit && <details><summary>Topic coverage check</summary>
      <p>Checks whether frequent source concepts appear in notes cited within each section.</p>
      {result.topic_audit.map(group => <div key={group.range}><h3>{group.range}</h3>
        <ul>{group.concepts.map(item => <li key={item.term}>
          <button type="button" title="Jump to cited audio" onClick={() => seek(item.source)}>{stamp(item.source.start)}</button>
          {' '}{item.term} · {item.represented ? 'Found in notes' : 'Review source'}
        </li>)}</ul></div>)}
    </details>}
    {result.overview?.length === 0 && <p className="notice">The final overview did not pass validation. The available topic notes follow.</p>}
    {result.overview_origin === 'validated_note_selection' && <p className="notice">Overview assembled from validated topic notes. The synthesized overview did not pass evidence checks.</p>}
    {result.overview?.map((item, index) => <div key={index}>{block(item.paragraph, item.sources)}</div>)}
    {result.topics?.map((topic, index) => <section key={index} className="panel stack compact">
      <h3 dir="auto">{topic.title}</h3>
      {topic.notes.map((note, noteIndex) => <article key={noteIndex}>
        <Badge status={note.kind} />{block(note.paragraph, note.sources)}
      </article>)}
    </section>)}
    {Boolean(result.corrections?.length) && <section className="panel stack compact">
      <h3>Suggested transcript corrections</h3>
      {result.corrections?.map((proposal, index) => <article key={index}>
        <p><strong>{proposal.original_phrase} → {proposal.replacement}</strong> · Review against audio</p>
        <p dir="auto">{proposal.corrected}</p><p>{proposal.reason}</p><Source item={proposal.source} onSeek={seek} />
      </article>)}
    </section>}
    {result.retrieval && <Badge status={result.retrieval} />}
    {result.answer && <section><h3>Transcript-based answer</h3>{block(result.answer, result.sources ?? [])}</section>}
    {result.limitation && <p className="notice">{result.limitation}</p>}
    {!!result.extractive_evidence?.length && <section><h3>Related transcript excerpts</h3>
      {result.extractive_evidence.map(item => <Source key={item.segment_id} item={item} onSeek={seek} />)}
    </section>}
    {!!result.extractive_topics?.length && <details open={!result.overview?.length}><summary>Transcript topic index</summary>
      {result.extractive_topics.map((item, index) => <article key={index}><h3>{item.term}</h3>
        <Source item={item.source} onSeek={seek} /></article>)}
    </details>}
    {result.general_knowledge && <section className="panel"><h3>General knowledge</h3><p dir="auto">{result.general_knowledge}</p></section>}
    {result.requested && <p>{result.cards?.length ?? 0} of {result.requested} items available</p>}
    {quiz && !!result.cards?.some(card => card.choices.length > 0) && <div className="actions" role="status">
      <span>Score {result.cards.filter((card, index) => picks[index] !== undefined &&
        picks[index] === (card.answer_index ?? card.choices.indexOf(card.answer))).length} / {Object.keys(picks).length} answered</span>
      <button onClick={() => { setPicks({}); setReveal(false) }}>Retry quiz</button>
      <button onClick={() => setReveal(!reveal)}>{reveal ? 'Hide answers' : 'Reveal answers'}</button>
    </div>}
    {result.cards?.map((card, index) => <article key={index} className="panel">
      <h3 dir="auto">{card.question}</h3>
      {(card.origin === 'extractive' || card.difficulty || card.topic) && <small>
        {[card.origin === 'extractive' ? 'Transcript exercise' : '', card.difficulty, card.topic].filter(Boolean).join(' · ')}
      </small>}
      {card.choices.length > 0 && <div className="actions">{card.choices.map((choice, option) =>
        quiz ? <button key={choice} disabled={picks[index] !== undefined} onClick={() =>
          setPicks({ ...picks, [index]: option })}>{choice}</button> : <span key={choice}>{choice}</span>)}</div>}
      {quiz && picks[index] !== undefined && <p role="status">{
        picks[index] === (card.answer_index ?? card.choices.indexOf(card.answer)) ? 'Correct' : 'Incorrect'}</p>}
      {quiz && (reveal || picks[index] !== undefined) ? block(card.answer + (card.explanation ? ` · ${card.explanation}` : ''), card.sources)
        : !quiz && <details><summary>Show answer</summary>{block(card.answer + (card.explanation && card.explanation !== card.answer ? ` · ${card.explanation}` : ''), card.sources)}</details>}
    </article>)}
  </div>
}
