import { useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Grid2X2, List, Pencil, Plus, Trash2, UploadCloud } from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, BASE, contentTypes, dateLabel, get, outputLanguages, recordingFormats, type Meeting, type Settings, today } from './api'
import { Badge, Busy, Empty, ErrorBox, Loading, MeetingLink, Modal, PageHead, useAction } from './components'

const fallbackLanguages = [['auto', 'Detect automatically'], ['en', 'English'], ['ur', 'Urdu']]
const languageOptions = (settings?: Settings) => settings?.source_languages?.map(({ id, label }) => [id, label]) ?? fallbackLanguages

function Options({ values }: { values: readonly (readonly string[])[] }) {
  return <>{values.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</>
}

export function UploadPage() {
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => get<Settings>('/settings') })
  const { state } = useLocation()
  const [file, setFile] = useState<File | undefined>(() => state?.recordedFile instanceof File ? state.recordedFile : undefined)
  const [dragging, setDragging] = useState(false)
  const [progress, setProgress] = useState<number>()
  const action = useAction()
  const navigate = useNavigate()
  const formats = recordingFormats
  const languages = languageOptions(settings.data)
  function choose(value?: File) {
    if (!value) return
    if (!formats.split(',').some(ext => value.name.toLowerCase().endsWith(ext))) {
      action.notify('Choose a supported audio or video file.', true)
      return
    }
    if (!value.size || (settings.data && value.size > settings.data.max_upload)) {
      action.notify('The file is empty or exceeds the upload limit.', true)
      return
    }
    setFile(value)
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) return
    const body = new FormData(event.currentTarget)
    body.set('file', file)
    setProgress(undefined)
    const result = await action.run(() => api.post<{ id: string }>('/meetings', body, {
      onUploadProgress: value => setProgress(value.total ? Math.floor(value.loaded / value.total * 100) : undefined),
    }), 'Recording uploaded', false)
    if (result) navigate(`/meetings/${result.data.id}`)
  }
  return <>
    <PageHead title="Upload meeting" description="Add a recording and generate a transcript, summary, and action items." />
    <form className="panel form-panel stack" onSubmit={submit}>
      <label className={`drop-zone ${dragging ? 'dragging' : ''}`} onDragOver={event => { event.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)} onDrop={event => {
          event.preventDefault()
          setDragging(false)
          if (!action.busy) choose(event.dataTransfer.files[0])
        }}>
        <UploadCloud size={35} /><strong>{file ? file.name : 'Drop a recording here or browse files'}</strong>
        <small>{file ? `${(file.size / 1024**2).toFixed(2)} MB · Select to replace` :
          `MP3, WAV, M4A, MP4, WEBM and more${settings.data ? ` · Up to ${settings.data.max_upload / 1024**2} MB` : ''}`}</small>
        <input type="file" aria-label="Meeting recording" accept={formats} disabled={action.busy} onChange={event => choose(event.target.files?.[0])} />
      </label>
      <div className="form-grid">
        <label>Meeting title<input name="title" required maxLength={160} placeholder="Project kickoff" /></label>
        <label>Meeting date<input name="meeting_date" required type="date" defaultValue={today()} /></label>
        <label>Participants <small>Optional, comma-separated</small><input name="participants" placeholder="Ali, Sara, Hina" /></label>
        <label>Transcription language<select name="language"><option value="">Use default{settings.data ? ` (${languages.find(([id]) => id === settings.data?.language)?.[1]})` : ''}</option><Options values={languages} /></select></label>
        <label>Output language<select name="output_language"><Options values={outputLanguages} /></select></label>
        <label>Content type<select name="content_type"><Options values={contentTypes} /></select></label>
        <label>Processing mode<select name="processing_mode" defaultValue="balanced">
          <Options values={ [['fast', 'Fast · Whisper Tiny'], ['balanced', 'Balanced · configured Whisper model'],
            ['high', 'High accuracy · larger model with Urdu tuning']] } /></select><small>All modes generate the complete minutes.</small></label>
      </div>
      {action.busy && <div role="status" className="stack compact"><span>Uploading recording {progress !== undefined && `· ${progress}%`}</span><progress value={progress} max={100} /></div>}
      <div className="actions"><button className="primary" disabled={!file || action.busy}>{action.busy ? <Busy /> : <UploadCloud size={17} />} Upload and process</button></div>
    </form>
  </>
}

export function HistoryPage() {
  const location = new URLSearchParams(useLocation().search)
  const recordings = location.get('view') === 'recordings'
  const tool = location.get('tool')
  const [content, setContent] = useState(location.get('type') ?? '')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState('newest')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [offset, setOffset] = useState(0)
  const [grid, setGrid] = useState(true)
  const [dialog, setDialog] = useState<{ type: 'rename' | 'delete'; item: Meeting }>()
  const action = useAction()
  const params = new URLSearchParams({ q, status, sort, offset: String(offset) })
  if (recordings) params.set('recorded', 'true')
  if (content) params.set('content_type', content)
  if (start) params.set('start', start)
  if (end) params.set('end', end)
  const query = useQuery({ queryKey: ['meetings', params.toString()], queryFn: () => get<{ items: Meeting[]; more: boolean }>(`/meetings?${params}`),
    refetchInterval: 4000 })
  return <>
    <PageHead title={recordings ? 'Recordings' : 'Meetings'} description={recordings ? 'Browse your uploaded audio and video.' : 'Browse your recordings and meeting reports.'}>
      <Link className="button primary" to="/upload"><Plus size={17} /> New meeting</Link>
    </PageHead>
    <div className="panel filters">
      <label>Search<input type="search" value={q} onChange={e => { setQ(e.target.value); setOffset(0) }} placeholder="Search meetings" /></label>
      <label>Status<select value={status} onChange={e => { setStatus(e.target.value); setOffset(0) }}>
        <option value="">All statuses</option>{['queued', 'running', 'ready', 'failed', 'cancelled', 'edited'].map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Content type<select value={content} onChange={e => { setContent(e.target.value); setOffset(0) }}>
        <option value="">All types</option><Options values={contentTypes.filter(([value]) => value !== 'auto')} />
      </select></label>
      <label>From<input type="date" value={start} onChange={e => { setStart(e.target.value); setOffset(0) }} /></label>
      <label>To<input type="date" value={end} onChange={e => { setEnd(e.target.value); setOffset(0) }} /></label>
      <label>Sort<select value={sort} onChange={e => { setSort(e.target.value); setOffset(0) }}>
        <Options values={ [['newest', 'Newest'], ['oldest', 'Oldest'], ['duration', 'Duration']] } /></select></label>
      <div className="actions"><button className="icon" title="Grid view" aria-pressed={grid} onClick={() => setGrid(true)}><Grid2X2 size={19} /></button>
        <button className="icon" title="List view" aria-pressed={!grid} onClick={() => setGrid(false)}><List size={19} /></button></div>
    </div>
    {query.isPending && <Loading />}
    {query.error && <ErrorBox error={query.error} retry={() => void query.refetch()} />}
    {query.data && <><div className={grid ? 'meeting-grid' : 'stack compact'}>
      {query.data.items.map(item => <article className="panel history-card" key={item.id}>
        <MeetingLink meeting={item} />
        <div className="actions">
          {tool && ['study', 'assistant', 'generative'].includes(tool) && <Link className="button" to={`/meetings/${item.id}?tab=${tool}`}>Open {tool === 'generative' ? 'AI notes' : tool === 'study' ? 'study tools' : 'assistant'}</Link>}
          <button className="icon" title="Rename meeting" onClick={() => setDialog({ type: 'rename', item })}><Pencil size={16} /></button>
          <a className="button icon" title="Export PDF report" href={`${BASE}/meetings/${item.id}/export/pdf`}><Download size={16} /></a>
          <button className="icon" title="Delete meeting" onClick={() => setDialog({ type: 'delete', item })}><Trash2 size={16} /></button>
        </div>
      </article>)}
    </div>
      {!query.data.items.length && <div className="panel"><Empty title="No meetings found" /></div>}
      <div className="actions pager">
        <button disabled={!offset} onClick={() => setOffset(value => value - 24)}>Previous</button>
        <span>Page {offset / 24 + 1}</span>
        <button disabled={!query.data.more} onClick={() => setOffset(value => value + 24)}>Next</button>
      </div>
    </>}
    {dialog && <Modal title={dialog.type === 'rename' ? 'Rename meeting' : 'Delete meeting?'} close={() => setDialog(undefined)}>
      <form className="stack" onSubmit={async event => {
        event.preventDefault()
        const title = new FormData(event.currentTarget).get('title')
        const result = await action.run(() => dialog.type === 'rename' ?
          api.patch(`/meetings/${dialog.item.id}`, { title }) : api.delete(`/meetings/${dialog.item.id}`),
          dialog.type === 'rename' ? 'Meeting renamed' : 'Meeting deleted')
        if (result) setDialog(undefined)
      }}>
        {dialog.type === 'rename' ? <label>Meeting title<input name="title" required maxLength={160} defaultValue={dialog.item.title} /></label>
          : <p>This permanently removes {dialog.item.title}, its recording, and associated results.</p>}
        <div className="actions"><button type="button" onClick={() => setDialog(undefined)}>Cancel</button>
          <button className={dialog.type === 'delete' ? 'danger' : 'primary'} disabled={action.busy}>{dialog.type === 'delete' ? 'Delete meeting' : 'Save title'}</button></div>
      </form>
    </Modal>}
  </>
}

export function SettingsPage({ dark, toggle }: { dark: boolean; toggle: () => void }) {
  const query = useQuery({ queryKey: ['settings'], queryFn: () => get<Settings>('/settings') })
  const [reset, setReset] = useState(false)
  const action = useAction()
  const navigate = useNavigate()
  const settings = query.data
  return <>
    <PageHead title="Settings" description="Manage appearance, local processing, and sample data." />
    <div className="split"><section className="panel"><h2>Appearance</h2><p className="muted">Choose a theme for this browser.</p>
      <button aria-pressed={dark} onClick={toggle}>{dark ? 'Switch to light theme' : 'Switch to dark theme'}</button></section>
      <section className="panel"><h2>Demo data</h2><p className="muted">Explore a labeled capstone meeting with sample tasks and transcript excerpts.</p>
        <div className="actions"><button className="primary" disabled={action.busy} onClick={async () => {
          const result = await action.run(() => api.post<{ id: string }>('/demo'), 'Demo meeting ready')
          if (result) navigate(`/meetings/${result.data.id}`)
        }}>Open demo meeting</button><button onClick={() => setReset(true)}>Reset demo data</button></div>
      </section></div>
    {query.isPending && <Loading />}
    {query.error && <ErrorBox error={query.error} />}
    {settings && <><form className="panel stack" onSubmit={async event => {
      event.preventDefault()
      await action.run(() => api.put('/settings', Object.fromEntries(new FormData(event.currentTarget))), 'Settings saved')
    }}>
      <h2>Local AI models</h2><div className="form-grid">
        <label>Default language<select name="language" defaultValue={settings.language}><Options values={languageOptions(settings)} /></select></label>
        <label>Balanced Whisper model<select name="whisper_model" defaultValue={settings.whisper_model}>
          <Options values={['tiny', 'base', 'small', 'medium'].map(value => [value, value])} /></select></label>
        <label>Transcription device<select name="device" defaultValue={settings.device}><Options values={ [['cpu', 'CPU'], ['auto', 'Detect GPU'], ['cuda', 'NVIDIA CUDA']] } /></select>
          <small>{settings.cpu_threads} CPU threads · Set MM_CPU_THREADS to change</small></label>
        <label>Meeting assistant<select name="assistant_model" defaultValue={settings.assistant_model}><Options values={ [['extractive', 'Semantic excerpts'], ['flan-t5-small', 'Local FLAN-T5 verified quotes']] } /></select></label>
      </div><div><button className="primary" disabled={action.busy}>Save settings</button></div>
    </form><section className="panel stack compact"><div className="panel-head"><h2>Storage and application</h2><Badge status="Local" /></div>
      <div><strong>Storage directory</strong><div className="storage-path">{settings.storage}</div><small>Configure MM_STORAGE in the server environment before startup.</small></div>
      <div>MeetingMind AI 1.0 · {settings.max_upload / 1024**2} MB upload limit</div>
    </section></>}
    {reset && <Modal title="Reset demo data?" close={() => setReset(false)}><p>Sample meetings and their task changes will be deleted.</p>
      <div className="actions"><button onClick={() => setReset(false)}>Cancel</button><button className="danger" disabled={action.busy} onClick={async () => {
        if (await action.run(() => api.delete('/demo'), 'Demo data removed')) setReset(false)
      }}>Reset demo data</button></div></Modal>}
  </>
}
