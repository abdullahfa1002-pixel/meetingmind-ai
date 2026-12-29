import { useEffect, useRef, useState } from 'react'
import { Mic, Pause, Play, Square } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { stamp } from './api'
import { Modal } from './components'

export type TranscriptLine = { id: number; start: number; end: number; text: string; speaker?: string }
const speeds = [1, 1.25, 1.5, 2, .75]
const bars = Array.from({ length: 96 }, (_, i) => Math.round(6 + 34 *
  (.25 + .75 * Math.abs(Math.sin(i * .263))) * (.2 + .8 * Math.abs(Math.cos(i * 1.72)))))

export function TranscriptPlayer({ lines, duration, media }: {
  lines: TranscriptLine[]; duration: number; media: string
}) {
  const audio = useRef<HTMLAudioElement>(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [time, setTime] = useState(0)
  const [error, setError] = useState('')
  const total = Math.max(duration, 1)
  const lineAt = (seconds: number) => lines.reduce((match, line, index) => line.start <= seconds ? index : match, -1)
  const current = lineAt(time)

  function seek(seconds: number) {
    if (audio.current) audio.current.currentTime = Math.min(seconds, Number.isFinite(audio.current.duration) ? audio.current.duration : total)
    setTime(seconds)
  }

  async function toggle() {
    const player = audio.current
    if (!player) return
    if (!player.paused) { player.pause(); return }
    try { await player.play(); setError('') } catch { setError('The recording could not play. Try opening the meeting.') }
  }

  function changeSpeed() {
    const rate = speeds[(speeds.indexOf(speed) + 1) % speeds.length]
    setSpeed(rate)
    if (audio.current) audio.current.playbackRate = rate
  }

  return <>
    {media && <audio ref={audio} src={media} preload="none" onTimeUpdate={event => setTime(event.currentTarget.currentTime)}
      onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} />}
    <div className="meet-player">
      <button type="button" className="meet-play" aria-label={playing ? 'Pause recording' : 'Play recording'}
        onClick={() => void toggle()}>{playing ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}</button>
      <div className="meet-wave">
        <div aria-hidden="true">{bars.map((height, i) => <i key={i} className={i / bars.length <= time / total ? 'played' : ''} style={{ height }} />)}</div>
        <input type="range" aria-label="Seek through recording" min={0} max={total} step={.1} value={Math.min(time, total)}
          onChange={event => seek(Number(event.target.value))} />
      </div>
      <span className="meet-time">{stamp(time)} / {stamp(duration)}</span>
      <button type="button" aria-label={`Playback speed ${speed}x`} className="meet-speed" onClick={changeSpeed}>{speed}x</button>
    </div>
    {error && <p className="meet-message" role="alert">{error}</p>}
    <div className="meet-transcript" aria-label="Timestamped transcript" tabIndex={0}>
      {lines.length ? lines.map((line, i) => <div className={`meet-line ${playing && i === current ? 'current' : ''}`} key={line.id}>
        <button type="button" className="meet-timestamp" onClick={() => seek(line.start)}
          aria-label={`Seek to ${stamp(line.start)}`}>{stamp(line.start)}</button>
        <div>{line.speaker && <strong>{line.speaker}</strong>}<p dir="auto">{line.text}</p></div>
      </div>) : <p className="meet-message">The transcript will appear once processing finishes.</p>}
    </div>
  </>
}

export function RecordMeeting({ close }: { close: () => void }) {
  const navigate = useNavigate()
  const recorder = useRef<MediaRecorder | null>(null)
  const alive = useRef(false)
  const [phase, setPhase] = useState<'ready' | 'starting' | 'recording' | 'finishing'>('ready')
  const [error, setError] = useState('')

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      const current = recorder.current
      if (current?.state === 'recording') current.stop()
      current?.stream.getTracks().forEach(track => track.stop())
    }
  }, [])

  async function start() {
    setError('')
    setPhase('starting')
    let stream: MediaStream | undefined
    try {
      if (!navigator.mediaDevices?.getUserMedia || !('MediaRecorder' in window)) {
        setError('Microphone recording requires HTTPS or localhost in a supported browser.')
        setPhase('ready')
        return
      }
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      if (!alive.current) { stream.getTracks().forEach(track => track.stop()); return }
      const current = new MediaRecorder(stream)
      recorder.current = current
      const pieces: Blob[] = []
      current.ondataavailable = event => { if (event.data.size) pieces.push(event.data) }
      current.onstop = () => {
        current.stream.getTracks().forEach(track => track.stop())
        if (!alive.current) return
        const mime = current.mimeType || pieces[0]?.type || 'audio/webm'
        const extension = mime.includes('mp4') ? 'm4a' : mime.includes('ogg') ? 'ogg' : 'webm'
        if (!pieces.length) { setError('No audio was recorded. Please try again.'); setPhase('ready'); return }
        const file = new File(pieces, `meeting-${Date.now()}.${extension}`, { type: mime })
        navigate('/upload', { state: { recordedFile: file } })
      }
      current.start(1000)
      setPhase('recording')
    } catch {
      stream?.getTracks().forEach(track => track.stop())
      if (!alive.current) return
      setError('Could not access the microphone. Check this site’s permission and your input device.')
      setPhase('ready')
    }
  }

  return <Modal title="Record a meeting" close={close}>
    <p>{phase === 'recording' ? 'Recording from your microphone.' : 'Record from your microphone, then review your recording before uploading.'}</p>
    {error && <p role="alert">{error}</p>}
    <div className="actions">
      {phase === 'recording'
        ? <button type="button" className="primary" onClick={() => { setPhase('finishing'); recorder.current?.stop() }}><Square size={16} /> Stop and review</button>
        : <button type="button" className="primary" disabled={phase !== 'ready'} onClick={() => void start()}><Mic size={16} /> {phase === 'starting' ? 'Waiting for permission…' : phase === 'finishing' ? 'Preparing recording…' : 'Start recording'}</button>}
    </div>
  </Modal>
}
