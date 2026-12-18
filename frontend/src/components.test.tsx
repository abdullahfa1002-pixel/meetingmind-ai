// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { dateLabel, stamp } from './api'
import { MeetingLink, Source } from './components'
import { Highlight } from './meeting'
import { Intelligence } from './intelligence'

afterEach(cleanup)

test('meeting links identify demo content and open the meeting workspace', () => {
  render(<MemoryRouter><MeetingLink meeting={{
    id: 'sample', title: 'Capstone', date: '2026-12-17', duration: 8, demo: true,
    language: 'en', participants: [], media: null, job: { status: 'ready', stage: 'Ready', error: null },
  }} /></MemoryRouter>)
  expect(screen.getByText('Demo')).toBeTruthy()
  expect(screen.getByRole('link').getAttribute('href')).toBe('/meetings/sample')
})

test('transcript highlighting treats punctuation literally', () => {
  const { container } = render(<Highlight search="a+b" text="Use A+B or aab." />)
  expect(container.querySelector('mark')?.textContent).toBe('A+B')
  expect(container.querySelectorAll('mark')).toHaveLength(1)
})

test('evidence timestamp opens the correct source', () => {
  const item = { segment_id: 1, start: 3673, end: 3676, text: 'We chose SQLite.' }
  let selected = 0
  render(<Source item={item} onSeek={value => { selected = value.start }} />)
  fireEvent.click(screen.getByRole('button', { name: stamp(item.start) }))
  expect(selected).toBe(3673)
  expect(dateLabel('2026-12-17')).toContain('17')
})

test('generation keeps provider preferences across tabs and renders an evidence-backed partial quiz', async () => {
  localStorage.setItem('meetingmind.generation', JSON.stringify({ provider: 'local', model: 'fixture' }))
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } })
  const path = '/meetings/example'
  client.setQueryData(['generation-providers'], [{
    id: 'local', label: 'Local model', configured: true, external: false, model: 'default',
  }])
  client.setQueryData(['generations', path, 'study'], [{ id: 9 }])
  client.setQueryData(['generations', path, 'assistant'], [])
  client.setQueryData(['generation', path, 9], {
    id: 9, status: 'partial', stage: 'Partial results available', provider: 'local', model: 'fixture',
    language: 'en', processed: 1, total: 2, elapsed: 4, study_kind: 'quiz', current_validation: true,
    result: { requested: 2, cards: [{ question: 'What does the index store?', answer: 'Keys',
      choices: ['Keys', 'Passwords'], answer_index: 0, sources: [], explanation: 'The index stores keys.' }] },
  })
  const root = (purpose: 'study' | 'assistant') => <QueryClientProvider client={client}>
    <Intelligence key={purpose} path={path} policy="en" purpose={purpose} ready seek={() => {}} />
  </QueryClientProvider>
  const view = render(root('study'))
  expect(screen.getByText('1 of 2 items available')).toBeTruthy()
  expect(screen.getByDisplayValue('fixture')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Keys' }))
  expect(screen.getByText('Correct')).toBeTruthy()
  expect(screen.getByText('Score 1 / 1 answered')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Retry quiz' }))
  expect(screen.getByText('Score 0 / 0 answered')).toBeTruthy()
  view.rerender(root('assistant'))
  expect(screen.getByDisplayValue('fixture')).toBeTruthy()
  localStorage.removeItem('meetingmind.generation')
})
