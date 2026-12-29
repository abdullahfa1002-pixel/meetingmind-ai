import { lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AudioWaveform, Brain, Moon, Sun } from 'lucide-react'
import { motion, useReducedMotion } from 'framer-motion'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import { Loading, Notifications } from './components'
import { Dashboard, workspaceLinks } from './dashboard'
import './styles.css'
const MeetingPage = lazy(() => import('./meeting').then(module => ({ default: module.MeetingPage })))
const HistoryPage = lazy(() => import('./management').then(module => ({ default: module.HistoryPage })))
const SettingsPage = lazy(() => import('./management').then(module => ({ default: module.SettingsPage })))
const UploadPage = lazy(() => import('./management').then(module => ({ default: module.UploadPage })))
const TasksPage = lazy(() => import('./tasks').then(module => ({ default: module.TasksPage })))

const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 2000 } } })
function App() {
  const [dark, setDark] = useState(() => (localStorage.getItem('meetingmind-theme') ?? 'dark') === 'dark')
  const location = useLocation()
  const reducedMotion = useReducedMotion()
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light'
    localStorage.setItem('meetingmind-theme', dark ? 'dark' : 'light')
  }, [dark])
  useEffect(() => { window.scrollTo(0, 0) }, [location.pathname])
  const toggle = () => setDark(value => !value)
  const activeUrl = location.pathname + location.search
  if (location.pathname === '/') return <Dashboard dark={dark} toggleTheme={toggle} />
  return <div className="shell">
    <a href="#main" className="skip-link">Skip to content</a>
    <aside className="sidebar">
      <Link className="brand" to="/"><span aria-hidden="true"><Brain size={22} /><AudioWaveform className="brand-wave" size={13} /></span><strong>MeetingMind <b>AI</b></strong></Link>
      <nav aria-label="Main navigation">
        {workspaceLinks.map(([url, name, Icon]) => <Link key={url} to={url} title={name} className={activeUrl === url ? 'active' : ''}
          aria-current={activeUrl === url ? 'page' : undefined}><Icon size={19} /><span>{name}</span></Link>)}
      </nav>
      <div className="sidebar-footer"><span className="local-dot" /> Local workspace</div>
    </aside>
    <div className="workspace">
      <div className="topbar"><span>{workspaceLinks.find(([url]) => url === activeUrl)?.[1] ?? 'Meeting workspace'}</span>
        <button className="icon" title={dark ? 'Enable light theme' : 'Enable dark theme'} aria-label={dark ? 'Enable light theme' : 'Enable dark theme'} onClick={toggle}>
          {dark ? <Sun size={19} /> : <Moon size={19} />}</button></div>
      <main id="main" tabIndex={-1}>
        <motion.div key={location.pathname} initial={reducedMotion ? false : { opacity: 0.65 }} animate={{ opacity: 1 }} transition={{ duration: 0.16 }}>
          <Suspense fallback={<Loading />}><Routes>
            <Route path="/upload" element={<UploadPage />} />
            <Route path="/meetings" element={<HistoryPage key={location.search} />} />
            <Route path="/meetings/:id" element={<MeetingPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/settings" element={<SettingsPage dark={dark} toggle={toggle} />} />
            <Route path="*" element={<section className="panel"><h1>Page not found</h1><Link to="/">Return to dashboard</Link></section>} />
          </Routes></Suspense>
        </motion.div>
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={client}><BrowserRouter><Notifications><App /></Notifications></BrowserRouter></QueryClientProvider>,
)
