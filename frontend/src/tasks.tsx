import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, dateLabel, get, statuses, today, type Evidence, type Meeting, type Status, type Task } from './api'
import { Badge, Empty, ErrorBox, Loading, Modal, PageHead, Source, useAction } from './components'

export function TasksPage() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [sort, setSort] = useState('deadline')
  const [overdue, setOverdue] = useState(false)
  const [create, setCreate] = useState(false)
  const params = new URLSearchParams({ q, status, sort, overdue: String(overdue) })
  const query = useQuery({ queryKey: ['tasks', params.toString()], queryFn: () => get<Task[]>(`/tasks?${params}`) })
  const meetings = useQuery({ queryKey: ['task-meetings'], queryFn: () => get<{ items: Meeting[] }>('/meetings?limit=100'), enabled: create })
  const tasks = query.data ?? []
  return <>
    <PageHead title="Action items" description="Organize responsibilities and follow-ups across meetings.">
      <button className="primary" onClick={() => setCreate(true)}><Plus size={17} /> Add task</button>
    </PageHead>
    <div className="panel filters">
      <label>Search<input type="search" placeholder="Task or assignee" value={q} onChange={e => setQ(e.target.value)} /></label>
      <label>Status<select value={status} onChange={e => setStatus(e.target.value)}>
        <option value="">All statuses</option>{statuses.map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Sort<select value={sort} onChange={e => setSort(e.target.value)}><option value="deadline">Deadline</option><option value="newest">Newest</option></select></label>
      <label className="check"><input type="checkbox" checked={overdue} onChange={e => setOverdue(e.target.checked)} /> Overdue only</label>
    </div>
    {query.isPending && <Loading />}
    {query.error && <ErrorBox error={query.error} retry={() => void query.refetch()} />}
    {query.data && <section className="panel">
      <div className="panel-head"><h2>Matching tasks</h2><span className="muted">{tasks.filter(task => task.status === 'Completed').length} of {tasks.length} completed</span></div>
      <TaskList tasks={tasks} />
    </section>}
    {create && <TaskForm meetings={meetings.data?.items} loading={meetings.isPending} error={meetings.error} close={() => setCreate(false)} />}
  </>
}

export function TaskList({ tasks, meetingId, onSeek }: { tasks: Task[]; meetingId?: string; onSeek?: (evidence: Evidence) => void }) {
  const action = useAction()
  const [edit, setEdit] = useState<Task>()
  const [remove, setRemove] = useState<Task>()
  return <>
    {tasks.length === 0 && <Empty title="No action items found" />}
    {tasks.map(task => <article className="task-row" key={task.id}>
      <div className="task-content">
        <div className="actions"><strong dir="auto">{task.title}</strong><Badge status={task.priority} />
          {task.deadline && task.deadline < today() && task.status !== 'Completed' && <Badge status="Overdue" />}</div>
        <small>{task.assignee ?? 'Unassigned'} · {task.deadline ? dateLabel(task.deadline) : task.deadline_text ?? 'Deadline not specified'}</small>
        {(task.start_date || task.start_text) && <small> · Starts {task.start_date ? dateLabel(task.start_date) : task.start_text}</small>}
        {!meetingId && <Link className="task-meeting" to={`/meetings/${task.meeting_id}?tab=tasks`}>Open meeting</Link>}
        {task.description && <p dir="auto">{task.description}</p>}
        {task.evidence && <details><summary>Transcript evidence</summary><Source item={task.evidence} onSeek={onSeek} /></details>}
      </div>
      <div className="actions">
        <select aria-label={`Status for ${task.title}`} value={task.status} disabled={action.busy}
          onChange={e => { const status = e.target.value as Status; void action.run(() => api.patch(`/tasks/${task.id}`, { status }), 'Task status updated') }}>
          {statuses.map(value => <option key={value}>{value}</option>)}
        </select>
        <button className="icon" title="Edit task" onClick={() => setEdit(task)}><Pencil size={16} /></button>
        <button className="icon" title="Delete task" onClick={() => setRemove(task)}><Trash2 size={16} /></button>
      </div>
    </article>)}
    {edit && <TaskForm task={edit} close={() => setEdit(undefined)} />}
    {remove && <Modal title="Delete action item?" close={() => setRemove(undefined)}><p>{remove.title}</p>
      <div className="actions"><button onClick={() => setRemove(undefined)}>Cancel</button>
        <button className="danger" disabled={action.busy} onClick={async () => {
          if (await action.run(() => api.delete(`/tasks/${remove.id}`), 'Action item deleted')) setRemove(undefined)
        }}>Delete task</button></div>
    </Modal>}
  </>
}

export function TaskForm({ task, meetingId, meetings, loading, error, close }: {
  task?: Task; meetingId?: string; meetings?: Meeting[]; loading?: boolean; error?: unknown; close: () => void
}) {
  const action = useAction()
  return <Modal title={task ? 'Edit action item' : 'Add action item'} close={close}>
    <form className="stack" onSubmit={async event => {
      event.preventDefault()
      const { meeting, ...values } = Object.fromEntries(new FormData(event.currentTarget))
      const body = { ...values, assignee: values.assignee || null, deadline: values.deadline || null,
        start_date: values.start_date || null }
      const result = await action.run(() => task ? api.put(`/tasks/${task.id}`, body)
        : api.post(`/meetings/${meetingId ?? String(meeting)}/tasks`, body), task ? 'Task updated' : 'Task created')
      if (result) close()
    }}>
      {!task && !meetingId && <label>Meeting<select name="meeting" required>
        <option value="">{loading ? 'Loading meetings…' : 'Select a meeting'}</option>
        {meetings?.map(item => <option key={item.id} value={item.id}>{item.title}{item.demo ? ' · Demo' : ''}</option>)}
      </select></label>}
      {error != null && <ErrorBox error={error} />}
      {meetings && !meetings.length && <p><Link to="/upload">Upload a meeting</Link> to create a task.</p>}
      <label>Task title<input name="title" required maxLength={160} defaultValue={task?.title} /></label>
      <label>Description<textarea name="description" rows={3} maxLength={4000} defaultValue={task?.description} /></label>
      <div className="form-grid">
        <label>Assignee<input name="assignee" maxLength={160} placeholder="Unassigned" defaultValue={task?.assignee ?? ''} /></label>
        <label>Deadline<input name="deadline" type="date" defaultValue={task?.deadline ?? ''} /></label>
        <label>Start date<input name="start_date" type="date" defaultValue={task?.start_date ?? ''} /></label>
        <label>Priority<select name="priority" defaultValue={task?.priority ?? 'Normal'}>
          {['Low', 'Normal', 'High'].map(value => <option key={value}>{value}</option>)}</select></label>
        <label>Status<select name="status" defaultValue={task?.status ?? 'Pending'}>
          {statuses.map(value => <option key={value}>{value}</option>)}</select></label>
      </div>
      <div className="actions"><button type="button" onClick={close}>Cancel</button><button className="primary" disabled={action.busy}>Save task</button></div>
    </form>
  </Modal>
}
