import { useEffect, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowRight, AudioWaveform, Bell, BookOpen, Brain, CheckCircle2, ChevronRight, ClipboardList, Clock3,
  Download, FileAudio, FileText, Globe2, LayoutDashboard, Library, Menu, Mic, Moon, Pencil, Search, Settings2,
  Sparkles, Sun, Trash2, UploadCloud } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, BASE, contentTypes, dateLabel, get, languageLabel, recordingFormats, stamp, type Meeting, type Segment } from './api'
import { ErrorBox, Modal, useAction } from './components'
import { RecordMeeting, TranscriptPlayer } from './dashboardMedia'
import './dashboard.css'

export const workspaceLinks = [
  ['/', 'Dashboard', LayoutDashboard], ['/upload', 'Upload recording', UploadCloud],
  ['/meetings?view=recordings', 'All recordings', FileAudio], ['/meetings?type=meeting', 'Meetings', Library],
  ['/meetings?type=lecture', 'Lectures', BookOpen], ['/meetings?tool=generative', 'AI workspace', Sparkles],
  ['/meetings?type=lecture&tool=study', 'Study tools', Brain], ['/tasks', 'Action items', ClipboardList],
  ['/settings', 'Settings', Settings2],
] as const

type Totals = {
  recordings?: number; recorded_duration?: number; summary_count?: number
  counts: Record<string, number>; job_counts?: Record<string, number>
  language_counts?: Record<string, number>; categories?: Record<string, number>
  processing?: { title: string; seconds: number }[]; week?: number[]; recent: Meeting[]
}
type SearchHit = { id: string; title: string; label: string; meeting_id: string; tab: string }
type Services = { database: string; worker: string; transcription: string; generation: string }
const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const statusColor = (status: string) => status === 'ready' ? 'done' : ['queued', 'running'].includes(status) ? 'pending' : 'todo'
const asPairs = (items?: Record<string, number>) => Object.entries(items ?? {})
const contentLabel = (code?: string) => contentTypes.find(([value]) => value === code)?.[1] ?? 'Unclassified'

function SearchBox({ connected }: { connected: boolean }) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState('')
  const [term, setTerm] = useState('')
  const navigate = useNavigate()
  useEffect(() => {
    const handle = window.setTimeout(() => setTerm(value.trim()), 240)
    return () => window.clearTimeout(handle)
  }, [value])
  const query = useQuery({ queryKey: ['dashboard-search', term],
    enabled: connected && open && term.length >= 2,
    queryFn: () => get<SearchHit[]>(`/dashboard/search?${new URLSearchParams({ q: term })}`) })
  function choose(hit: SearchHit) {
    const params = new URLSearchParams({ tab: hit.tab })
    if (hit.tab === 'transcript') params.set('segment', hit.id)
    navigate(`/meetings/${hit.meeting_id}?${params}`)
  }
  return <form className="meet-search" role="search" onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false) }}
    onSubmit={event => { event.preventDefault(); if (term === value.trim() && query.data?.[0]) choose(query.data[0]) }}
    onKeyDown={event => { if (event.key === 'Escape') setOpen(false) }}>
    <Search size={17} /><input type="search" maxLength={100} aria-label="Search workspace"
      placeholder="Search recordings, transcripts, tasks…" value={value} onFocus={() => setOpen(true)} onChange={event => {
        setValue(event.target.value); setOpen(true)
      }} />
    {open && value.trim().length >= 2 && <div className="meet-popover meet-search-results" aria-live="polite">
      {!connected || query.isError ? <p>Search needs an active backend connection.</p>
        : query.isFetching || term !== value.trim() ? <p>Searching…</p> : query.data?.length
          ? query.data.map(hit => <button type="button" key={`${hit.label}-${hit.id}`} onClick={() => choose(hit)}>
            <small>{hit.label}</small><span>{hit.title}</span></button>) : <p>No matches found.</p>}
    </div>}
  </form>
}

export function Dashboard({ dark, toggleTheme }: { dark: boolean; toggleTheme: () => void }) {
  const navigate = useNavigate()
  const action = useAction()
  const [drawer, setDrawer] = useState(false)
  const [notices, setNotices] = useState(false)
  const [record, setRecord] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [dialog, setDialog] = useState<{ item: Meeting; kind: 'rename' | 'delete' }>()
  const [selected, setSelected] = useState('')
  const health = useQuery({ queryKey: ['backend-health'], queryFn: () => get<{status: string}>('/health'),
    refetchInterval: 20000, retry: false })
  const workspace = useQuery({ queryKey: ['dashboard'], queryFn: () => get<Totals>('/dashboard'), enabled: health.isSuccess,
    refetchInterval: 12000, retry: false })
  const checks = useQuery({ queryKey: ['workspace-services'], queryFn: () => get<Services>('/services'),
    enabled: workspace.isSuccess && health.isSuccess, refetchInterval: 30000, retry: false })
  const connected = health.isSuccess && !health.isRefetchError
  const offline = health.isError
  const data = workspace.data
  const recent = data?.recent ?? []
  const chosen = recent.find(item => item.id === selected)
  const transcript = useQuery({ queryKey: ['dashboard-transcript', chosen?.id], enabled: connected && Boolean(chosen?.media),
    queryFn: () => get<Segment[]>(`/meetings/${chosen?.id}/transcript`) })
  const running = data?.job_counts ? (data.job_counts.queued ?? 0) + (data.job_counts.running ?? 0) : undefined
  const pending = data ? (data.counts.Pending ?? 0) + (data.counts['In Progress'] ?? 0) : undefined
  const metrics = [
    ['Total recordings', data?.recordings, FileAudio], ['Audio processed', data?.recorded_duration === undefined ? undefined : stamp(data.recorded_duration), Clock3],
    ['Completed recordings', data?.job_counts && (data.job_counts.ready ?? 0), CheckCircle2], ['Processing jobs', running, Activity],
    ['Generated reports', data?.summary_count, FileText], ['Pending action items', pending, ClipboardList],
    ['Detected languages', data?.language_counts && Object.keys(data.language_counts).length, Globe2],
  ] as const

  function upload(file?: File) {
    if (!file) return
    if (!file.size || !recordingFormats.split(',').some(ext => file.name.toLowerCase().endsWith(ext))) {
      action.notify('Choose a supported, non-empty recording.', true)
      return
    }
    navigate('/upload', { state: { recordedFile: file } })
  }
  async function update(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!dialog) return
    const route = `/meetings/${dialog.item.id}`
    if (await action.run(() => dialog.kind === 'rename'
      ? api.patch(route, { title: new FormData(event.currentTarget).get('title') }) : api.delete(route),
    dialog.kind === 'rename' ? 'Recording renamed' : 'Recording deleted')) setDialog(undefined)
  }
  const weekly = data?.week
  const max = Math.max(...(weekly ?? []), 1)

  return <div className="meet-shell meetingmind-shell">
    <a className="skip-link" href="#meet-main">Skip to content</a>
    {drawer && <button type="button" className="meet-overlay" aria-label="Close navigation" onClick={() => setDrawer(false)} />}
    <aside className={`meet-sidebar ${drawer ? 'is-open' : ''}`}>
      <Link to="/" className="meet-brand" aria-label="MeetingMind AI"><span className="brand-mark"><Brain size={22} /><AudioWaveform className="mark-wave" size={12} /></span><strong>MeetingMind <span>AI</span></strong></Link>
      <nav aria-label="Workspace navigation">{workspaceLinks.map(([to, label, Icon]) =>
        <Link key={to} className={to === '/' ? 'is-active' : ''} to={to} aria-current={to === '/' ? 'page' : undefined}>
          <Icon size={18} /><span>{label}</span></Link>)}</nav>
      <div className="meet-sidebar-end"><div className="meet-profile"><span className="meet-avatar">MM</span>
        <span><strong>Private workspace</strong><small>{connected ? 'Backend connected' : offline ? 'Backend unavailable' : 'Checking connection'}</small></span></div></div>
    </aside>
    <div className="meet-workspace">
      <header className="meet-header">
        <button type="button" className="meet-icon meet-menu" aria-label="Open navigation" aria-expanded={drawer} onClick={() => setDrawer(!drawer)}><Menu size={21} /></button>
        <div className="meet-crumb"><span>Workspace</span><ChevronRight size={13} /><strong>Dashboard</strong></div>
        <SearchBox connected={workspace.isSuccess && connected} />
        <div className="meet-header-actions">
          <button type="button" className="meet-icon" aria-label={dark ? 'Enable light theme' : 'Enable dark theme'} onClick={toggleTheme}>{dark ? <Sun size={18} /> : <Moon size={18} />}</button>
          <div className="meet-bell" onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setNotices(false) }}>
            <button type="button" className="meet-icon" aria-label="Recording activity" aria-expanded={notices} onClick={() => setNotices(!notices)}><Bell size={18} /></button>
            {notices && <div className="meet-popover meet-notifications"><h2>Recording activity</h2>{recent.length
              ? recent.slice(0, 3).map(item => <p key={item.id}><Link to={`/meetings/${item.id}`}>{item.title}</Link><small>{item.job.status} · {dateLabel(item.date)}</small></p>)
              : <p>{offline ? 'Activity unavailable while offline.' : 'No recording activity.'}</p>}</div>}
          </div>
          <button type="button" className="meet-primary" onClick={() => setRecord(true)}><Mic size={15} /><span>New recording</span></button>
        </div>
      </header>
      <main className="meet-main" id="meet-main">
        <section className="meet-hero meet-card">
          <div><h1>Every language. Every insight.</h1><p>Transform conversations, lectures, and recordings into intelligent, actionable knowledge.</p>
            <Link className="button meet-primary" to="/upload"><UploadCloud size={17} /> Upload audio or video</Link></div>
          <label className={`upgrade-drop ${dragging ? 'dragging' : ''}`} onDragOver={event => { event.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)} onDrop={event => { event.preventDefault(); setDragging(false); upload(event.dataTransfer.files[0]) }}>
            <AudioWaveform size={32} aria-hidden="true" /><span>Drop a recording or browse</span><small>MP3, WAV, M4A, MP4, WebM and more</small>
            <input type="file" accept={recordingFormats} aria-label="Choose a recording to upload" onChange={event => upload(event.target.files?.[0])} />
          </label>
        </section>
        {offline && <div className="upgrade-offline" role="status"><Activity size={18} /><div><strong>Backend unavailable</strong>
          <p>Sign-in, recording uploads, and AI processing are unavailable until the backend is connected.</p></div>
          <button type="button" onClick={() => void health.refetch()} disabled={health.isFetching}>{health.isFetching ? 'Checking…' : 'Retry connection'}</button></div>}
        {connected && workspace.error && <ErrorBox error={workspace.error} retry={() => void workspace.refetch()} />}
        <div className="meet-kpis upgrade-kpis" aria-label="Workspace metrics" aria-busy={!offline && (health.isPending || workspace.isFetching && !data)}>
          {metrics.map(([label, value, Icon], index) => <article key={label} className="meet-card meet-kpi">
            <span className={`meet-glyph ${['purple', 'blue', 'green'][index % 3]}`}><Icon size={17} /></span><div><h2>{label}</h2>
              <strong className={value === undefined && !offline && !workspace.error ? 'upgrade-skeleton' : ''}>{value ?? '—'}</strong></div>
          </article>)}
        </div>
        <div className="upgrade-grid">
          <section className="meet-card">
            <div className="meet-section-head"><div><span className="meet-glyph purple"><Activity size={17} /></span><h2>Recording activity</h2></div><small>This week · audio duration</small></div>
            {weekly ? <div className="upgrade-chart" role="img" aria-label={days.map((day, i) => `${day}: ${stamp(weekly[i] ?? 0)}`).join(', ')}>
              {days.map((day, i) => <div key={day}><span><i style={{height: `${100 * (weekly[i] ?? 0) / max}%`}} title={stamp(weekly[i] ?? 0)} /></span><small>{day}</small></div>)}</div>
              : <p className="meet-message">Recording totals appear when workspace data is available.</p>}
            <div className="upgrade-distributions">
              <Distribution title="Content categories" pairs={asPairs(data?.categories).map(([code, count]) => [contentLabel(code), count])} />
              <Distribution title="Detected languages" pairs={asPairs(data?.language_counts).map(([code, count]) => [languageLabel(code), count])} />
              <Distribution title="Processing status" pairs={asPairs(data?.job_counts)} />
              <Distribution title="Recent speech recognition" pairs={(data?.processing ?? []).map(row => [row.title, row.seconds])} unit=" s" />
            </div>
          </section>
          <div className="upgrade-side">
            <section className="meet-card"><div className="meet-section-head"><div><span className="meet-glyph purple"><Sparkles size={17} /></span><h2>AI quick actions</h2></div></div>
              <label>Choose a completed recording<select value={selected} onChange={event => setSelected(event.target.value)}>
                <option value="">Select a recording</option>{recent.filter(item => item.job.status === 'ready').map(item => <option value={item.id} key={item.id}>{item.title}</option>)}
              </select></label>
              <div className="upgrade-shortcuts">
                <Link to={chosen ? `/meetings/${chosen.id}?tab=generative` : '/meetings?tool=generative'}><FileText size={16} /> Generate notes</Link>
                <Link to={chosen ? `/meetings/${chosen.id}?tab=assistant` : '/meetings?tool=assistant'}><Sparkles size={16} /> Ask AI</Link>
                <Link to="/meetings?type=lecture&tool=study"><BookOpen size={16} /> Study tools</Link>
                <Link to="/tasks"><ClipboardList size={16} /> View action items</Link>
                {chosen && <a href={`${BASE}/meetings/${chosen.id}/export/pdf`}><Download size={16} /> Export report</a>}
              </div>
            </section>
            <section className="meet-card upgrade-health"><div className="meet-section-head"><div><span className="meet-glyph green"><Activity size={17} /></span><h2>System status</h2></div></div>
              <dl>{Object.entries({ 'Backend API': connected ? 'reachable' : offline ? 'unavailable' : 'checking',
                Database: checks.data?.database, 'Background processing': checks.data?.worker,
                'Transcription tools': checks.data?.transcription, 'Generative AI': checks.data?.generation }).map(([label, value]) =>
                <div key={label}><dt>{label}</dt><dd><span className={`meet-status ${['reachable', 'connected', 'running'].includes(value ?? '') ? 'done' : 'todo'}`}><i />{value ?? 'unverified'}</span></dd></div>)}</dl>
            </section>
          </div>
        </div>
        <section className="meet-card meet-tasks" aria-labelledby="recent-recordings"><div className="meet-section-head"><div><span className="meet-glyph purple"><FileAudio size={17} /></span>
          <h2 id="recent-recordings">Recent recordings</h2></div><Link to="/meetings?view=recordings">Search, sort and filter <ArrowRight size={14} /></Link></div>
          {recent.length ? <div className="meet-table-scroll"><table><thead><tr><th>Recording</th><th>Type</th><th>Date</th><th>Duration</th><th>Language</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>{recent.map(item => <tr key={item.id}><td><Link to={`/meetings/${item.id}`}>{item.title}</Link>{item.demo && <small> · Demo</small>}</td>
              <td>{contentLabel(item.content_type)}</td><td>{dateLabel(item.date)}</td><td>{stamp(item.duration)}</td><td>{languageLabel(item.language)}</td>
              <td><span className={`meet-status ${statusColor(item.job.status)}`}><i />{item.job.status}</span></td>
              <td><div className="upgrade-row-actions"><Link to={`/meetings/${item.id}`} title="Open report"><ArrowRight size={16} /></Link>
                <button type="button" title="Rename" aria-label={`Rename ${item.title}`} onClick={() => setDialog({ kind: 'rename', item })}><Pencil size={15} /></button>
                <a href={`${BASE}/meetings/${item.id}/export/pdf`} title="Export PDF" aria-label={`Export ${item.title}`}><Download size={16} /></a>
                <button type="button" title="Delete" aria-label={`Delete ${item.title}`} onClick={() => setDialog({ kind: 'delete', item })}><Trash2 size={15} /></button></div></td></tr>)}</tbody></table></div>
            : <div className="meet-empty"><FileAudio size={27} /><p>{data ? 'No recordings yet.' : 'Recording history is unavailable.'}</p><Link to="/upload">Upload a recording <ArrowRight size={14} /></Link></div>}
        </section>
        {chosen?.media && connected && <section className="meet-card"><div className="meet-section-head"><h2>{chosen.title} · Transcript preview</h2>
          <Link to={`/meetings/${chosen.id}?tab=transcript`}>Open transcript <ArrowRight size={14} /></Link></div>
          {transcript.error ? <ErrorBox error={transcript.error} /> : <TranscriptPlayer key={chosen.id} duration={chosen.duration}
            media={`${BASE}/meetings/${chosen.id}/audio`} lines={transcript.data ?? []} />}
        </section>}
      </main>
    </div>
    {record && <RecordMeeting close={() => setRecord(false)} />}
    {dialog && <Modal title={dialog.kind === 'rename' ? 'Rename recording' : 'Delete recording'} close={() => setDialog(undefined)}>
      <form onSubmit={event => void update(event)} className="stack">
        {dialog.kind === 'rename' ? <label>Meeting title<input name="title" required maxLength={160} defaultValue={dialog.item.title} /></label>
          : <p>Delete “{dialog.item.title}” and its transcript and reports?</p>}
        <button type="submit" className={dialog.kind === 'delete' ? 'danger' : 'primary'} disabled={action.busy}>{dialog.kind === 'rename' ? 'Save title' : 'Delete recording'}</button>
      </form>
    </Modal>}
  </div>
}

function Distribution({ title, pairs, unit = '' }: { title: string; pairs: [string, number][]; unit?: string }) {
  const max = Math.max(1, ...pairs.map(([, value]) => value))
  return <div><h3>{title}</h3>{pairs.length ? <ul>
    {pairs.slice(0, 5).map(([label, value], i) => <li key={i}><span>{label}</span><meter max={max} value={value} aria-label={label} />
      <small>{unit ? value.toFixed(1) : value}{unit}</small></li>)}</ul> : <small>No data to display</small>}</div>
}
