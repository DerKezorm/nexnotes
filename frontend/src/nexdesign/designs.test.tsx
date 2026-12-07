/**
 * Designs from nexdesign in notes (verbinden 0.5.0, "Einfügen › Design", DESIGN-23) on the page: the tool "Design" only
 * where one writes, the dialog (the designs changed last, by words, the hint, empty and without hits, more than fit,
 * without nexdesign the way to Connections), the design at the caret as a link card, and the card with "Bild vom …",
 * "Auffrischen" (only with nexdesign connected), "In nexdesign öffnen" and "Design entfernen". The server's side is in
 * `backend/tests/test_verbinden_nexdesign.py`.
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
import { designOf, designPage } from './api'
import { DesignCardBlock } from './DesignCard'
import { forgetDesignStatus } from './status'
// In the order main.tsx registers them.
import '../contacts/register'
import '../boards/register'
import './register'

const AT = 1765101600000
const HREF = `https://design.example.com/design/d_flyer#nexnotes-design=${AT}`
const FLYER = { id: 'd_flyer', name: 'Sommerfest <b>2026</b>', updated: '2026-12-07T10:00:00+00:00', open: 'https://design.example.com/design/d_flyer' }

type Call = { method: string; path: string; query: URLSearchParams; body: Record<string, unknown> | undefined }
let calls: Call[] = []
let connected = true
let gone = false
let away = false
let designs: (typeof FLYER)[] = [FLYER]
let more = false
let hold: Promise<void> | null = null
let root: Root
let box: HTMLDivElement
const editors: Editor[] = []
const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

async function answer(call: Call): Promise<Response> {
  if (call.path === '/api/nexdesign/status') return reply(200, { connected })
  if (call.path === '/api/nexdesign/designs') {
    if (!connected) return reply(409, { detail: { code: 'nexdesign_not_connected', message: 'x' } })
    const words = (call.query.get('q') ?? '').toLowerCase()
    return reply(200, { designs: designs.filter((one) => one.name.toLowerCase().includes(words)), more })
  }
  if (call.method === 'POST' && call.path === '/api/notes/n1/designs') {
    if (hold) await hold
    if (away) return reply(502, { detail: { code: 'nexdesign_unreachable', message: 'x' } })
    if (gone) return reply(404, { detail: { code: 'design_gone', message: 'x' } })
    return reply(200, { href: call.body!.href ? HREF.replace(String(AT), String(AT + 60_000)) : HREF, title: FLYER.name, site: 'nexdesign', description: null, image: 'D3s1gnP1cture_00000001' })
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
  const field = document.body.querySelector<HTMLInputElement>('[data-testid="design-search"] input, input[data-testid="design-search"]')!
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
  away = false
  designs = [FLYER]
  hold = null
  forgetDesignStatus()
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

describe('Einfügen › Design (nexdesign, verbinden 0.5.0)', () => {
  it('the tool "Design" stands after "Board", only in a note one may write', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    const tools = Array.from(document.querySelectorAll('[data-testid^="tool-"]')).map((tool) => tool.getAttribute('data-testid'))
    expect(tools.slice(tools.indexOf('tool-link'), tools.indexOf('tool-link') + 4)).toEqual(['tool-link', 'tool-contact', 'tool-board', 'tool-design'])
    expect($('tool-design')?.getAttribute('aria-label')).toBe('Design')
    for (const [given, sealed] of [[head({ can_write: false }), false], [head(), true], [head({ locked: true }), false], [head({ deleted_at: '2026-12-01' }), false]] as const) {
      await render(<Tools editor={editor} head={given} sealed={sealed} />)
      expect($('tool-design')).toBeNull()
    }
  })

  it('AC-1, AC-5, EC-7: the dialog lists the designs with picture and name as text, finds by words, says the hint', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-design'))
    await wait(300)
    expect(document.querySelector('[role="dialog"]')?.textContent).toContain('Design einfügen')
    const field = document.body.querySelector<HTMLInputElement>('input[data-testid="design-search"], [data-testid="design-search"] input')!
    expect(field.placeholder).toBe('Name des Designs oder Wörter darauf')
    expect(document.body.innerHTML).toContain('In nexdesign suchen')
    expect(calls.filter((call) => call.path === '/api/nexdesign/designs').map((call) => call.query.get('q'))).toEqual([''])
    const rows = document.querySelectorAll<HTMLElement>('[data-testid="design-result"]')
    expect(rows).toHaveLength(1)
    expect(rows[0].textContent).toBe('Sommerfest <b>2026</b>')
    expect(rows[0].querySelector('b')).toBeNull()
    expect(rows[0].querySelector('img')?.getAttribute('src')).toBe('/api/nexdesign/designs/d_flyer/thumb')
    expect($('design-hint')?.textContent).toBe('Mehrseitig: es kommt die erste Seite. Das Bild bleibt, bis du es auffrischst.')
    expect(($('design-insert') as HTMLButtonElement).disabled).toBe(true)
    await search('nichts')
    expect($('design-none')?.textContent).toBe('Kein Design passt dazu.')
    expect(($('design-insert') as HTMLButtonElement).disabled).toBe(true)
    await search('sommer')
    await click(document.querySelector<HTMLElement>('[data-testid="design-result"]'))
    expect(($('design-insert') as HTMLButtonElement).disabled).toBe(false)
  })

  it('EC-6, EC-13: no designs yet, and more designs than the list holds', async () => {
    designs = []
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-design'))
    await wait(300)
    expect($('design-empty')?.textContent).toBe('Noch keine DesignsGestalte zuerst etwas in nexdesign.')
    expect(($('design-insert') as HTMLButtonElement).disabled).toBe(true)
    designs = [FLYER]
    more = true
    await search('so')
    expect($('design-more')?.textContent).toBe('Es gibt weitere Designs. Gib mehr ein, um sie einzugrenzen.')
    more = false
  })

  it('AC-5, EC-12: "Einfügen" says it fetches the picture, then puts the design at the caret; "Abbrechen" puts nothing', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-design'))
    await wait(300)
    let release = () => {}
    hold = new Promise((done) => (release = done))
    await click(document.querySelector<HTMLElement>('[data-testid="design-result"]'))
    await click($('design-insert'))
    expect($('design-loading')?.textContent).toBe('Bild wird aus nexdesign geholt …')
    hold = null
    release()
    await settle()
    const put = calls.find((call) => call.method === 'POST' && call.path === '/api/notes/n1/designs')
    expect(put?.body).toEqual({ design: 'd_flyer', href: null })
    expect($('design-dialog')).toBeNull()
    const cards = editor.getJSON().content!.filter((node) => node.type === 'linkPreview')
    expect(cards).toEqual([{ type: 'linkPreview', attrs: { href: HREF, title: FLYER.name, site: 'nexdesign', description: null, image: 'D3s1gnP1cture_00000001' } }])
    await click($('tool-design'))
    await wait(300)
    await click(Array.from(document.querySelectorAll<HTMLElement>('[role="dialog"] button')).find((button) => button.textContent === 'Abbrechen')!)
    expect(editor.getJSON().content!.filter((node) => node.type === 'linkPreview')).toHaveLength(1)
  })

  it('EC-3: without nexdesign the dialog says so and leads to the card under Connections', async () => {
    connected = false
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-design'))
    expect($('design-not-connected')?.textContent).toContain('nexnotes ist noch nicht mit deinem nexdesign verbunden. Verbinde es unter Mein Konto › Verbindungen; danach kannst du Designs mit ihrem Bild in Notizen einfügen.')
    expect($('design-search')).toBeNull()
    expect($('design-to-connections')?.textContent).toBe('Zu den Verbindungen')
    await click($('design-to-connections'))
    expect($('connections-page')).not.toBeNull()
  })
})

describe('the design card (AC-2, AC-3, AC-5, EC-1, EC-2, EC-12)', () => {
  const attrs = { href: HREF, title: 'Sommerfest <b>2026</b>', image: 'D3s1gnP1cture_00000001' }

  it('the address names nexdesign, the design and the moment of its picture; a click opens the design', () => {
    expect(designOf(HREF)).toEqual({ base: 'https://design.example.com', design: 'd_flyer', at: AT })
    expect(designOf('https://design.example.com/design/d_flyer')).toBeNull()
    expect(designOf('https://canvas.example.com/b/brd_raumplan#nexnotes-board=1')).toBeNull()
    expect(designPage(HREF)).toBe('https://design.example.com/design/d_flyer')
  })

  it('shows picture, name, "Bild vom …" and the three buttons; "Auffrischen" says it fetches and keeps the old picture until then', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    const refreshed: unknown[] = []
    const removed: unknown[] = []
    await render(<DesignCardBlock noteId="n1" attrs={attrs} editable onRemove={() => removed.push(1)} onRefreshed={(fresh) => refreshed.push(fresh)} />)
    expect($('design-card-picture')?.getAttribute('src')).toContain('D3s1gnP1cture_00000001')
    expect($('design-card-title')?.textContent).toBe('Sommerfest <b>2026</b>')
    expect($('design-card-taken')?.textContent).toMatch(/^Bild vom .*2025/)
    expect([$('design-card-refresh')?.textContent, $('design-card-open')?.textContent, $('design-card-remove')?.textContent]).toEqual(['Auffrischen', 'In nexdesign öffnen', 'Design entfernen'])
    await click($('design-card-open'))
    expect(open).toHaveBeenCalledWith('https://design.example.com/design/d_flyer', '_blank', 'noopener,noreferrer')
    let release = () => {}
    hold = new Promise((done) => (release = done))
    await click($('design-card-refresh'))
    expect($('design-card-loading')?.textContent).toBe('Bild wird aus nexdesign geholt …')
    expect($('design-card-picture')).not.toBeNull()
    hold = null
    release()
    await settle()
    const put = calls.find((call) => call.method === 'POST' && call.path === '/api/notes/n1/designs')
    expect(put?.body).toEqual({ design: 'd_flyer', href: HREF })
    expect(refreshed).toHaveLength(1)
    await click($('design-card-remove'))
    expect(removed).toHaveLength(1)
  })

  it('EC-1, EC-2: gone or away is said in the words of the spec, the card keeps its last picture', async () => {
    gone = true
    await render(<DesignCardBlock noteId="n1" attrs={attrs} editable onRemove={() => {}} onRefreshed={() => {}} />)
    await click($('design-card-refresh'))
    expect($('design-card-problem')?.textContent).toBe('Dieses Design gibt es in nexdesign nicht mehr, oder nexnotes darf es nicht mehr lesen. Das Bild bleibt der letzte Stand.')
    expect($('design-card-picture')).not.toBeNull()
    gone = false
    away = true
    await click($('design-card-refresh'))
    expect($('design-card-problem')?.textContent).toBe('nexdesign ist gerade nicht erreichbar; das Bild bleibt der letzte Stand.')
    expect($('design-card-picture')).not.toBeNull()
  })

  it('AC-2: without nexdesign connected the card says so instead of "Auffrischen"; one who only reads sees neither', async () => {
    connected = false
    await render(<DesignCardBlock noteId="n1" attrs={attrs} editable onRemove={() => {}} onRefreshed={() => {}} />)
    expect($('design-card-refresh')).toBeNull()
    expect($('design-card-not-connected')?.textContent).toBe('nexdesign ist nicht mit deinem Konto verbunden.')
    expect($('design-card-open')).not.toBeNull()
    connected = true
    forgetDesignStatus()
    await render(<DesignCardBlock noteId="n1" attrs={{ ...attrs, title: 'Zweites' }} editable={false} onRemove={() => {}} onRefreshed={() => {}} />)
    expect($('design-card-refresh')).toBeNull()
    expect($('design-card-remove')).toBeNull()
  })
})
