import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, CalendarDays, Clock3, Copy, Download, Languages, Pencil, Plus, RefreshCw, Send, Sparkles, Users } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { active, api, BASE, contentTypes, dateLabel, get, outputLanguages, stamp, type Chat,
  type ContentType, type Details, type Evidence, type Job, type OutputLanguage, type Segment } from './api'
import { Badge, Busy, Empty, ErrorBox, Loading, Modal, PageHead, Source, useAction } from './components'
import { TaskForm, TaskList } from './tasks'
import { Intelligence } from './intelligence'

const tabs = [
  ['overview', 'Quick Summary'], ['detailed', 'Detailed Summary'], ['minutes', 'Complete Meeting Minutes'],
  ['generative', 'Generative Notes'], ['study', 'Study Tools'], ['transcript', 'Transcript'], ['tasks', 'Action items'],
  ['decisions', 'Decisions'], ['keywords', 'Keywords'], ['assistant', 'AI assistant'],
]
const stages = ['Preparing audio', 'Transcribing speech', 'Saving original transcript', 'Preparing Roman Urdu',
  'Extracting action items and topics', 'Identifying decisions and deadlines', 'Building structured report', 'Saving meeting report']
const timingLabels = {
  media_preprocessing: 'Audio preparation', model_loading: 'Whisper initialization', speech_recognition: 'Speech recognition',
  romanization: 'Roman Urdu conversion', keywords: 'Keyword extraction', action_extraction: 'Action extraction',
  summarization: 'Report analysis', database_read: 'Database read', transcript_write: 'Save transcript',
  database_write: 'Save report', embedding_model_load: 'Load embedding model', embedding_generation: 'Embedding generation',
  embedding_index_write: 'Save search index', process_peak_mib: 'Process peak RAM',
  system_ram_percent: 'System RAM sampled',
}

export function MeetingPage() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') ?? 'overview'
  const [rename, setRename] = useState(false)
  const [createTask, setCreateTask] = useState(false)
  const [jump, setJump] = useState<Evidence>()
  const [output, setOutput] = useState<OutputLanguage>()
  const [includeTranscript, setIncludeTranscript] = useState(false)
  const action = useAction()
  const preferenceAction = useAction()
  const path = `/meetings/${id}`
  const meeting = useQuery({
    queryKey: ['meeting', id], queryFn: () => get<Details>(`${path}?output_language=mixed`),
    refetchInterval: query => query.state.data && active(query.state.data.job) ? 1100 : false,
  })
  const supportsUrduViews = !meeting.data?.language || ['ur', 'en', 'mixed'].includes(meeting.data.language)
  const policy = supportsUrduViews ? output ?? meeting.data?.output_language ?? 'mixed' : 'original'
  const translated = useQuery({
    queryKey: ['meeting-output', id, policy, meeting.data?.job.status],
    queryFn: () => get<Details>(`${path}?output_language=${policy}`),
    enabled: Boolean(meeting.data) && ['en', 'original'].includes(policy) && !active(meeting.data!.job),
  })
  const data = translated.data ?? meeting.data
  const select = (value: string) => setParams(value === 'overview' ? {} : { tab: value })
  const seek = (source: Evidence) => { setJump(source); select('transcript') }
  if (meeting.isPending) return <Loading />
  if (meeting.error || !data) return <ErrorBox error={meeting.error} retry={() => void meeting.refetch()} />
  const running = active(data.job)
  const type = data.summary?.structured?.content_type ?? 'meeting'
  const [subject, related] = (data.summary?.topics ?? []).filter(topic => topic.length >= 5)
  const lectureQuestions = [
    subject ? `${subject} kya hota hai?` : 'Lecture ka main topic kya tha?',
    'What topics were discussed in this lecture?',
    ...(subject && related ? [`What is the difference between ${subject} and ${related}?`] : []),
    'What comparisons and examples did the lecturer discuss?',
    'Explain this lecture in simple Roman Urdu.',
  ]
  const typeLabel = contentTypes.find(([value]) => value === type)?.[1]
  const exportQuery = `?output_language=${policy}${includeTranscript ? '&include_transcript=true' : ''}`
  const pdfView = tab === 'overview' ? 'quick' : tab === 'detailed' ? 'detailed' : 'complete'
  return <>
    <Link className="back-link" to="/meetings"><ArrowLeft size={16} /> All meetings</Link>
    <PageHead title={data.title} description={`${dateLabel(data.date)} · ${data.demo ? 'Demo meeting' : typeLabel}`}>
      <button title="Rename meeting" onClick={() => setRename(true)}><Pencil size={16} /> Rename</button>
      <a className="button primary" href={`${BASE}${path}/export/pdf${exportQuery}&view=${pdfView}`}><Download size={17} /> Export PDF</a>
    </PageHead>
    <div className="panel meeting-preferences">
      <label>Output language<select value={policy} disabled={preferenceAction.busy} onChange={event => {
        const language = event.target.value as OutputLanguage
        setOutput(language)
        void preferenceAction.run(() => api.patch(path, { output_language: language }), undefined, false)
      }}>
        {outputLanguages.filter(([value]) => supportsUrduViews || value === 'original').map(([value, label]) => <option value={value} key={value}>{label}</option>)}
      </select></label>
      {!data.demo && <label>Content type<select value={data.content_type ?? 'auto'} disabled={running || preferenceAction.busy}
        onChange={event => {
          const content_type = event.target.value as ContentType
          void preferenceAction.run(() => api.patch(path, { content_type }), 'Content type updated')
        }}>{contentTypes.map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>}
      <label className="inline-check"><input type="checkbox" checked={includeTranscript} onChange={event => setIncludeTranscript(event.target.checked)} /> Include transcript in PDF</label>
    </div>
    {translated.fetchStatus === 'fetching' && policy === 'en' && <div className="notice" role="status">Preparing local English translation…</div>}
    {translated.error && <ErrorBox error={translated.error} retry={() => void translated.refetch()} />}
    {running && <section className="panel stack compact" aria-live="polite">
      <div className="panel-head"><div className="actions"><Busy /><h2>{data.job.stage}</h2><Elapsed job={data.job} /></div>
        <button disabled={action.busy || data.job.cancel_requested} onClick={() =>
          void action.run(() => api.post(`${path}/cancel`), 'Cancellation requested')}>
          {data.job.cancel_requested ? 'Cancelling…' : 'Cancel processing'}</button></div>
      <progress aria-label="Meeting processing" />
      <ol className="stages">{stages.map(stage => <li key={stage} aria-current={data.job.stage === stage ? 'step' : undefined}>{stage}</li>)}</ol>
      <small>First use may download model weights before processing continues.</small>
    </section>}
    {(data.job.error || data.job.status === 'cancelled') && <div className={data.job.error ? 'error-box' : 'notice'} role="status">
      <span>{data.job.error ?? 'Processing was cancelled.'} </span>
      <button disabled={action.busy} onClick={() => void action.run(() => api.post(`${path}/retry`), 'Processing queued')}>Resume processing</button></div>}
    {data.job.status === 'edited' && <div className="notice">The transcript has been edited. Regenerate to update the summary, tasks, and assistant evidence.</div>}
    {data.job.timings && <details className="panel"><summary>Processing timings</summary><dl className="timing-grid">
      {Object.entries(timingLabels).flatMap(([key, label]) => {
        const value = data.job.timings?.[key]
        if (typeof value !== 'number') return []
        const unit = key === 'process_peak_mib' ? ' MiB' : key === 'system_ram_percent' ? '%' : ' s'
        return <div key={key}><dt>{label}</dt><dd>{value.toLocaleString()}{unit}</dd></div>
      })}
      {data.job.timings.transcription_cache_hit && <div><dt>Transcription</dt><dd>Reused</dd></div>}
    </dl></details>}
    <nav className="tabs" aria-label="Meeting sections">
      {tabs.filter(([value]) => (type === 'lecture' || value !== 'study') &&
        (type === 'meeting' || !['tasks', 'decisions'].includes(value)))
        .map(([value, title]) => <button key={value} aria-current={tab === value ? 'page' : undefined} onClick={() => select(value)}>
          {value === 'minutes' && type !== 'meeting' ? 'Complete Notes' : title}</button>)}
    </nav>
    {tab === 'overview' && <Overview meeting={data} seek={seek}
      exportLink={`${BASE}${path}/export/minutes${exportQuery}&view=quick`} />}
    {(tab === 'detailed' || tab === 'minutes') && <SummaryView kind={tab} meeting={data} seek={seek}
      exportLink={`${BASE}${path}/export/minutes${exportQuery}&view=${tab === 'detailed' ? 'detailed' : 'complete'}`} />}
    {type === 'lecture' && tab === 'detailed' && <Revision path={path} policy={policy} seek={seek} />}
    {tab === 'generative' && <Intelligence key={`${id}-report`} path={path} policy={policy} purpose="report" sourceLanguage={data.language}
      ready={data.job.status === 'ready'} seek={seek} />}
    {tab === 'study' && type === 'lecture' && <>
      <Intelligence key={`${id}-study`} path={path} policy={policy} purpose="study" sourceLanguage={data.language}
        ready={data.job.status === 'ready'} seek={seek} />
      <Revision path={path} policy={policy} seek={seek} />
    </>}
    {tab === 'transcript' && <Transcript key={id} meeting={data} path={path} jump={jump} policy={policy}
      focusSegment={Number(params.get('segment')) || undefined} />}
    {tab === 'tasks' && <section className="panel"><div className="panel-head"><h2>Action items</h2><div className="actions">
      <a className="button" href={`${BASE}${path}/export/csv${exportQuery}`}><Download size={16} /> CSV</a>
      <button className="primary" onClick={() => setCreateTask(true)}><Plus size={16} /> Add task</button>
    </div></div><TaskList meetingId={data.id} tasks={data.tasks} onSeek={seek} /></section>}
    {tab === 'decisions' && <section className="panel"><h2>Decisions</h2>
      {data.decisions.length ? data.decisions.map(item => <Source key={item.id} item={item.evidence} onSeek={seek} />) :
        <Empty title="No decisions recorded" />}</section>}
    {tab === 'keywords' && <section className="panel"><h2>Keywords</h2><div className="tag-list">
      {data.keywords.map(item => <span className="tag" key={item.term}>{item.term} <small>×{item.count}</small></span>)}
    </div>{!data.keywords.length && <Empty title="No keywords available" />}</section>}
    {tab === 'assistant' && <>
      <Intelligence key={`${id}-assistant`} path={path} policy={policy} purpose="assistant" sourceLanguage={data.language}
        ready={data.job.status === 'ready'} seek={seek} suggestions={type === 'lecture' ? lectureQuestions : []} />
      {type === 'lecture' && <div className="actions"><button onClick={() => select('study')}>
        Generate revision questions from this lecture
      </button></div>}
      <Assistant key={id} path={path} policy={policy} ready={data.job.status === 'ready'} seek={seek}
        lecture={type === 'lecture'} suggestions={type === 'lecture' ? lectureQuestions :
          ['What tasks were assigned?', 'Kon se decisions liye gaye?', 'Next meeting kab hai?']} />
    </>}
    {createTask && <TaskForm meetingId={data.id} close={() => setCreateTask(false)} />}
    {rename && <Modal title="Rename meeting" close={() => setRename(false)}>
      <form className="stack" onSubmit={async event => {
        event.preventDefault()
        const title = new FormData(event.currentTarget).get('title')
        if (await action.run(() => api.patch(path, { title }), 'Meeting renamed')) setRename(false)
      }}>
        <label>Meeting title<input name="title" required maxLength={160} defaultValue={data.title} /></label>
        <div className="actions"><button type="button" onClick={() => setRename(false)}>Cancel</button><button className="primary" disabled={action.busy}>Save title</button></div>
      </form>
    </Modal>}
  </>
}

function Elapsed({ job }: { job: Job }) {
  const [clock, setClock] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const current = job.started_at && job.status === 'running' ? Math.max(0, clock - Date.parse(job.started_at)) / 1000 : 0
  return <small>{stamp((job.elapsed ?? 0) + current)} elapsed</small>
}

function Overview({ meeting, seek, exportLink }: { meeting: Details; seek: (item: Evidence) => void; exportLink: string }) {
  const action = useAction()
  const summary = meeting.summary
  const structured = summary?.structured
  const type = structured?.content_type ?? 'meeting'
  const label = { en: 'English', ur: 'Urdu', mixed: 'Mixed languages' }[meeting.language ?? ''] ?? meeting.language
  return <>
    <div className="panel metadata">
      <span><CalendarDays size={17} />{dateLabel(meeting.date)}</span><span><Clock3 size={17} />{stamp(meeting.duration)}</span>
      <span><Languages size={17} />{label ?? 'Language pending'}</span>
      {Boolean(meeting.job.elapsed) && !active(meeting.job) &&
        <span><Clock3 size={17} />Processed in {stamp(meeting.job.elapsed ?? 0)}</span>}
      {meeting.participants.length > 0 && <span><Users size={17} />{meeting.participants.join(', ')}</span>}
      {meeting.demo && <Badge status="Demo" />}
    </div>
    <section className="panel"><div className="panel-head"><h2>{type === 'lecture' ? 'Subject overview' :
      type === 'conversation' ? 'Conversation overview' : 'Executive summary'}</h2>{summary && <div className="actions">
      <Badge status={summary.mode} /><button onClick={() => void action.run(() => navigator.clipboard.writeText(summary.text),
        'Summary copied', false)}><Copy size={16} /> Copy</button>
      <a className="button" href={exportLink}><Download size={16} /> Download</a></div>}</div>
      {summary ? <>{type === 'lecture' && structured?.title && <strong>{structured.title}</strong>}
        <p dir="auto">{summary.text}</p><div className="tag-list">{summary.topics.map(topic => <span className="tag" key={topic}>{topic}</span>)}</div></> :
        <Empty title="Summary unavailable" />}
    </section>
    {Boolean(structured?.progression?.length) && <section className="panel"><h2>Topic progression and sources</h2>
      {structured?.progression?.map(({ term, evidence }) => <div key={term}><strong>{term}</strong>
        <Source item={evidence} onSeek={seek} /></div>)}</section>}
    <div className="split">
      <EvidencePanel title="Highlights" items={summary?.highlights} seek={seek} />
      {type === 'meeting' && <EvidencePanel title="Decisions" items={meeting.decisions.map(item => item.evidence)} seek={seek} />}
      <EvidencePanel title={type === 'lecture' ? 'Important questions' : 'Unresolved questions'} items={summary?.questions} seek={seek} />
      {type === 'interview' && <EvidencePanel title="Interview questions and responses" items={structured?.interview_exchanges} seek={seek} />}
      {type === 'meeting' && <EvidencePanel title="Next meeting" items={summary?.next_meeting} seek={seek} />}
      {type === 'lecture' && <EvidencePanel title="Key takeaways" items={structured?.takeaways} seek={seek} />}
    </div>
    {type === 'meeting' && <section className="panel"><div className="panel-head"><h2>Action items</h2><Link to="?tab=tasks">Open task manager</Link></div>
      {meeting.tasks.length ? <ul className="plain-list">{meeting.tasks.slice(0, 5).map(task => <li key={task.id}><strong>{task.title}</strong><small>{task.assignee ?? 'Unassigned'} · {task.deadline ? dateLabel(task.deadline) : task.deadline_text ?? 'Deadline not specified'}</small></li>)}</ul> :
        <Empty title="No action items recorded" />}</section>}
  </>
}

function SummaryView({ kind, meeting, seek, exportLink }: {
  kind: 'detailed' | 'minutes'; meeting: Details; seek: (item: Evidence) => void; exportLink: string
}) {
  const action = useAction()
  const summary = meeting.summary
  const report = summary?.structured
  if (!report) return <section className="panel"><Empty title={summary ?
    'Regenerate this transcript to create detailed minutes' : 'Meeting minutes are not available yet'}>
    <Link to="?tab=transcript">Open transcript</Link>
  </Empty></section>
  const type = report.content_type ?? 'meeting'
  const title = kind === 'minutes' ? (type === 'meeting' ? 'Complete Meeting Minutes' : 'Complete Notes') : 'Detailed Summary'
  const details = report.sections.map(section => ({
    title: `${stamp(section.start)} · ${section.topics.join(' / ') || 'Discussion'}`, items: section.items,
  }))
  const lecture = type === 'lecture' ? [
    { title: 'Definitions', items: report.definitions ?? [] }, { title: 'Explanations', items: report.explanations ?? [] },
    { title: 'Examples', items: report.examples ?? [] }, { title: 'Revision notes and key takeaways', items: report.takeaways ?? [] },
  ] : []
  const sections = (kind === 'minutes' ? [
    { title: 'Meeting overview', items: report.quick }, { title: 'Agenda', items: report.agenda },
    ...details, ...lecture, { title: 'Complete discussion', items: report.discussion },
    { title: 'Key decisions', items: meeting.decisions.map(item => item.evidence) },
    { title: 'Problems and unresolved issues', items: report.problems },
    { title: 'Proposed solutions', items: report.solutions },
    { title: 'Questions raised', items: summary.questions }, { title: 'Next meeting', items: summary.next_meeting },
    { title: 'Conclusions', items: report.conclusions },
  ] : [...details, ...lecture]).filter(section => section.items.length > 0)
  return <>
    <div className="panel panel-head"><div><h2>{title}</h2><small>{report.coverage.covered_segments} of {report.coverage.total_segments} transcript segments processed
      {' · '}{report.coverage.chunks} sections analyzed</small></div><div className="actions">
      <button onClick={() => void action.run(() => navigator.clipboard.writeText(sections.map(section =>
        [section.title, ...section.items.map(item => `[${stamp(item.start)}] ${item.text}`)].join('\n')
      ).concat(kind === 'minutes' ? meeting.tasks.map(task => `${task.title} · ${task.assignee ?? 'Unassigned'} · Due ${task.deadline ?? task.deadline_text ?? 'Not specified'}`) : []).join('\n\n')),
      'Summary copied', false)}><Copy size={16} /> Copy</button>
      <a className="button" href={exportLink}><Download size={16} /> Download minutes</a>
    </div></div>
    {sections.map((section, index) => <EvidencePanel key={index} {...section} seek={seek} />)}
    {kind === 'minutes' && type === 'meeting' && <section className="panel"><div className="panel-head"><h2>Action items</h2><Link to="?tab=tasks">Manage tasks</Link></div>
      <TaskList tasks={meeting.tasks} meetingId={meeting.id} onSeek={seek} /></section>}
  </>
}

function Revision({ path, policy, seek }: { path: string; policy: OutputLanguage; seek: (item: Evidence) => void }) {
  const [requested, setRequested] = useState(false)
  const result = useQuery({ queryKey: ['revision', path, policy], enabled: requested,
    queryFn: () => get<{ cards: { prompt: string; choices: string[]; answer: string | null; evidence: Evidence }[] }>(
      `${path}/revision?output_language=${policy}`) })
  return <section className="panel">
    <div className="panel-head"><h2>Revision questions</h2>
      {!requested && <button onClick={() => setRequested(true)}>Create questions</button>}</div>
    {requested && result.isPending && <Busy />}
    {result.error && <ErrorBox error={result.error} retry={() => void result.refetch()} />}
    {result.data?.cards.map((card, index) => <article key={index} className="chat-entry">
      <p>{card.prompt}</p>
      {card.choices.length > 0 && <ul>{card.choices.map(choice => <li key={choice}>{choice}</li>)}</ul>}
      <details><summary>Show answer and source</summary>{card.answer && <p>{card.answer}</p>}
        <Source item={card.evidence} onSeek={seek} /></details>
    </article>)}
    {result.data?.cards.length === 0 && <p className="muted">No timestamped study material was found.</p>}
  </section>
}

function EvidencePanel({ title, items, seek }: { title: string; items?: Evidence[]; seek: (item: Evidence) => void }) {
  return <section className="panel"><h2>{title}</h2>
    {items?.length ? items.map((item, index) => <Source key={index} item={item} onSeek={seek} />) : <p className="muted">Nothing recorded.</p>}
  </section>
}

export function Highlight({ text, search }: { text: string; search: string }) {
  if (!search.trim()) return <>{text}</>
  const escaped = Array.from(search.trim()).map(char => '\\^$.*+?()[]{}|'.includes(char) ? '\\' + char : char).join('')
  const parts = text.split(new RegExp(`(${escaped})`, 'gi'))
  return <>{parts.map((part, index) => index % 2 ? <mark key={index}>{part}</mark> : part)}</>
}

function Transcript({ meeting, path, jump, policy, focusSegment }: {
  meeting: Details; path: string; jump?: Evidence; policy: OutputLanguage; focusSegment?: number
}) {
  const [view, setView] = useState<OutputLanguage>()
  const language = view ?? policy
  const query = useQuery({ queryKey: ['transcript', meeting.id, language, meeting.job.status],
    queryFn: () => get<Segment[]>(`${path}/transcript?output_language=${language}`),
    refetchInterval: active(meeting.job) ? 1500 : false })
  const [search, setSearch] = useState('')
  const [edit, setEdit] = useState<Segment>()
  const audio = useRef<HTMLAudioElement>(null)
  const pending = useRef<number | undefined>(undefined)
  const action = useAction()
  const segments = query.data ?? []
  const canEdit = !meeting.demo && !active(meeting.job)

  function playAt(seconds: number) {
    pending.current = seconds
    if (audio.current && audio.current.readyState > 0) audio.current.currentTime = seconds
  }

  const target = jump ?? query.data?.find(segment => segment.id === focusSegment)
  useEffect(() => {
    if (!target || !query.data) return
    playAt(target.start)
    document.getElementById(`segment-${target.segment_id ?? (target as Segment).id}`)?.scrollIntoView({ block: 'center' })
  }, [target, query.data])

  return <section className="panel stack">
    <div className="panel-head"><h2>Transcript</h2><div className="actions">
      <button disabled={!segments.length} onClick={() => void action.run(async () => {
        await navigator.clipboard.writeText(segments.map(item => `[${stamp(item.start)}] ${item.text}`).join('\n'))
      }, 'Transcript copied', false)}><Copy size={16} /> Copy</button>
      <a className="button" href={`${BASE}${path}/export/txt?output_language=${language}`}>TXT</a><a className="button" href={`${BASE}${path}/export/srt?output_language=${language}`}>SRT</a>
      {canEdit && <button disabled={action.busy || !segments.length} onClick={() => void action.run(() => api.post(`${path}/regenerate`), 'Analysis queued')}>
        <RefreshCw size={16} /> Regenerate analysis</button>}
    </div></div>
    <div className="actions" aria-label="Transcript view">
      <button aria-pressed={language === 'original'} onClick={() => setView('original')}>Original transcript</button>
      <button aria-pressed={language === 'roman' || language === 'mixed'} onClick={() => setView('roman')}>Roman Urdu</button>
      {policy === 'en' && <button aria-pressed={language === 'en'} onClick={() => setView('en')}>English</button>}
    </div>
    {meeting.media && meeting.duration > 0 && <audio controls ref={audio} preload="metadata" src={`${BASE}${path}/audio`}
      onLoadedMetadata={() => { if (audio.current && pending.current !== undefined) audio.current.currentTime = pending.current }} />}
    <label>Search transcript<input value={search} onChange={e => setSearch(e.target.value)} type="search" placeholder="Find a word or phrase" /></label>
    {query.isPending && <Loading />}
    {query.error && <ErrorBox error={query.error} />}
    {segments.filter(item => item.text.toLowerCase().includes(search.trim().toLowerCase())).map(item =>
      <div className={`transcript-row ${target && item.start === target.start ? 'selected' : ''}`} id={`segment-${item.id}`} key={item.id}>
        {meeting.media && meeting.duration > 0 ? <button className="timestamp" title="Seek to timestamp" onClick={() => playAt(item.start)}>{stamp(item.start)}</button>
          : <span className="timestamp">{stamp(item.start)}</span>}
        <span dir="auto"><Highlight search={search} text={item.text} />{item.uncertain && <><br /><small>Review audio</small></>}</span>
        {canEdit && <button className="icon" title="Edit transcript segment" onClick={() => setEdit(item)}><Pencil size={16} /></button>}
      </div>)}
    {query.data && !segments.some(item => item.text.toLowerCase().includes(search.trim().toLowerCase())) &&
      <Empty title={search ? 'No transcript matches' : 'No transcript available'} />}
    {edit && <Modal title={`Edit segment at ${stamp(edit.start)}`} close={() => setEdit(undefined)}>
      <form className="stack" onSubmit={async event => {
        event.preventDefault()
        const text = new FormData(event.currentTarget).get('text')
        if (await action.run(() => api.patch(`${path}/transcript/${edit.id}`, { text }), 'Transcript updated')) setEdit(undefined)
      }}>
        <label>Original segment text<textarea name="text" required rows={6} defaultValue={edit.original ?? edit.text} maxLength={12000} dir="auto" /></label>
        <div className="actions"><button type="button" onClick={() => setEdit(undefined)}>Cancel</button><button className="primary" disabled={action.busy}>Save segment</button></div>
      </form>
    </Modal>}
  </section>
}

function Assistant({ path, ready, seek, policy, lecture, suggestions }: {
  path: string; ready: boolean; seek: (item: Evidence) => void; policy: OutputLanguage; lecture: boolean; suggestions: string[];
}) {
  const messages = useQuery({ queryKey: ['chat', path], queryFn: () => get<Chat[]>(`${path}/chat`) })
  const search = useQuery({ queryKey: ['prepare-search', path], enabled: ready, staleTime: Infinity,
    retry: false, queryFn: async () => (await api.post(`${path}/prepare-search`)).data })
  const [question, setQuestion] = useState('')
  const action = useAction()
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (await action.run(() => api.post(`${path}/chat`, { question, output_language: policy === 'mixed' ? null : policy }))) setQuestion('')
  }
  return <section className="panel stack">
    <div><h2 className="actions"><Sparkles size={20} /> Offline {lecture ? 'lecture' : 'meeting'} assistant</h2>
      <p className="muted">Find transcript excerpts and timestamps for your question.</p></div>
    {!ready && <div className="notice">Complete or regenerate the meeting analysis to ask questions.</div>}
    {search.isFetching && <p className="muted" role="status">Preparing semantic search…</p>}
    {messages.isPending && <Loading />}
    {messages.error && <ErrorBox error={messages.error} />}
    {messages.data?.map(message => <article className="chat-entry" key={message.id}>
      <p className="question" dir="auto">{message.question}</p><Badge status={message.mode} />
      <p dir="auto">{message.answer}</p>
      {message.evidence.map((item, index) => <Source key={index} item={item} onSeek={seek} />)}
    </article>)}
    {ready && messages.data?.length === 0 && <div className="actions">{suggestions.map(
      example => <button key={example} onClick={() => setQuestion(example)}>{example}</button>
    )}</div>}
    <form className="chat-form" onSubmit={submit}>
      <input required minLength={3} maxLength={1000} aria-label="Ask about this meeting" placeholder="Ask about this meeting…" value={question}
        disabled={!ready} onChange={e => setQuestion(e.target.value)} />
      <button className="primary" disabled={!ready || action.busy || question.trim().length < 3}>{action.busy ? <Busy /> : <Send size={16} />} Send</button>
    </form>
  </section>
}
