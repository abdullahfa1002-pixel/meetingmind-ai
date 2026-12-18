import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AudioWaveform, Brain, FolderOpen, LayoutDashboard, ListTodo, Moon, Settings2, Sun, UploadCloud } from 'lucide-react'
import { motion, useReducedMotion } from 'framer-motion'
import { BrowserRouter, Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { Notifications } from './components'
import { Dashboard } from './dashboard'
import { HistoryPage, SettingsPage, UploadPage } from './management'
import { MeetingPage } from './meeting'
import { TasksPage } from './tasks'
import './styles.css'

const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 2000 } } })
const links = [
  { url: '/', name: 'Dashboard', Icon: LayoutDashboard },
  { url: '/upload', name: 'Upload meeting', Icon: UploadCloud },
  { url: '/meetings', name: 'Meetings', Icon: FolderOpen },
  { url: '/tasks', name: 'Action items', Icon: ListTodo },
  { url: '/settings', name: 'Settings', Icon: Settings2 },
]

function App() {
  const [dark, setDark] = useState(() => (localStorage.getItem('meetingmind-theme') ??
    (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark')
  const location = useLocation()
  const reducedMotion = useReducedMotion()
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    localStorage.setItem('meetingmind-theme', dark ? 'dark' : 'light')
  }, [dark])
  useEffect(() => { window.scrollTo(0, 0) }, [location.pathname])
  const toggle = () => setDark(value => !value)
  return <div className="shell">
    <a href="#main" className="skip-link">Skip to content</a>
    <aside className="sidebar">
      <Link className="brand" to="/"><span aria-hidden="true"><Brain size={22} /><AudioWaveform className="brand-wave" size={13} /></span><strong>MeetingMind <b>AI</b></strong></Link>
      <nav aria-label="Main navigation">
        {links.map(({ url, name, Icon }) => <NavLink key={url} end={url === '/'} to={url} title={name}><Icon size={19} /><span>{name}</span></NavLink>)}
      </nav>
      <div className="sidebar-footer"><span className="local-dot" /> Local workspace</div>
    </aside>
    <div className="workspace">
      <div className="topbar"><span>{links.find(item => item.url === location.pathname)?.name ?? 'Meeting workspace'}</span>
        <button className="icon" title={dark ? 'Enable light theme' : 'Enable dark theme'} aria-label={dark ? 'Enable light theme' : 'Enable dark theme'} onClick={toggle}>
          {dark ? <Sun size={19} /> : <Moon size={19} />}</button></div>
      <main id="main" tabIndex={-1}>
        <motion.div key={location.pathname} initial={reducedMotion ? false : { opacity: 0.65 }} animate={{ opacity: 1 }} transition={{ duration: 0.16 }}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/upload" element={<UploadPage />} />
            <Route path="/meetings" element={<HistoryPage />} />
            <Route path="/meetings/:id" element={<MeetingPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/settings" element={<SettingsPage dark={dark} toggle={toggle} />} />
            <Route path="*" element={<section className="panel"><h1>Page not found</h1><Link to="/">Return to dashboard</Link></section>} />
          </Routes>
        </motion.div>
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={client}><BrowserRouter><Notifications><App /></Notifications></BrowserRouter></QueryClientProvider>,
)
