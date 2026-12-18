import { lazy, Suspense } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CalendarClock, CheckCircle2, Clock3, FolderOpen, ListTodo, Mic2, Plus, Upload } from 'lucide-react'
import { Link } from 'react-router-dom'
import { dateLabel, get, type Meeting, type Task } from './api'
import { Empty, ErrorBox, Loading, MeetingLink, PageHead } from './components'

const Charts = lazy(() => import('./dashboardCharts'))
export type DashboardData = {
  total: number; duration: number; counts: Record<string, number>
  activity: { month: string; count: number }[]; recent: Meeting[]; upcoming: Task[]
}

export function Dashboard() {
  const query = useQuery({ queryKey: ['dashboard'], queryFn: () => get<DashboardData>('/dashboard') })
  const data = query.data
  const completed = data?.counts.Completed ?? 0
  const pending = (data?.counts.Pending ?? 0) + (data?.counts['In Progress'] ?? 0)
  return <>
    <PageHead title="Dashboard" description="Turn Conversations into Actions.">
      <Link className="button primary" to="/upload"><Plus size={17} /> New meeting</Link>
    </PageHead>
    <section className="welcome">
      <div><h2>Welcome to MeetingMind</h2><p>Capture decisions, track follow-ups, and find answers in your meetings.</p>
        <Link to="/upload" className="button welcome-button"><Upload size={17} /> Upload a recording</Link></div>
      <div className="hero-wave" aria-hidden="true">{[18, 34, 57, 45, 87, 115, 72, 107, 148, 98, 132, 76, 54, 82, 49, 29, 15].map(
        (height, index) => <i key={index} style={{ height, opacity: 0.15 + (index % 5) * 0.14 }} />
      )}</div>
    </section>
    {query.isPending && <Loading />}
    {query.error && <ErrorBox error={query.error} retry={() => void query.refetch()} />}
    {data && <>
      <div className="stats">
        {[
          { label: 'Total meetings', value: data.total, Icon: Mic2, color: 'violet' },
          { label: 'Recorded duration', value: durationLabel(data.duration), Icon: Clock3, color: 'blue' },
          { label: 'Pending action items', value: pending, Icon: ListTodo, color: 'amber' },
          { label: 'Completed action items', value: completed, Icon: CheckCircle2, color: 'green' },
        ].map(({ label, value, Icon, color }) => <article className="panel stat" key={label}>
          <span className={`mini-icon ${color}`}><Icon size={19} /></span><span>{label}</span><strong>{value}</strong>
        </article>)}
      </div>
      <Suspense fallback={<Loading />}><Charts data={data} completed={completed} pending={pending} /></Suspense>
      <div className="split">
        <section className="panel"><div className="panel-head"><h2>Recent meetings</h2><Link to="/meetings">View all <ArrowRight size={15} /></Link></div>
          {data.recent.length ? data.recent.map(meeting => <MeetingLink key={meeting.id} meeting={meeting} />) :
            <Empty title="No meetings yet"><Link to="/upload">Upload your first meeting</Link></Empty>}
        </section>
        <section className="panel"><div className="panel-head"><h2>Upcoming deadlines</h2><Link to="/tasks">View tasks <ArrowRight size={15} /></Link></div>
          {data.upcoming.length ? data.upcoming.map(task => <Link className="meeting-link" key={task.id} to={`/meetings/${task.meeting_id}?tab=tasks`}>
            <span className="mini-icon amber"><CalendarClock size={17} /></span>
            <span className="text-clip"><strong>{task.title}</strong><small>{task.assignee ?? 'Unassigned'}</small></span>
            <span className="muted">{dateLabel(task.deadline!)}</span>
          </Link>) : <Empty title="No upcoming deadlines" />}
        </section>
      </div>
    </>}
    <section className="quick"><h2>Quick actions</h2><div className="actions">
      <Link className="button" to="/meetings"><FolderOpen size={17} /> Browse meetings</Link>
      <Link className="button" to="/tasks"><ListTodo size={17} /> Manage tasks</Link>
      <Link className="button" to="/settings">Try demo data <ArrowRight size={16} /></Link>
    </div></section>
  </>
}

function durationLabel(seconds: number) {
  if (seconds < 60) return `${Math.round(seconds)}s`
  const minutes = Math.floor(seconds / 60)
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes}m`
}
