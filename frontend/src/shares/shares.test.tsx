/**
 * NOTES-13 Teilen on the page: the dialog of the module teilen on nexnotes' routes (the module's own tests are in
 * `nexteilen.test.tsx`), "Mit mir geteilt" with rights, notices and leaving, the question before a note leaves a shared folder,
 * and the read links in "Mein Konto". The editor's part (no toolbar for a reader, no passing on) is in
 * `notes/notes.test.tsx`.
 */
import { act, type ReactNode } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'

import { hideNotice } from '../folders/notice'
import { AuthProvider } from '../state/auth'
import i18n from '../i18n'
import type { Sharing } from '../vendor/nexteilen/teilen'
import { SHARES_CHANGED_EVENT, type WithMe } from './api'
import { askMoveOut } from './moveAsk'
import { MoveQuestion } from './MoveQuestion'
import { ReadLinksCard } from './ReadLinksCard'
import { ShareDialog } from './ShareDialog'
import { SharedFolderPage, SharedPage } from './SharedPage'

type Call = { method: string; path: string; query: string; body: Record<string, unknown> | undefined }
let calls: Call[] = []
let sharing: Sharing
let withMe: WithMe
let moveCheck: { id: string; title: string; people: string[] }[]
let links: Record<string, unknown>[]
let root: Root
let box: HTMLDivElement

const person = (id: number, name: string) => ({ id, name, picture: null, letter: name.slice(0, 1), hue: id * 40, color: null })
const tester = person(1, 'Tester')
const anna = person(2, 'Anna')
const lena = person(3, 'Lena')
let role: 'member' | 'operator' = 'member'
const ME = {
  id: 1, name: 'tester', display_name: 'Tester', email: 'tester@example.com', sign_in: 'password', language: 'en',
  two_factor: false, two_factor_recovery_left: 0, version: '0.1.0', whats_new_seen: '0.1.0',
}

function reply(status: number, body: unknown): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function answer(call: Call): Response {
  const { method, path, body } = call
  if (method === 'GET' && path === '/api/setup') return reply(200, { needs_setup: false, signed_in: true, code_required: true, version: '0.1.0', min_password: 12 })
  if (method === 'GET' && path === '/api/auth/me') return reply(200, { ...ME, role })
  if (method === 'GET' && path === '/api/sharing/note/n1') return reply(200, sharing)
  if (method === 'GET' && path === '/api/sharing/people') return reply(200, { people: [anna, lena] })
  const chosen = /^\/api\/sharing\/note\/n1\/people\/(\d+)$/.exec(path)
  if (chosen && method === 'PUT') {
    const who = [anna, lena].find((each) => each.id === Number(chosen[1]))!
    sharing = { ...sharing, people: [...sharing.people, { person: who, level: body!.level as 'read' | 'edit', since: null }] }
    return reply(200, sharing)
  }
  if (method === 'DELETE' && /^\/api\/read-links\/\d+$/.test(path)) {
    links = links.filter((link) => `/api/read-links/${link.id}` !== path)
    return reply(204, null)
  }
  if (method === 'GET' && path === '/api/read-links') return reply(200, links)
  if (method === 'GET' && path === '/api/shares/with-me') return reply(200, withMe)
  if (method === 'DELETE' && path.startsWith('/api/shares/with-me/')) {
    const [, , , , kind, id] = path.split('/')
    withMe = { ...withMe, groups: withMe.groups.map((group) => ({ ...group, items: group.items.filter((item) => !(item.kind === kind && item.id === id)) })).filter((group) => group.items.length) }
    return reply(204, null)
  }
  if (method === 'DELETE' && path.startsWith('/api/shares/notices/')) {
    withMe = { ...withMe, notices: [] }
    return reply(204, null)
  }
  if (method === 'POST' && path === '/api/shares/move-check') return reply(200, { notes: moveCheck })
  if (method === 'POST' && path === '/api/folders/f1/duplicate')
    return reply(201, { folder: { id: 'c1', parent_id: null, name: body!.name, icon: '', color: '', position: null, count: 0 }, folders: 3, notes: body!.notes ? 8 : 0, left_locked: 0 })
  if (method === 'GET' && path === '/api/folders') return reply(200, { inbox: { id: 'inbox', count: 0 }, folders: [{ id: 'c1', parent_id: null, name: 'Holiday', icon: '', color: '', position: 0, count: 0 }] })
  if (method === 'GET' && path === '/api/shared-folders/f1')
    return reply(200, { id: 'f1', name: 'Family holiday 2027', icon: '', color: '', level: 'read', owner: { id: 2, name: 'Anna' }, folders: [] })
  return reply(404, { detail: { code: 'not_found', message: 'Not found.' } })
}

async function settle(rounds = 20, ms = 0): Promise<void> {
  for (let i = 0; i < rounds; i++) await act(async () => await new Promise((resolve) => setTimeout(resolve, ms)))
}

async function render(node: ReactNode): Promise<void> {
  await act(async () => root.render(<MemoryRouter>{node}</MemoryRouter>))
  await settle()
}

const $ = (testId: string) => document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
const $$ = (testId: string) => [...document.body.querySelectorAll<HTMLElement>(`[data-testid="${testId}"]`)]

beforeAll(async () => {
  await i18n.changeLanguage('en')
})

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  calls = []
  role = 'member'
  sharing = {
    thing: { kind: 'note', id: 'n1', name: 'Lentil soup' },
    levels: ['read', 'edit'],
    default_level: 'read',
    owner: tester,
    people: [],
    me: { id: 1, level: 'owner', operator: false, may_leave: false, leave_refused: 'share_owner' },
    guest: { offered: true, allowed: true, link: null },
  }
  withMe = {
    count: 3,
    notices: [{ id: 1, reason: 'ended', kind: 'note', title: 'Parents evening notes', owner: 'Lena', at: '2026-11-20T10:00:00Z' }],
    groups: [
      {
        owner: { id: 2, name: 'Anna', avatar: null },
        items: [
          { kind: 'folder', id: 'f1', title: 'Family holiday 2027', level: 'edit', updated_at: '2026-11-21T09:00:00Z', icon: '', color: '', notes: 8 },
          { kind: 'note', id: 'n7', title: 'Birthday list', level: 'read', updated_at: '2026-11-18T09:00:00Z', icon: '', color: '' },
        ],
      },
      { owner: { id: 3, name: 'Lena', avatar: null }, items: [{ kind: 'note', id: 'n8', title: 'Barbecue', level: 'edit', updated_at: null, icon: '', color: '' }] },
    ],
  }
  moveCheck = []
  links = [
    { id: 4, note_id: 'n1', title: 'Lentil soup', expires_on: '2026-11-28', expires_at: '', created_at: '', expired: false },
    { id: 5, note_id: 'n2', title: 'Packing list', expires_on: '2026-11-01', expires_at: '', created_at: '', expired: true },
    { id: 6, note_id: 'n3', title: 'Recipe', expires_on: null, expires_at: null, created_at: '', expired: false, path: '/l/TOKEN-abcdefghijklmnopqrstuvwxyz0123456789' },
  ]
  vi.stubGlobal('fetch', async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://localhost')
    const call = { method: init?.method ?? 'GET', path: url.pathname, query: url.search, body: init?.body ? JSON.parse(String(init.body)) : undefined }
    calls.push(call)
    return answer(call)
  })
  box = document.createElement('div')
  document.body.append(box)
  root = createRoot(box)
})

afterEach(async () => {
  await act(async () => root.unmount())
  box.remove()
  for (const leftover of document.querySelectorAll('[role="dialog"]')) leftover.closest('.fixed')?.remove()
  act(() => hideNotice())
  vi.unstubAllGlobals()
})

/** Where the address went (the dialog's link to the accounts). */
function Place() {
  const location = useLocation()
  return <output data-testid="place">{location.pathname + location.search}</output>
}

/** The dialog for a signed-in account, as the app shows it; `closed` counts how often it was closed. */
async function signedIn(closed: { count: number }): Promise<void> {
  await act(async () =>
    root.render(
      <MemoryRouter initialEntries={['/notes/n1']}>
        <AuthProvider>
          <Place />
          <Routes>
            <Route path="*" element={<ShareDialog kind="note" id="n1" title="Lentil soup" onClose={() => void closed.count++} />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    ),
  )
  await settle()
}

describe('the share dialog', () => {
  it('NOTES-13 AC-1 is the module teilen\'s on nexnotes\' routes: every account with its picture, a tap shares to read, the note\'s link for guests', async () => {
    const closed = { count: 0 }
    let heard = 0
    const hear = () => void heard++
    window.addEventListener(SHARES_CHANGED_EVENT, hear)
    await signedIn(closed)
    expect(calls.map((call) => `${call.method} ${call.path}`)).toEqual(expect.arrayContaining(['GET /api/sharing/note/n1', 'GET /api/sharing/people']))
    expect(document.body.querySelector('[role="dialog"]')!.textContent).toContain('Share “Lentil soup”')
    // Nobody's address anywhere in the dialog.
    expect(document.body.textContent).not.toContain('@example.com')
    const anna = $$('share-person').find((element) => element.textContent?.includes('Anna'))!
    await act(async () => anna.click())
    await settle()
    expect(calls.find((call) => call.method === 'PUT')).toMatchObject({ path: '/api/sharing/note/n1/people/2', body: { level: 'read' } })
    expect(heard).toBe(1)
    expect($('share-guest')).not.toBeNull()
    await act(async () => $('share-done')!.click())
    expect(closed.count).toBe(1)
    window.removeEventListener(SHARES_CHANGED_EVENT, hear)
  })

  it('NOTES-13 AC-1 the hint on new people leads the operator to the accounts', async () => {
    role = 'operator'
    sharing = { ...sharing, me: { ...sharing.me, operator: true } }
    await signedIn({ count: 0 })
    expect($('share-invite-link')!.getAttribute('href')).toBe('/settings/accounts')
  })
})

describe('"Shared with me"', () => {
  it('NOTES-13 AC-3 AC-5 AC-6 by owner with the right, what went and why, and leaving', async () => {
    await render(<SharedPage />)
    const groups = $$('shared-group')
    expect(groups.map((group) => group.querySelector('h2')!.textContent)).toEqual(['Afrom Anna', 'Lfrom Lena'])
    const items = $$('shared-item')
    expect(items[0].textContent).toContain('Family holiday 2027')
    expect(items[0].textContent).toContain('Folder · 8 notes')
    expect(items.map((item) => item.querySelector('[data-testid="shared-level"]')!.textContent)).toEqual(['edit', 'read', 'edit'])
    expect(items[0].querySelector('a')!.getAttribute('href')).toBe('/shared/folder/f1')
    expect(items[1].querySelector('a')!.getAttribute('href')).toBe('/notes/n7')
    expect($('shared-notice')!.textContent).toContain('“Parents evening notes” is not here any more: Lena stopped sharing it.')
    await act(async () => items[1].querySelector<HTMLButtonElement>('[data-testid="shared-leave"]')!.click())
    await settle()
    expect(calls.find((call) => call.method === 'DELETE')!.path).toBe('/api/shares/with-me/note/n7')
    expect($$('shared-item').map((item) => item.querySelector('a')!.textContent)).not.toContain(expect.stringContaining('Birthday list'))
    expect($$('shared-item')).toHaveLength(2)
  })

  it('NOTES-29 AC-6 a folder shared with me has "Duplicate …": the copy is made on the web\'s way and named', async () => {
    await render(<SharedPage />)
    const items = $$('shared-item')
    // Folders only: a shared note has no "Duplicate …" here.
    expect(items.map((item) => Boolean(item.querySelector('[data-testid="shared-duplicate"]')))).toEqual([true, false, false])
    await act(async () => items[0].querySelector<HTMLButtonElement>('[data-testid="shared-duplicate"]')!.click())
    await settle()
    const dialog = $('duplicate-folder')!
    expect(document.body.querySelector('[role="dialog"]')!.textContent).toContain('Duplicate “Family holiday 2027”')
    const field = dialog.querySelector('input')!
    expect(field.value).toBe('Family holiday 2027 (Copy)')
    await act(async () => $('duplicate-notes')!.click())
    await act(async () => dialog.querySelector<HTMLButtonElement>('button[type="submit"]')!.click())
    await settle()
    expect(calls.find((call) => call.method === 'POST')).toMatchObject({ path: '/api/folders/f1/duplicate', body: { name: 'Family holiday 2027 (Copy)', notes: true } })
    expect($('duplicate-folder')).toBeNull()
  })

  it('NOTES-29 AC-6 the page of a folder shared with me has "Duplicate …" in its head', async () => {
    await act(async () =>
      root.render(
        <MemoryRouter initialEntries={['/shared/folder/f1']}>
          <Routes>
            <Route path="/shared/folder/:id" element={<SharedFolderPage />} />
          </Routes>
        </MemoryRouter>,
      ),
    )
    await settle()
    const button = $('shared-duplicate')!
    expect(button.getAttribute('aria-label')).toBe('Duplicate …')
    await act(async () => button.click())
    await settle()
    expect($('duplicate-folder')!.querySelector('input')!.value).toBe('Family holiday 2027 (Copy)')
  })

  it('NOTES-13 EC-4 an owner deleted: the notice says the account went', async () => {
    withMe = { count: 0, groups: [], notices: [{ id: 2, reason: 'owner_gone', kind: 'folder', title: 'School', owner: 'Lena', at: '' }] }
    await render(<SharedPage />)
    expect($('shared-notice')!.textContent).toContain('“School” is not here any more: the account of Lena was deleted.')
    expect($('shared-empty')).not.toBeNull()
  })
})

describe('moving out of a shared folder', () => {
  it('NOTES-13 EC-2 asks whether the note may stop being shared; cancel keeps it, move lets it go', async () => {
    await render(<MoveQuestion />)
    moveCheck = []
    expect(await askMoveOut(['n1'], 'x')).toBe(true)
    moveCheck = [{ id: 'n1', title: 'Shopping', people: ['Anna', 'Lena'] }]
    let answered: boolean | null = null
    await act(async () => {
      void askMoveOut(['n1'], null).then((value) => (answered = value))
    })
    await settle()
    expect($('share-move-question')!.textContent).toContain('“Shopping” is in a shared folder. Anywhere else it is no longer shared with: Anna, Lena.')
    await act(async () => [...document.querySelectorAll<HTMLButtonElement>('[data-testid="share-move-question"] button')].find((element) => element.textContent === 'Cancel')!.click())
    await settle()
    expect(answered).toBe(false)
    expect($('share-move-question')).toBeNull()
    await act(async () => {
      void askMoveOut(['n1'], null).then((value) => (answered = value))
    })
    await settle()
    await act(async () => $('share-move-go')!.click())
    await settle()
    expect(answered).toBe(true)
  })
})

describe('"My account"', () => {
  it('NOTES-13 AC-13 lists every read link with its note and day and revokes each', async () => {
    await render(<ReadLinksCard />)
    const rows = $$('read-link')
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining('Lentil soup'),
      expect.stringContaining('Packing list'),
      expect.stringContaining('Recipe'),
    ])
    expect(rows[0].textContent).toContain('until ')
    expect(rows[1].textContent).toContain('expired on')
    // A link without a last day (made in the dialog since 1.3.0) holds until revoked.
    expect(rows[2].textContent).toContain('until you revoke it')
    await act(async () => rows[0].querySelector<HTMLButtonElement>('[data-testid="read-link-revoke"]')!.click())
    await settle()
    expect(calls.find((call) => call.method === 'DELETE')!.path).toBe('/api/read-links/4')
    expect($$('read-link')).toHaveLength(2)
  })
})
