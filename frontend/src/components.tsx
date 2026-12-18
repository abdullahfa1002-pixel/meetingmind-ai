import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertCircle, Check, Clock3, FileAudio, LoaderCircle, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { dateLabel, errorMessage, stamp, workspaceSignIn, type Evidence, type Meeting } from './api'

const Notice = createContext<(message: string, error?: boolean) => void>(() => {})

export function Notifications({ children }: { children: ReactNode }) {
  const [notice, setNotice] = useState<{ message: string; error: boolean }>()
  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(undefined), 5500)
    return () => window.clearTimeout(timer)
  }, [notice])
  return <Notice.Provider value={(message, error = false) => setNotice({ message, error })}>
    {children}
    {notice && <div className="toast" role={notice.error ? 'alert' : 'status'}>
      {notice.error ? <AlertCircle size={19} /> : <Check size={19} />}
      {notice.message}<button className="icon" aria-label="Dismiss notification" onClick={() => setNotice(undefined)}><X size={16} /></button>
    </div>}
  </Notice.Provider>
}

export function useAction() {
  const notify = useContext(Notice)
  const client = useQueryClient()
  const [busy, setBusy] = useState(false)
  const running = useRef(false)
  return {
    busy, notify,
    async run<T>(operation: () => Promise<T>, message?: string, refresh = true) {
      if (running.current) return
      running.current = true
      setBusy(true)
      try {
        const result = await operation()
        if (refresh) await client.invalidateQueries()
        if (message) notify(message)
        return result
      } catch (error) {
        notify(errorMessage(error), true)
      } finally {
        running.current = false
        setBusy(false)
      }
    },
  }
}

export function PageHead({ title, description, children }: { title: string; description?: string; children?: ReactNode }) {
  return <header className="page-head"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>
    {children && <div className="actions">{children}</div>}
  </header>
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><FileAudio size={28} /><strong>{title}</strong>{children}</div>
}

export function Loading() {
  return <div className="panel skeleton" role="status" aria-label="Loading"><span /><span /><span /></div>
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  const signIn = workspaceSignIn(error)
  return <div className="error-box" role="alert"><AlertCircle size={19} />{errorMessage(error)}
    {signIn ? <a className="button" href={signIn}>Sign in</a> : retry && <button onClick={retry}>Retry</button>}</div>
}

export function Badge({ status }: { status: string }) {
  return <span className={`badge ${status.toLowerCase().replaceAll(' ', '-')}`}>{status}</span>
}

export function MeetingLink({ meeting }: { meeting: Meeting }) {
  return <Link className="meeting-link" to={`/meetings/${meeting.id}`}>
    <span className="mini-icon"><FileAudio size={18} /></span>
    <span className="text-clip"><strong>{meeting.title}</strong><small>{dateLabel(meeting.date)} · {stamp(meeting.duration)}</small></span>
    {meeting.demo && <Badge status="Demo" />}<Badge status={meeting.job.status} />
  </Link>
}

export function Source({ item, onSeek }: { item: Evidence; onSeek?: (item: Evidence) => void }) {
  return <blockquote className="source">
    {onSeek ? <button className="timestamp" title="Jump to transcript" onClick={() => onSeek(item)}>{stamp(item.start)}</button>
      : <span className="timestamp"><Clock3 size={13} />{stamp(item.start)}</span>}
    <span dir="auto">{item.text}{item.uncertain && <><br /><small>Review audio</small></>}</span>
  </blockquote>
}

export function Modal({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return <dialog ref={ref} onCancel={event => { event.preventDefault(); close() }}>
    <header className="panel-head"><h2>{title}</h2><button className="icon" aria-label="Close dialog" onClick={close}><X size={20} /></button></header>
    {children}
  </dialog>
}

export function Busy() {
  return <LoaderCircle size={17} className="spin" aria-hidden="true" />
}
