/**
 * Boards from nexcanvas in notes (verbinden 0.4.0, "Einfügen › Board") on the page: the tool "Board" beside "Kontakt"
 * and "Link" only where one writes, the dialog (the boards changed last, by words, a picture of the one chosen, without
 * nexcanvas the way to Connections), the board at the caret as a link card the format knew before, and the card with
 * "Auffrischen" (only with nexcanvas connected, the last picture kept when the board is gone). The server's side is in
 * `backend/tests/test_verbinden_nexcanvas.py`.
 */
import { Editor } from '@tiptap/core'
import { act, useEffect, type ReactNode } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import * as Y from 'yjs'

import { editorExtensions, editorProps } from '../editor/extensions'
import { useInsertTools } from '../editor/InsertTools'
import { presenceUser } from '../editor/presence'
import { Toolbar } from '../editor/Toolbar'
import { NoteProvider } from '../editor/provider'
import i18n from '../i18n'
import type { NoteHead } from '../notes/api'
import { boardOf, boardPage } from './api'
import { BoardCardBlock } from './BoardCard'
import { drawing } from './picture'
import { forgetCanvasStatus } from './status'
// In the order main.tsx registers them: the contact first, then the board.
import '../contacts/register'
import './register'

const AT = 1764756000000
const HREF = `https://canvas.example.com/b/brd_raumplan#nexnotes-board=${AT}`
const PNG = 'iVBORw0KGgo='
const SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500"><text>Milch</text></svg>'
const RAUMPLAN = { id: 'brd_raumplan', title: 'Raumplan', space: { name: 'Schule', symbol: 'school', color: '#f2643f' }, updated: '2026-12-03T10:00:00+00:00', open: 'https://canvas.example.com/b/brd_raumplan' }

type Call = { method: string; path: string; query: URLSearchParams; body: Record<string, unknown> | undefined }
let calls: Call[] = []
let connected = true
let gone = false
let root: Root
let box: HTMLDivElement
const editors: Editor[] = []
const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function answer(call: Call): Response {
  if (call.path === '/api/canvas/status') return reply(200, { connected })
  if (call.path === '/api/canvas/boards') {
    if (!connected) return reply(409, { detail: { code: 'nexcanvas_not_connected', message: 'x' } })
    const words = (call.query.get('q') ?? '').toLowerCase()
    return reply(200, { boards: 'raumplan'.includes(words) ? [RAUMPLAN] : [], more: false })
  }
  if (call.path === '/api/canvas/boards/brd_raumplan/picture') {
    if (gone) return reply(404, { detail: { code: 'board_gone', message: 'x' } })
    return reply(200, { svg: SVG })
  }
  if (call.method === 'POST' && call.path === '/api/notes/n1/boards') {
    if (gone) return reply(404, { detail: { code: 'board_gone', message: 'x' } })
    return reply(200, { href: call.body!.href ? HREF.replace(String(AT), String(AT + 60_000)) : HREF, title: 'Raumplan', site: 'nexcanvas', description: 'Schule', image: call.body!.picture ? 'B0ardP1cture_000000001' : null })
  }
  return reply(404, { detail: { code: 'not_found', message: 'x' } })
}

async function settle(rounds = 20): Promise<void> {
  for (let i = 0; i < rounds; i++) await act(async () => await new Promise((resolve) => setTimeout(resolve, 0)))
}

async function wait(ms: number): Promise<void> {
  await act(async () => await new Promise((resolve) => setTimeout(resolve, ms)))
  await settle()
}

async function render(node: ReactNode): Promise<void> {
  await act(async () =>
    root.render(
      <MemoryRouter initialEntries={['/notes/n1']}>
        <Routes>
          <Route path="/notes/n1" element={node} />
          <Route path="/settings/connections" element={<p data-testid="connections-page">Verbindungen</p>} />
        </Routes>
      </MemoryRouter>,
    ),
  )
  await settle()
}

function makeEditor(html = '<p>Plan:</p>'): Editor {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const doc = new Y.Doc()
  const provider = new NoteProvider('n1', doc, { socket: () => { throw new Error('offline in tests') } })
  const editor = new Editor({ element, extensions: editorExtensions({ doc, provider, me: presenceUser(1, 'Robin'), t, placeholder: '', noteId: 'n1' }), editorProps })
  editor.commands.setContent(html)
  editors.push(editor)
  return editor
}

function Tools({ editor, head, sealed }: { editor: Editor; head: NoteHead | null; sealed: boolean }) {
  const inserts = useInsertTools({ noteId: 'n1', editor, head, sealed })
  useEffect(() => {}, [inserts.open])
  return (
    <>
      <Toolbar editor={editor} onLink={() => {}} inserts={inserts.buttons} />
      {inserts.dialog}
    </>
  )
}

const head = (extra: Partial<NoteHead> = {}) => ({ id: 'n1', title: 'Unterricht', can_write: true, deleted_at: null, ...extra }) as unknown as NoteHead
const $ = (testId: string) => document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`)

async function click(element: HTMLElement | null): Promise<void> {
  expect(element).not.toBeNull()
  await act(async () => element!.click())
  await settle()
}

function type(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
  setter.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
}

async function search(words: string): Promise<void> {
  const field = document.body.querySelector<HTMLInputElement>('[data-testid="board-search"] input, input[data-testid="board-search"]')!
  await act(async () => type(field, words))
  await wait(300)
}

beforeAll(async () => {
  await i18n.changeLanguage('de')
  const noRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList
  Range.prototype.getClientRects = noRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
  Element.prototype.getClientRects = noRects
})

afterAll(async () => {
  await i18n.changeLanguage('en')
})

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  calls = []
  connected = true
  gone = false
  forgetCanvasStatus()
  vi.spyOn(drawing, 'toPng').mockResolvedValue(PNG)
  vi.stubGlobal('fetch', async (input: string, init?: RequestInit) => {
    const url = new URL(input, 'http://localhost')
    const call = { method: init?.method ?? 'GET', path: url.pathname, query: url.searchParams, body: init?.body ? JSON.parse(String(init.body)) : undefined }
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
  for (const editor of editors.splice(0)) editor.destroy()
  for (const leftover of document.querySelectorAll('[role="dialog"]')) (leftover.closest('.fixed') ?? leftover).remove()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Einfügen › Board (nexcanvas, verbinden 0.4.0)', () => {
  it('the tool "Board" stands beside "Kontakt" and "Link", only in a note one may write', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    const tools = Array.from(document.querySelectorAll('[data-testid^="tool-"]')).map((tool) => tool.getAttribute('data-testid'))
    expect(tools.slice(tools.indexOf('tool-link'), tools.indexOf('tool-link') + 3)).toEqual(['tool-link', 'tool-contact', 'tool-board'])
    expect($('tool-board')?.getAttribute('aria-label')).toBe('Board')
    for (const [given, sealed] of [[head({ can_write: false }), false], [head(), true], [head({ locked: true }), false], [head({ deleted_at: '2026-12-01' }), false]] as const) {
      await render(<Tools editor={editor} head={given} sealed={sealed} />)
      expect($('tool-board')).toBeNull()
    }
  })

  it('the dialog lists the boards changed last, finds by words and shows the picture of the one chosen', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-board'))
    await wait(300)
    // Without words: the ones changed last.
    expect(calls.filter((call) => call.path === '/api/canvas/boards').map((call) => call.query.get('q'))).toEqual([''])
    expect(document.querySelectorAll('[data-testid="board-result"]')).toHaveLength(1)
    await search('nichts')
    expect($('board-none')?.textContent).toBe('Kein Board passt dazu.')
    await search('raum')
    const rows = document.querySelectorAll<HTMLElement>('[data-testid="board-result"]')
    expect(rows[0].textContent).toContain('Raumplan')
    expect(rows[0].textContent).toContain('Schule')
    expect((($('board-insert') as HTMLButtonElement).disabled)).toBe(true)
    await click(rows[0])
    expect(drawing.toPng).toHaveBeenCalledWith(SVG)
    expect($('board-preview-picture')?.getAttribute('src')).toBe(`data:image/png;base64,${PNG}`)
    expect((($('board-insert') as HTMLButtonElement).disabled)).toBe(false)
  })

  it('"Einfügen" puts the board at the caret as a link card with its picture, name and space', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-board'))
    await search('raum')
    await click(document.querySelector<HTMLElement>('[data-testid="board-result"]'))
    await click($('board-insert'))
    const put = calls.find((call) => call.method === 'POST' && call.path === '/api/notes/n1/boards')
    expect(put?.body).toEqual({ board: 'brd_raumplan', picture: PNG, href: null })
    expect($('board-dialog')).toBeNull()
    const cards = editor.getJSON().content!.filter((node) => node.type === 'linkPreview')
    expect(cards).toEqual([{ type: 'linkPreview', attrs: { href: HREF, title: 'Raumplan', site: 'nexcanvas', description: 'Schule', image: 'B0ardP1cture_000000001' } }])
  })

  it('the picture comes in the look the page shows now, for putting in and for "Auffrischen"', async () => {
    const looks = () => calls.filter((call) => call.path === '/api/canvas/boards/brd_raumplan/picture').map((call) => call.query.get('look'))
    try {
      document.documentElement.setAttribute('data-theme', 'light')
      const editor = makeEditor()
      await render(<Tools editor={editor} head={head()} sealed={false} />)
      await click($('tool-board'))
      await search('raum')
      await click(document.querySelector<HTMLElement>('[data-testid="board-result"]'))
      expect(looks()).toEqual(['light'])
      // The page without the mark is dark.
      document.documentElement.removeAttribute('data-theme')
      await render(<BoardCardBlock noteId="n1" attrs={{ href: HREF, title: 'Raumplan', description: 'Schule', image: null }} editable onRemove={() => {}} onRefreshed={() => {}} />)
      await click($('board-card-refresh'))
      expect(looks()).toEqual(['light', 'dark'])
    } finally {
      document.documentElement.removeAttribute('data-theme')
    }
  })

  it('without nexcanvas the dialog says so and leads to the card under Connections', async () => {
    connected = false
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-board'))
    expect($('board-not-connected')?.textContent).toContain('Mein Konto › Verbindungen')
    expect($('board-search')).toBeNull()
    await click($('board-to-connections'))
    expect($('connections-page')).not.toBeNull()
  })

  it('a picture the browser cannot draw: the board goes in with name and space only', async () => {
    vi.mocked(drawing.toPng).mockResolvedValue(null)
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-board'))
    await search('raum')
    await click(document.querySelector<HTMLElement>('[data-testid="board-result"]'))
    expect($('board-preview')?.textContent).toContain('kein Bild')
    await click($('board-insert'))
    const put = calls.find((call) => call.method === 'POST' && call.path === '/api/notes/n1/boards')
    expect(put?.body?.picture).toBeNull()
  })
})

describe('the board card (N2, N4, N5, F1)', () => {
  const attrs = { href: HREF, title: 'Raumplan', description: 'Schule', image: 'B0ardP1cture_000000001' }

  it('the address names nexcanvas, the board and the moment of its picture; a click opens the board, not the fragment', () => {
    expect(boardOf(HREF)).toEqual({ base: 'https://canvas.example.com', board: 'brd_raumplan', at: AT })
    expect(boardOf('https://canvas.example.com/b/brd_raumplan')).toBeNull()
    expect(boardOf('https://folk.example.com/?k=c1#nexnotes-contact=C0nt4ctR3f3r3nc3_00001')).toBeNull()
    expect(boardPage(HREF)).toBe('https://canvas.example.com/b/brd_raumplan')
  })

  it('shows picture, name, space and when the picture was taken; "Auffrischen" takes a new one over the own connection', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    const refreshed: unknown[] = []
    await render(<BoardCardBlock noteId="n1" attrs={attrs} editable onRemove={() => {}} onRefreshed={(fresh) => refreshed.push(fresh)} />)
    expect($('board-card-picture')?.getAttribute('src')).toContain('B0ardP1cture_000000001')
    expect($('board-card-title')?.textContent).toBe('Raumplan')
    expect($('board-card')?.textContent).toContain('Schule · nexcanvas')
    expect($('board-card-taken')?.textContent).toMatch(/^Bild vom .*2025/)
    await click($('board-card-open'))
    expect(open).toHaveBeenCalledWith('https://canvas.example.com/b/brd_raumplan', '_blank', 'noopener,noreferrer')
    await click($('board-card-refresh'))
    const put = calls.find((call) => call.method === 'POST' && call.path === '/api/notes/n1/boards')
    expect(put?.body).toEqual({ board: 'brd_raumplan', picture: PNG, href: HREF })
    expect(refreshed).toHaveLength(1)
  })

  it('N2: a board gone in nexcanvas is said, the card keeps its last picture', async () => {
    gone = true
    const refreshed: unknown[] = []
    await render(<BoardCardBlock noteId="n1" attrs={attrs} editable onRemove={() => {}} onRefreshed={(fresh) => refreshed.push(fresh)} />)
    await click($('board-card-refresh'))
    expect($('board-card-problem')?.textContent).toContain('gibt es in nexcanvas nicht mehr')
    expect($('board-card-picture')).not.toBeNull()
    expect(refreshed).toEqual([])
  })

  it('F1: without nexcanvas connected, or in a note one only reads, there is no "Auffrischen"; opening stays', async () => {
    connected = false
    await render(<BoardCardBlock noteId="n1" attrs={attrs} editable onRemove={() => {}} onRefreshed={() => {}} />)
    expect($('board-card-refresh')).toBeNull()
    expect($('board-card-open')).not.toBeNull()
    connected = true
    forgetCanvasStatus()
    await render(<BoardCardBlock noteId="n1" attrs={{ ...attrs, title: 'Raumplan 2' }} editable={false} onRemove={() => {}} onRefreshed={() => {}} />)
    expect($('board-card-refresh')).toBeNull()
    expect($('board-card-remove')).toBeNull()
  })

  it('N5: the card shows one picture of the board, no second level and nothing of the cards on it but that picture', async () => {
    await render(<BoardCardBlock noteId="n1" attrs={attrs} editable onRemove={() => {}} onRefreshed={() => {}} />)
    const card = $('board-card')!
    expect(card.querySelectorAll('img')).toHaveLength(1)
    expect(card.querySelectorAll('svg image, iframe, object, embed, foreignObject')).toHaveLength(0)
  })
})
