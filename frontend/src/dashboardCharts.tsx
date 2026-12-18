import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { DashboardData } from './dashboard'

export default function Charts({ data, completed, pending }: { data: DashboardData; completed: number; pending: number }) {
  const total = completed + pending
  const tooltip = { background: 'var(--panel)', border: '1px solid var(--line)', color: 'var(--ink)', borderRadius: 8 }
  return <div className="split">
    <section className="panel"><div className="panel-head"><div><h2>Meeting activity</h2><small>Recordings over the last six months</small></div></div>
      <div className="chart" aria-label={data.activity.map(item => `${item.month}: ${item.count}`).join(', ')}>
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data.activity} margin={{ top: 12, right: 16, left: -18, bottom: 2 }}>
            <CartesianGrid stroke="var(--line)" vertical={false} />
            <XAxis dataKey="month" tickFormatter={month => new Date(month + '-15').toLocaleDateString(undefined, { month: 'short' })} stroke="var(--muted)" axisLine={false} tickLine={false} fontSize={12} />
            <YAxis allowDecimals={false} domain={[0, (maximum: number) => Math.max(2, maximum)]} stroke="var(--muted)" axisLine={false} tickLine={false} fontSize={12} />
            <Tooltip contentStyle={tooltip} /><Area name="Meetings" type="monotone" dataKey="count" stroke="#7863ec" strokeWidth={3} fill="#7863ec" fillOpacity={0.14} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </section>
    <section className="panel"><div className="panel-head"><div><h2>Task completion</h2><small>Progress across all meetings</small></div></div>
      <div className="chart pie" aria-label={`${completed} completed, ${pending} open`}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart><Pie data={total ? [{ name: 'Completed', value: completed }, { name: 'Open', value: pending }] :
            [{ name: 'No tasks', value: 1 }]} dataKey="value" innerRadius={59} outerRadius={76} stroke="none" startAngle={90} endAngle={-270}>
            <Cell fill={total ? '#7863ec' : 'var(--line)'} />{total > 0 && <Cell fill="var(--line)" />}
          </Pie>{total > 0 && <Tooltip contentStyle={tooltip} />}</PieChart>
        </ResponsiveContainer>
        <div className="pie-label"><strong>{total ? Math.round(completed / total * 100) + '%' : '0%'}</strong><small>Complete</small></div>
      </div>
      <div className="legend"><span><i /> {completed} completed</span><span><i /> {pending} open</span></div>
    </section>
  </div>
}
