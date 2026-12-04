/**
 * NOTES-33 Verweise auf Notizen in the page: the link dialog's note search (AC-1), `[[` (AC-2), opening with "Zurück"
 * (AC-3), the symbol (AC-4), "Verweise hierher" (AC-5), renamed headings told to the server (AC-6), targets that are
 * not there (AC-7), a link to the note itself (EC-4), addresses of notes pasted (EC-7). The editor runs as in the app,
 * on a Yjs document; the server's answers and the way into the tabs are stand-ins.
 */
import { Editor, type JSONContent } from '@tiptap/core'
import { TextSelection } from '@tiptap/pm/state'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import * as Y from 'yjs'

const api = vi.hoisted(() => ({
  find: vi.fn(),
  targets: vi.fn(),
  headings: vi.fn(),
  backlinks: vi.fn(),
  anchorsMoved: vi.fn(),
}))
vi.mock('../notelinks/api', async (original) => ({ ...(await original<typeof import('../notelinks/api')>()), noteLinksApi: api }))
const tabs = vi.hoisted(() => ({ openPath: vi.fn(), openNoteInNewTab: vi.fn() }))
vi.mock('../tabs/open', async (original) => ({ ...(await original<typeof import('../tabs/open')>()), ...tabs }))

import i18n from '../i18n'
import { Backlinks } from '../notelinks/Backlinks'
import { resetTargets, takeArrival } from '../notelinks/store'
import { editorExtensions, editorProps } from './extensions'
import { jumpBack, jumpsKey } from './jumps'
import { JumpBar } from './JumpBar'
import { LinkDialog } from './NoteEditor'
import { arrive } from './noteArrival'
import { joinMoves, keepOwnNoteAddresses, noteLinksIn, noteLinksKey, ownNoteAddress } from './notelinks'
import { presenceUser } from './presence'
import { NoteProvider } from './provider'
import { noteHref, noteLink } from './schema.mjs'

const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)
const made: Editor[] = []
const roots: Root[] = []

const SELF = '11111111-1111-4111-8111-111111111111'
const OTHER = '22222222-2222-4222-8222-222222222222'
const TRASHED = '33333333-3333-4333-8333-333333333333'
const HIDDEN = '44444444-4444-4444-8444-444444444444'
const ORIGIN = window.location.origin

function makeEditor(content?: JSONContent[], self = SELF): Editor {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const doc = new Y.Doc()
  const provider = new NoteProvider(self, doc, { socket: () => { throw new Error('offline in tests') } })
  const editor = new Editor({ element, extensions: editorExtensions({ doc, provider, me: presenceUser(1, 'person'), t, placeholder: 'Start writing', noteId: self }), editorProps })
  if (content) editor.commands.setContent({ type: 'doc', content })
  made.push(editor)
  return editor
}

const H = (text: string, level = 2): JSONContent => ({ type: 'heading', attrs: { level, collapsed: false }, content: text ? [{ type: 'text', text }] : [] })
const P = (...content: JSONContent[]): JSONContent => ({ type: 'paragraph', content })
const T = (text: string): JSONContent => ({ type: 'text', text })
const L = (text: string, href: string): JSONContent => ({ type: 'text', text, marks: [{ type: 'link', attrs: { href } }] })
const to = (note: string, anchor: string | null = null) => noteHref(ORIGIN, note, anchor)

function linkElement(editor: Editor, text: string): HTMLAnchorElement {
  const found = Array.from(editor.view.dom.querySelectorAll('a')).find((a) => a.textContent === text)
  if (!found) throw new Error(`no link ${text}`)
  return found
}

function titleOf(editor: Editor, text: string): string | null | undefined {
  const link = linkElement(editor, text)
  return (link.closest('[title]') ?? link.querySelector('[title]'))?.getAttribute('title')
}

function click(editor: Editor, text: string, init: MouseEventInit = {}, type = 'click'): void {
  linkElement(editor, text).dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, ...init }))
}

function caretAt(editor: Editor, pos: number): void {
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, pos)))
}

async function mount(node: React.ReactNode): Promise<HTMLElement> {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const root = createRoot(host)
  roots.push(root)
  await act(async () => root.render(node))
  return host
}

const NOTE = (id: string, title: string, folder_name: string | null = null) => ({ id, title, folder_id: null, folder_name: folder_name ?? '', folder_inbox: folder_name === null, updated_at: '2026-12-04T10:00:00Z' })

beforeAll(() => {
  // jsdom lays nothing out: the editor's late scroll after a focus asks for rectangles (as in tags.test.ts).
  const noRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList
  Range.prototype.getClientRects = noRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
  Element.prototype.getClientRects = noRects
})

beforeEach(async () => {
  await i18n.changeLanguage('de')
  for (const fn of [...Object.values(api), ...Object.values(tabs)]) fn.mockReset()
  api.targets.mockResolvedValue({ targets: {} })
  api.anchorsMoved.mockResolvedValue({ changed: 1 })
  resetTargets({
    [OTHER]: { state: 'ok', title: 'Einkaufsliste' },
    [TRASHED]: { state: 'trash', title: 'Alt' },
    [HIDDEN]: { state: 'hidden' },
  })
})

afterEach(async () => {
  vi.useRealTimers()
  for (const root of roots.splice(0)) await act(async () => root.unmount())
  while (made.length) made.pop()!.destroy()
  document.body.innerHTML = ''
})

describe('NOTES-33 Verweise auf Notizen', () => {
  it('NOTES-33 AC-4 AC-7 a link to a note has its symbol; one whose note is not there is dashed and says why, never the title', () => {
    const editor = makeEditor([P(L('Liste', to(OTHER)), T(' '), L('Alt', to(TRASHED)), T(' '), L('Fremd', to(HIDDEN)), T(' '), L('Web', 'https://example.org/'))])
    expect(editor.view.dom.querySelectorAll('.nn-notelink-icon')).toHaveLength(3)
    expect(titleOf(editor, 'Liste')).toBe('Strg + Klick: „Einkaufsliste“ öffnen')
    expect(titleOf(editor, 'Alt')).toBe('Diese Notiz liegt im Papierkorb')
    expect(titleOf(editor, 'Fremd')).toBe('Diese Notiz kannst du nicht sehen')
    expect(titleOf(editor, 'Web')).toBe('Strg + Klick: Link öffnen')
    expect(linkElement(editor, 'Liste').closest('.nn-jump-gone') ?? linkElement(editor, 'Liste').querySelector('.nn-jump-gone')).toBeNull()
    for (const text of ['Alt', 'Fremd']) expect(linkElement(editor, text).closest('.nn-jump-gone') ?? linkElement(editor, text).querySelector('.nn-jump-gone')).not.toBeNull()
    // A note shared meanwhile: the link is one again.
    act(() => resetTargets({ [HIDDEN]: { state: 'ok', title: 'Jetzt geteilt' } }))
    expect(titleOf(editor, 'Fremd')).toBe('Strg + Klick: „Jetzt geteilt“ öffnen')
  })

  it('NOTES-33 AC-7 an unknown target is asked of the server once, gone when it does not know it', async () => {
    const NEW = '55555555-5555-4555-8555-555555555555'
    api.targets.mockResolvedValue({ targets: { [NEW]: { state: 'gone' } } })
    const editor = makeEditor([P(L('Weg', to(NEW)), T(' '), L('Weg2', to(NEW)))])
    await act(async () => new Promise((resolve) => setTimeout(resolve, 60)))
    expect(api.targets).toHaveBeenCalledTimes(1)
    expect(api.targets.mock.calls[0][0]).toEqual([NEW])
    expect(titleOf(editor, 'Weg')).toBe('Diese Notiz gibt es nicht mehr')
  })

  it('NOTES-33 AC-3 writing: a plain click puts the caret, Ctrl opens in the tab with the way back, the middle button a new tab', () => {
    const editor = makeEditor([P(T('Siehe '), L('Liste', to(OTHER, 'obst')))])
    click(editor, 'Liste')
    expect(tabs.openPath).not.toHaveBeenCalled()
    click(editor, 'Liste', { ctrlKey: true })
    expect(tabs.openPath).toHaveBeenCalledWith(`/notes/${OTHER}`)
    const arrival = takeArrival(OTHER)
    expect(arrival?.anchor).toBe('obst')
    expect(arrival?.away).toEqual({ note: SELF, pos: expect.any(Number) })
    expect(arrival!.away!.pos).toBeGreaterThanOrEqual(6)
    expect(arrival!.away!.pos).toBeLessThanOrEqual(8)
    click(editor, 'Liste', { button: 1 }, 'auxclick')
    expect(tabs.openNoteInNewTab).toHaveBeenCalledWith(OTHER)
    expect(takeArrival(OTHER)).toEqual({ anchor: 'obst' })
  })

  it('NOTES-33 AC-3 reading: a plain click opens; AC-7 a target not there only says why', () => {
    const editor = makeEditor([P(L('Liste', to(OTHER)), T(' '), L('Alt', to(TRASHED)))])
    editor.setEditable(false)
    click(editor, 'Liste')
    expect(tabs.openPath).toHaveBeenCalledWith(`/notes/${OTHER}`)
    tabs.openPath.mockReset()
    click(editor, 'Alt')
    expect(tabs.openPath).not.toHaveBeenCalled()
    expect(jumpsKey.getState(editor.state)?.notice).toBe('trash')
  })

  it('NOTES-33 AC-3 arriving: the heading comes, "Zurück" leads to the note and place of the link', async () => {
    const editor = makeEditor([P(T('Anfang')), H('Obst'), P(T('Äpfel'))], OTHER)
    const { openNote } = await import('../notelinks/store')
    tabs.openPath.mockReset()
    openNote(OTHER, { anchor: 'obst', away: { note: SELF, pos: 7 } })
    arrive(editor, OTHER)
    expect(jumpsKey.getState(editor.state)?.flash).toBe('obst')
    expect(jumpsKey.getState(editor.state)?.back).toBeNull()
    expect(jumpsKey.getState(editor.state)?.away).toEqual({ note: SELF, pos: 7 })
    const host = await mount(<JumpBar editor={editor} />)
    expect(host.querySelector('[data-testid="jump-back"]')).not.toBeNull()
    tabs.openPath.mockReset()
    act(() => void jumpBack(editor.view))
    expect(tabs.openPath).toHaveBeenCalledWith(`/notes/${SELF}`)
    expect(takeArrival(SELF)).toEqual({ pos: 7 })
    expect(jumpsKey.getState(editor.state)?.away).toBeNull()
  })

  it('NOTES-33 AC-3 typing forgets the way back to the other note', async () => {
    const editor = makeEditor([P(T('Anfang'))], OTHER)
    const { openNote } = await import('../notelinks/store')
    openNote(OTHER, { away: { note: SELF, pos: 3 } })
    arrive(editor, OTHER)
    expect(jumpsKey.getState(editor.state)?.away).not.toBeNull()
    editor.view.dispatch(editor.state.tr.insertText('x', 2))
    expect(jumpsKey.getState(editor.state)?.away).toBeNull()
  })

  it('NOTES-33 EC-4 a link to the note itself jumps inside it, without a heading to the start', () => {
    const editor = makeEditor([P(L('oben', to(SELF)), T(' '), L('Teil', to(SELF, 'teil'))), P(T('x')), H('Teil')])
    expect(titleOf(editor, 'oben')).toBe('Strg + Klick: an den Anfang dieser Notiz')
    caretAt(editor, 10)
    click(editor, 'Teil', { ctrlKey: true })
    expect(tabs.openPath).not.toHaveBeenCalled()
    expect(jumpsKey.getState(editor.state)?.flash).toBe('teil')
    click(editor, 'oben', { ctrlKey: true })
    expect(editor.state.selection.from).toBe(1)
  })

  it('NOTES-33 AC-2 typing [[ lists notes; Enter links the chosen one with its title and takes the brackets away', async () => {
    api.find.mockResolvedValue({ notes: [NOTE(OTHER, 'Einkaufsliste'), NOTE(TRASHED, 'Einkauf alt', 'Archiv')] })
    const editor = makeEditor([P(T('Siehe '))])
    caretAt(editor, 6)
    editor.view.dispatch(editor.state.tr.insertText(' [[Eink', 6))
    await act(async () => new Promise((resolve) => setTimeout(resolve, 200)))
    expect(api.find).toHaveBeenLastCalledWith('Eink', 8)
    const options = document.querySelectorAll('[data-testid="note-suggestion"]')
    expect(Array.from(options, (option) => option.textContent)).toEqual(['EinkaufslisteEingang', 'Einkauf altArchiv'])
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }))
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }))
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(editor.state.doc.textContent).toBe('Siehe Einkaufsliste ')
    expect(noteLinksIn(editor.state.doc)).toEqual([expect.objectContaining({ note: OTHER, anchor: null, href: to(OTHER) })])
    expect(document.querySelector('[data-testid="note-suggestions"]')?.hasAttribute('hidden')).toBe(true)
  })

  it('NOTES-33 AC-2 [[Title# lists the headings of that note; Escape closes and leaves the text; code opens nothing', async () => {
    api.find.mockResolvedValue({ notes: [NOTE(OTHER, 'Plan')] })
    api.headings.mockResolvedValue({ headings: [{ level: 2, text: 'Ablauf', anchor: 'ablauf' }, { level: 3, text: 'Ende', anchor: 'ende' }] })
    const editor = makeEditor([P(T('x'))])
    editor.view.dispatch(editor.state.tr.insertText('[[Plan#Abl', 2))
    await act(async () => new Promise((resolve) => setTimeout(resolve, 200)))
    expect(api.headings).toHaveBeenCalledWith(OTHER)
    expect(Array.from(document.querySelectorAll('[data-testid="note-suggestion"]'), (option) => option.textContent)).toEqual(['AblaufPlan'])
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(editor.state.doc.textContent).toBe('xPlan › Ablauf ')
    expect(noteLinksIn(editor.state.doc)[0]).toEqual(expect.objectContaining({ note: OTHER, anchor: 'ablauf' }))
    // Escape
    editor.view.dispatch(editor.state.tr.insertText('[[Pl', editor.state.doc.content.size - 1))
    await act(async () => new Promise((resolve) => setTimeout(resolve, 200)))
    expect(document.querySelector('[data-testid="note-suggestions"]')?.hasAttribute('hidden')).toBe(false)
    editor.view.dom.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(document.querySelector('[data-testid="note-suggestions"]')?.hasAttribute('hidden')).toBe(true)
    expect(editor.state.doc.textContent).toContain('[[Pl')
    // Code
    const code = makeEditor([{ type: 'codeBlock', content: [T('a')] }])
    code.view.dispatch(code.state.tr.insertText('[[Pl', 2))
    expect(noteLinksKey.getState(code.state)?.typing).toBeNull()
  })

  it('NOTES-33 AC-6 a renamed heading is told to the server once the typing rests, chained renames as one', async () => {
    vi.useFakeTimers()
    const editor = makeEditor([P(T('a')), H('Obst'), P(T('b'))])
    const end = 3 + 'Obst'.length + 1
    editor.view.dispatch(editor.state.tr.insertText('e', end))
    editor.view.dispatch(editor.state.tr.insertText('n', end + 1))
    expect(api.anchorsMoved).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(900)
    expect(api.anchorsMoved).toHaveBeenCalledTimes(1)
    expect(api.anchorsMoved).toHaveBeenCalledWith(SELF, [{ from: 'obst', to: 'obsten', old_text: 'Obst', new_text: 'Obsten' }])
    expect(noteLinksKey.getState(editor.state)?.moves).toEqual([])
  })

  it('NOTES-33 AC-6 renames join, and one back where it began is none', () => {
    expect(joinMoves([{ from: 'a', to: 'b', old_text: 'A', new_text: 'B' }], [{ from: 'b', to: 'c', old_text: 'B', new_text: 'C' }])).toEqual([{ from: 'a', to: 'c', old_text: 'A', new_text: 'C' }])
    expect(joinMoves([{ from: 'a', to: 'b', old_text: 'A', new_text: 'B' }], [{ from: 'b', to: 'a', old_text: 'B', new_text: 'A' }])).toEqual([])
  })

  it('NOTES-33 EC-2 a note made in the iPhone app (22 characters of base64url as its id) is linked like any other', () => {
    const APP = 'Qm9Wb21pUGhvbmVfMDAwMD'
    expect(noteLink(`https://x.example/notes/${APP}#nexnotes-note=plan`)).toEqual({ note: APP, anchor: 'plan' })
    expect(noteLink(`https://x.example/notes/${'a'.repeat(33)}#nexnotes-note`)).toBeNull()
    expect(noteLink(`https://x.example/notes/abc.defghijklmnopq#nexnotes-note`)).toBeNull()
    expect(ownNoteAddress(`${ORIGIN}/notes/${APP}`)).toBe(`${ORIGIN}/notes/${APP}#nexnotes-note`)
  })

  it('NOTES-33 EC-7 the address of a note of this server becomes a link to it, others stay', () => {
    expect(ownNoteAddress(`${ORIGIN}/notes/${OTHER}`)).toBe(to(OTHER))
    expect(ownNoteAddress(`${ORIGIN}/folder/abc?note=${OTHER}`)).toBe(to(OTHER))
    expect(ownNoteAddress(`https://elsewhere.example/notes/${OTHER}`)).toBeNull()
    expect(ownNoteAddress(`${ORIGIN}/notes/not-an-id`)).toBeNull()
    const html = keepOwnNoteAddresses(`<a href="${ORIGIN}/notes/${OTHER}">Liste</a> <a href="https://example.org/">x</a>`)
    expect(html).toContain(`href="${to(OTHER)}"`)
    expect(html).toContain('href="https://example.org/"')
  })

  it('NOTES-33 AC-1 the link dialog finds other notes; a note links whole or at a heading, with the title as text', async () => {
    api.find.mockResolvedValue({ notes: [NOTE(OTHER, 'Plan', 'Arbeit')] })
    api.headings.mockResolvedValue({ headings: [{ level: 2, text: 'Ablauf', anchor: 'ablauf' }] })
    const editor = makeEditor([P(T('x'))])
    caretAt(editor, 2)
    const onClose = vi.fn()
    const host = await mount(<LinkDialog editor={editor} onClose={onClose} />)
    await act(async () => (host.ownerDocument.querySelector('[data-testid="link-kind-note"]') as HTMLButtonElement).click())
    await act(async () => new Promise((resolve) => setTimeout(resolve, 200)))
    expect(api.find).toHaveBeenCalledWith('', 8)
    const note = host.ownerDocument.querySelector('[data-testid="link-note"]') as HTMLButtonElement
    expect(note.textContent).toBe('PlanArbeit')
    await act(async () => note.click())
    const headings = Array.from(host.ownerDocument.querySelectorAll('[data-testid="link-note-heading"]'))
    expect(headings.map((item) => item.textContent)).toEqual(['Ablauf'])
    expect(host.ownerDocument.querySelector('[data-testid="link-note-whole"]')?.textContent).toBe('Ganze Notiz „Plan“')
    await act(async () => (headings[0] as HTMLButtonElement).click())
    expect(onClose).toHaveBeenCalled()
    expect(editor.state.doc.textContent).toBe('xPlan › Ablauf')
    expect(noteLinksIn(editor.state.doc)[0]).toEqual(expect.objectContaining({ note: OTHER, anchor: 'ablauf' }))
  })

  it('NOTES-33 AC-1 the link dialog shows one kind at a time: a new link the address, an existing one its own kind; Enter takes the first note', async () => {
    api.find.mockResolvedValue({ notes: [NOTE(OTHER, 'Plan', 'Arbeit')] })
    api.headings.mockResolvedValue({ headings: [] })
    const shown = (doc: Document) => ({
      kind: doc.querySelector('[data-testid="link-kind"] [aria-checked="true"]')?.getAttribute('data-value'),
      address: Boolean(doc.querySelector('[data-testid="link-input"]')),
      places: Boolean(doc.querySelector('[data-testid="link-places"]')),
      notes: Boolean(doc.querySelector('[data-testid="link-notes"]')),
      save: Boolean(doc.querySelector('button[type="submit"]')),
    })
    const fresh = makeEditor([P(T('x'))])
    caretAt(fresh, 2)
    let host = await mount(<LinkDialog editor={fresh} onClose={() => {}} />)
    expect(shown(host.ownerDocument)).toEqual({ kind: 'address', address: true, places: false, notes: false, save: true })

    await act(async () => roots.splice(0).forEach((root) => root.unmount()))
    const jump = makeEditor([P(L('oben', '#ziel')), H('Ziel')])
    caretAt(jump, 2)
    host = await mount(<LinkDialog editor={jump} onClose={() => {}} />)
    expect(shown(host.ownerDocument)).toEqual({ kind: 'place', address: false, places: true, notes: false, save: false })

    await act(async () => roots.splice(0).forEach((root) => root.unmount()))
    const linked = makeEditor([P(L('Plan', to(OTHER)))])
    caretAt(linked, 2)
    const onClose = vi.fn()
    host = await mount(<LinkDialog editor={linked} onClose={onClose} />)
    expect(shown(host.ownerDocument)).toEqual({ kind: 'note', address: false, places: false, notes: true, save: false })
    await act(async () => new Promise((resolve) => setTimeout(resolve, 200)))
    // Enter in the search: the first note found, then the whole of it.
    const search = host.ownerDocument.querySelector('[data-testid="link-note-search"]') as HTMLInputElement
    await act(async () => (search.form as HTMLFormElement).requestSubmit())
    expect(host.ownerDocument.querySelector('[data-testid="link-note-whole"]')).not.toBeNull()
    await act(async () => (search.form as HTMLFormElement).requestSubmit())
    expect(onClose).toHaveBeenCalled()
    expect(noteLinksIn(linked.state.doc)).toEqual([expect.objectContaining({ note: OTHER, anchor: null })])
  })

  it('NOTES-33 AC-1 EC-7 a typed address of a note of this server becomes a link to it', async () => {
    const editor = makeEditor([P(T('x'))])
    api.find.mockResolvedValue({ notes: [] })
    const host = await mount(<LinkDialog editor={editor} onClose={() => {}} />)
    const input = host.ownerDocument.querySelector('[data-testid="link-input"]') as HTMLInputElement
    await act(async () => {
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
      setter.call(input, `${ORIGIN}/notes/${OTHER}`)
      input.dispatchEvent(new Event('input', { bubbles: true }))
    })
    await act(async () => (input.form as HTMLFormElement).requestSubmit())
    expect(noteLinksIn(editor.state.doc)[0]?.note).toBe(OTHER)
  })

  it('NOTES-33 AC-5 "Verweise hierher" lists the notes that link here; a click opens one at its link; none: nothing', async () => {
    api.backlinks.mockResolvedValue({ notes: [NOTE(OTHER, 'Wochenplan')], more: 3 })
    const host = await mount(<Backlinks note={SELF} />)
    await act(async () => new Promise((resolve) => setTimeout(resolve, 0)))
    expect(host.querySelector('[data-testid="backlinks"] h2')?.textContent).toBe('Verweise hierher')
    expect(host.querySelector('[data-testid="backlink"]')?.textContent).toBe('Wochenplan')
    expect(host.querySelector('[data-testid="backlinks-more"]')?.textContent).toBe('und 3 weitere')
    await act(async () => (host.querySelector('[data-testid="backlink"]') as HTMLButtonElement).click())
    expect(tabs.openPath).toHaveBeenCalledWith(`/notes/${OTHER}`)
    expect(takeArrival(OTHER)).toEqual({ linkTo: SELF })
    api.backlinks.mockResolvedValue({ notes: [], more: 0 })
    const none = await mount(<Backlinks note={OTHER} />)
    await act(async () => new Promise((resolve) => setTimeout(resolve, 0)))
    expect(none.querySelector('[data-testid="backlinks"]')).toBeNull()
  })

  it('NOTES-33 AC-5 arriving from "Verweise hierher": the caret stands at the link to the note one came from', async () => {
    const editor = makeEditor([P(T('a')), P(T('b')), P(T('Siehe '), L('Ziel', to(SELF)))], OTHER)
    const { openNote } = await import('../notelinks/store')
    openNote(OTHER, { linkTo: SELF })
    arrive(editor, OTHER)
    const link = noteLinksIn(editor.state.doc)[0]
    expect(editor.state.selection.from).toBeGreaterThanOrEqual(link.from - 1)
    expect(editor.state.selection.from).toBeLessThanOrEqual(link.to)
  })
})
