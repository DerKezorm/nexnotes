/**
 * NOTES-30 Kontakte aus nexfolk on the page: the tool "Kontakt" beside "Link" only where one writes (Ctrl/⌘+Alt+P), the dialog (search, without
 * nexfolk the way to Connections, nexfolk away), a contact as a name and as a card at the caret (a link and a link
 * card the format knew before), the card and the tooltip with picture, name, company, numbers and mail addresses
 * current from the server, the fallback, and where a click leads. The server's side is in
 * `backend/tests/test_notes30.py`.
 */
import { Editor } from '@tiptap/core'
import { Fragment, Node, Slice } from '@tiptap/pm/model'
import { EditorContent, useEditor } from '@tiptap/react'
import { act, useEffect, useMemo, type ReactNode } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import * as Y from 'yjs'

import { editorExtensions, editorProps } from '../editor/extensions'
import { useInsertTools } from '../editor/InsertTools'
import { presenceUser } from '../editor/presence'
import { Toolbar } from '../editor/Toolbar'
import { NoteProvider } from '../editor/provider'
import { noteSchema } from '../editor/schema.mjs'
import i18n from '../i18n'
import type { NoteHead } from '../notes/api'
import { contactRef, type NoteContact } from './api'
import { ContactCardBlock } from './ContactCard'
import { ContactsInNote } from './ContactHover'
import { contactTarget, insertCard, insertName, refsOf, telHref } from './editing'
import { forgetContacts } from './store'
import './register'

const REF = 'C0nt4ctR3f3r3nc3_00001'
const HREF = `https://folk.example.com/?k=c1#nexnotes-contact=${REF}`
const CLEO = { id: 'c1', name: 'Cleo Example', company: 'Example Ltd', phones: [{ kind: 'mobile', value: '+49 30 1234567' }], emails: [{ kind: 'work', value: 'cleo@example.com' }], photo: true }

type Call = { method: string; path: string; query: URLSearchParams; body: Record<string, unknown> | undefined }
let calls: Call[] = []
let connected = true
let resolved: NoteContact[] = []
let root: Root
let box: HTMLDivElement
const editors: Editor[] = []
const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)

function reply(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function answer(call: Call): Response {
  if (call.path === '/api/contacts/status') return reply(200, { connected })
  if (call.path === '/api/contacts/search') {
    if (!connected) return reply(409, { detail: { code: 'nexfolk_not_connected', message: 'x' } })
    const words = (call.query.get('q') ?? '').toLowerCase()
    if (words === 'away') return reply(502, { detail: { code: 'nexfolk_unreachable', message: 'x' } })
    return reply(200, { cards: words && 'cleo example ltd'.includes(words) ? [CLEO] : [], more: false })
  }
  if (call.method === 'POST' && call.path === '/api/notes/n1/contacts')
    return reply(201, { ref: REF, href: HREF, name: 'Cleo Example', image: call.body!.card ? 'Ph0t0Attachment_000001' : null })
  if (call.method === 'POST' && call.path === '/api/notes/n1/contacts/bind') return reply(200, { bound: (call.body!.refs as string[]).filter((ref) => ref === REF) })
  if (call.method === 'GET' && call.path === '/api/notes/n1/contacts') return reply(200, { contacts: resolved.filter((one) => call.query.getAll('ref').includes(one.ref)) })
  return reply(404, { detail: { code: 'not_found', message: 'x' } })
}

const live = (extra: Partial<NoteContact> = {}): NoteContact => ({
  ref: REF, state: 'live', reason: null, name: 'Cleo Example', company: 'Example Ltd', phones: CLEO.phones, emails: CLEO.emails, photo: true,
  open: 'https://folk.example.com/?k=c1', ...extra,
})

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

function makeEditor(html = '<p>Ruf an.</p>'): Editor {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const doc = new Y.Doc()
  const provider = new NoteProvider('n1', doc, { socket: () => { throw new Error('offline in tests') } })
  const hooks = { onInsert: (key: string) => openInsert(key) }
  const editor = new Editor({ element, extensions: editorExtensions({ doc, provider, me: presenceUser(1, 'Robin'), t, placeholder: '', noteId: 'n1', hooks }), editorProps })
  editor.commands.setContent(html)
  editors.push(editor)
  return editor
}

function LiveNote({ content, onEditor }: { content: Record<string, unknown>; onEditor: (editor: Editor) => void }) {
  const doc = useMemo(() => new Y.Doc(), [])
  const provider = useMemo(() => new NoteProvider('n1', doc, { socket: () => { throw new Error('offline in tests') } }), [doc])
  const extensions = useMemo(() => editorExtensions({ doc, provider, me: presenceUser(1, 'Robin'), t, placeholder: '', noteId: 'n1' }), [doc, provider])
  const editor = useEditor({ extensions, editorProps })
  useEffect(() => {
    if (!editor) return
    editor.commands.setContent(content)
    onEditor(editor)
  }, [editor, content, onEditor])
  return <EditorContent editor={editor} />
}

/** What the note does with its tools beside "Link": the toolbar (or the phone's bar) with them, and the dialog. */
let openInsert: (key: string) => boolean = () => false
function Tools({ editor, head, sealed, compact = false }: { editor: Editor; head: NoteHead | null; sealed: boolean; compact?: boolean }) {
  const inserts = useInsertTools({ noteId: 'n1', editor, head, sealed })
  useEffect(() => {
    openInsert = inserts.open
  }, [inserts.open])
  return (
    <>
      <Toolbar editor={editor} onLink={() => {}} inserts={inserts.buttons} compact={compact} />
      {inserts.dialog}
    </>
  )
}

const head = (extra: Partial<NoteHead> = {}) => ({ id: 'n1', title: 'Anrufe', can_write: true, deleted_at: null, ...extra }) as unknown as NoteHead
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
  const field = document.body.querySelector<HTMLInputElement>('[data-testid="contact-search"] input, input[data-testid="contact-search"]')!
  await act(async () => type(field, words))
  await wait(300)
}

beforeAll(async () => {
  await i18n.changeLanguage('de')
  // jsdom knows no layout; putting something at the caret scrolls it into view.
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
  resolved = [live()]
  forgetContacts()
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
  for (const leftover of document.querySelectorAll('[role="dialog"], [role="tooltip"]')) (leftover.closest('.fixed') ?? leftover).remove()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('NOTES-30 Kontakte aus nexfolk', () => {
  it('NOTES-30 AC-1 the tool "Kontakt" beside "Link" searches the own nexfolk and lists name, company and an address', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    const tools = Array.from(document.querySelectorAll('[data-testid^="tool-"]')).map((tool) => tool.getAttribute('data-testid'))
    expect(tools.slice(tools.indexOf('tool-table'), tools.indexOf('tool-table') + 3)).toEqual(['tool-table', 'tool-link', 'tool-contact'])
    expect($('tool-contact')?.getAttribute('aria-label')).toBe('Kontakt')
    expect($('tool-contact')?.getAttribute('title')).toBe('Kontakt (Ctrl+Alt+P)')
    // No "Einfügen" in the head any more.
    expect($('note-insert')).toBeNull()
    await click($('tool-contact'))
    expect($('contact-dialog')).not.toBeNull()
    await search('cleo')
    const rows = document.querySelectorAll('[data-testid="contact-result"]')
    expect(rows).toHaveLength(1)
    expect(rows[0].textContent).toContain('Cleo Example')
    expect(rows[0].textContent).toContain('Example Ltd · cleo@example.com')
    expect(calls.filter((call) => call.path === '/api/contacts/search').map((call) => call.query.get('q'))).toEqual(['cleo'])
  })

  it('NOTES-30 EC-7 nothing found and nexfolk away are said, nothing is put in', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-contact'))
    await search('niemand')
    expect($('contact-none')?.textContent).toBe('Kein Kontakt passt dazu.')
    await search('away')
    expect($('contact-problem')?.textContent).toContain('nexfolk ist gerade nicht erreichbar')
    expect(editor.getHTML()).toBe('<p>Ruf an.</p>')
  })

  it('NOTES-30 AC-9 without nexfolk the dialog says so and leads to the card under Connections', async () => {
    connected = false
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-contact'))
    expect($('contact-not-connected')?.textContent).toContain('Mein Konto › Verbindungen')
    expect($('contact-search')).toBeNull()
    await click($('contact-to-connections'))
    expect($('connections-page')).not.toBeNull()
  })

  it('NOTES-30 EC-1 no "Kontakt" in a note one only reads, one open locked or one in the trash; its key does nothing there', async () => {
    const editor = makeEditor()
    for (const [given, sealed] of [[head({ can_write: false }), false], [head(), true], [head({ locked: true }), false], [head({ deleted_at: '2026-12-01' }), false]] as const) {
      await render(<Tools editor={editor} head={given} sealed={sealed} />)
      expect($('tool-contact')).toBeNull()
      expect($('tool-link')).not.toBeNull()
      expect(openInsert('contact')).toBe(false)
    }
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    expect($('tool-contact')).not.toBeNull()
  })

  it('NOTES-30 AC-1 the phone\'s bar has "Kontakt" beside "Link" too, and Ctrl/⌘+Alt+P in the text opens the dialog', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} compact />)
    const tools = Array.from(document.querySelectorAll('[data-testid^="tool-"]')).map((tool) => tool.getAttribute('data-testid'))
    expect(tools[tools.indexOf('tool-link') + 1]).toBe('tool-contact')
    expect($('contact-dialog')).toBeNull()
    const event = new KeyboardEvent('keydown', { key: 'p', code: 'KeyP', ctrlKey: true, altKey: true, bubbles: true, cancelable: true })
    await act(async () => {
      editor.view.someProp('handleKeyDown', (handler) => handler(editor.view, event))
    })
    await settle()
    expect($('contact-dialog')).not.toBeNull()
  })

  it('NOTES-30 AC-2 "Als Name" puts the name at the caret as a link to its contact address', async () => {
    const editor = makeEditor()
    editor.commands.setTextSelection(5)
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-contact'))
    await search('cleo')
    await click($('contact-as-name'))
    expect(calls.find((call) => call.method === 'POST')!.body).toEqual({ contact: 'c1', card: false })
    expect($('contact-dialog')).toBeNull()
    const link = editor.view.dom.querySelector('a')!
    expect(link.getAttribute('href')).toBe(HREF)
    expect(link.textContent).toBe('Cleo Example')
    expect(editor.getText()).toBe('Ruf Cleo Example an.')
    expect(refsOf(editor.state.doc)).toEqual([REF])
  })

  it('NOTES-30 AC-3 "Als Karte" puts a card with the picture the note keeps', async () => {
    const editor = makeEditor()
    await render(<Tools editor={editor} head={head()} sealed={false} />)
    await click($('tool-contact'))
    await search('cleo')
    await click($('contact-as-card'))
    const cards: Record<string, unknown>[] = []
    editor.state.doc.descendants((node) => {
      if (node.type.name === 'linkPreview') cards.push(node.attrs)
    })
    expect(cards).toEqual([{ href: HREF, title: 'Cleo Example', description: null, site: 'nexfolk', image: 'Ph0t0Attachment_000001' }])
    expect(refsOf(editor.state.doc)).toEqual([REF])
  })

  it('NOTES-30 AC-3 in the editor a link card to a contact address is drawn as the contact, any other as a link card', async () => {
    const content = { type: 'doc', content: [
      { type: 'linkPreview', attrs: { href: HREF, title: 'Cleo', site: 'nexfolk', image: null } },
      { type: 'linkPreview', attrs: { href: 'https://example.com/a', title: 'Ein Link', site: 'example.com', image: null } },
    ] }
    let made: Editor | null = null
    await render(<LiveNote content={content} onEditor={(editor) => (made = editor)} />)
    await wait(60)
    expect(made).not.toBeNull()
    expect(document.querySelectorAll('[data-testid="contact-card"]')).toHaveLength(1)
    expect($('contact-card')?.textContent).toContain('Example Ltd')
    expect(document.querySelectorAll('[data-testid="attachment-link"]')).toHaveLength(1)
  })

  it('NOTES-30 AC-10 a contact is a link and a link card of format "nexnotes-doc 1", nothing of its own', () => {
    const editor = makeEditor()
    insertName(editor, { ref: REF, href: HREF, name: 'Cleo Example', image: null })
    insertCard(editor, { ref: REF, href: HREF, name: 'Cleo Example', image: null })
    const json = editor.getJSON()
    // The schema every reader shares (the iPhone app bundles the same file) reads it as it is.
    const node = Node.fromJSON(noteSchema(), json)
    node.check()
    const types = new Set<string>()
    node.descendants((child) => {
      types.add(child.type.name)
      for (const mark of child.marks) types.add('mark:' + mark.type.name)
    })
    expect([...types].sort()).toEqual(['linkPreview', 'mark:link', 'paragraph', 'text'])
    expect(contactRef(HREF)).toBe(REF)
    expect(contactRef('https://example.com/#nexnotes-contact=short')).toBeNull()
    expect(contactRef(`javascript:x#nexnotes-contact=${REF}`)).toBeNull()
  })

  it('NOTES-30 AC-3 AC-4 the card shows picture, name, company, numbers and addresses current from the server', async () => {
    resolved = [live({ phones: [{ kind: 'work', value: '+49 89 7654321' }] })]
    await render(<ContactCardBlock noteId="n1" attrs={{ href: HREF, title: 'Cleo', image: 'Ph0t0Attachment_000001' }} editable={false} onRemove={() => undefined} />)
    await wait(60)
    expect($('contact-name')?.textContent).toBe('Cleo Example')
    expect($('contact-phone')?.getAttribute('href')).toBe('tel:+49897654321')
    expect($('contact-mail')?.getAttribute('href')).toBe('mailto:cleo@example.com')
    expect($('contact-picture')?.getAttribute('src')).toBe(`/api/notes/n1/contacts/${REF}/photo`)
    expect($('contact-open')).not.toBeNull()
    expect($('contact-card-remove')).toBeNull()
    expect(calls.filter((call) => call.path === '/api/notes/n1/contacts').map((call) => call.query.getAll('ref'))).toEqual([[REF]])
  })

  it('NOTES-30 AC-5 while nexfolk cannot be asked the card holds name and picture and says why', async () => {
    resolved = [live({ state: 'fallback', reason: 'unreachable', company: '', phones: [], emails: [], photo: false, open: null })]
    await render(<ContactCardBlock noteId="n1" attrs={{ href: HREF, title: 'Cleo', image: 'Ph0t0Attachment_000001' }} editable onRemove={() => undefined} />)
    await wait(60)
    expect($('contact-name')?.textContent).toBe('Cleo Example')
    expect($('contact-fallback')?.textContent).toContain('nicht erreichbar')
    expect($('contact-picture')?.getAttribute('src')).toContain('Ph0t0Attachment_000001')
    expect($('contact-phone')).toBeNull()
    expect($('contact-open')).toBeNull()
    expect($('contact-card-remove')).not.toBeNull()
  })

  it('NOTES-30 EC-5 a reference the server knows nothing of keeps the name the note holds', async () => {
    resolved = []
    await render(<ContactCardBlock noteId="n1" attrs={{ href: HREF, title: 'Mama', image: null }} editable={false} onRemove={() => undefined} />)
    await wait(60)
    expect($('contact-name')?.textContent).toBe('Mama')
    expect($('contact-initial')?.textContent).toBe('M')
    expect($('contact-phone')).toBeNull()
  })

  it('NOTES-30 AC-2 the tooltip of a name shows the details; a click opens the contact in nexfolk where links open', async () => {
    const editor = makeEditor(`<p>Ruf <a href="${HREF}">Cleo Example</a> an.</p>`)
    await render(<ContactsInNote noteId="n1" editor={editor} head={head()} sealed={false} />)
    await wait(60)
    // One question for every contact the note names.
    expect(calls.filter((call) => call.path === '/api/notes/n1/contacts')).toHaveLength(1)
    const link = editor.view.dom.querySelector('a')!
    await act(async () => link.dispatchEvent(new MouseEvent('mouseover', { bubbles: true })))
    await wait(300)
    const pop = $('contact-pop')!
    expect(pop.textContent).toContain('Example Ltd')
    expect(pop.querySelector('[data-testid="contact-phone"]')?.getAttribute('href')).toBe('tel:+49301234567')
    expect(contactTarget('n1', HREF)).toBe('https://folk.example.com/?k=c1')
    const opened = vi.spyOn(window, 'open').mockImplementation(() => null)
    // Writing, a plain click puts the caret in (as every link); with Ctrl it opens nexfolk.
    await act(async () => link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })))
    expect(opened).not.toHaveBeenCalled()
    await act(async () => link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true })))
    expect(opened).toHaveBeenLastCalledWith('https://folk.example.com/?k=c1', '_blank', 'noopener,noreferrer')
    // Reading only, a plain click opens it.
    editor.setEditable(false)
    opened.mockClear()
    await act(async () => link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })))
    expect(opened).toHaveBeenCalledTimes(1)
  })

  it('NOTES-30 EC-2 a contact pasted into the note is offered to the server to bind, then asked for anew', async () => {
    const editor = makeEditor('<p>Ruf an.</p>')
    await render(<ContactsInNote noteId="n1" editor={editor} head={head()} sealed={false} />)
    await wait(60)
    // A paste without a contact asks nothing.
    const plain = editor.schema.text('Hallo')
    await act(async () => void editor.emit('paste', { editor, event: new Event('paste') as ClipboardEvent, slice: new Slice(Fragment.from(plain), 0, 0) }))
    await wait(60)
    expect(calls.filter((call) => call.path === '/api/notes/n1/contacts/bind')).toHaveLength(0)
    // A name and a card from another note.
    const name = editor.schema.text('Cleo Example', [editor.schema.marks.link.create({ href: HREF })])
    const card = editor.schema.nodes.linkPreview.create({ href: `https://folk.example.com/?k=c2#nexnotes-contact=${'D'.repeat(22)}`, title: 'Dora' })
    const pasted = new Slice(Fragment.from([editor.schema.nodes.paragraph.create(null, name), card]), 0, 0)
    editor.commands.insertContent(pasted.content.toJSON())
    // The text named them: asked for (and not known to the server yet).
    await wait(60)
    const asked = calls.length
    await act(async () => void editor.emit('paste', { editor, event: new Event('paste') as ClipboardEvent, slice: pasted }))
    await wait(60)
    const bound = calls.filter((call) => call.path === '/api/notes/n1/contacts/bind')
    expect(bound).toHaveLength(1)
    expect(bound[0].body).toEqual({ refs: [REF, 'D'.repeat(22)] })
    // What was bound is asked for again at once, though it was asked for a moment ago.
    expect(calls.slice(asked).filter((call) => call.method === 'GET' && call.path === '/api/notes/n1/contacts').some((call) => call.query.getAll('ref').includes(REF))).toBe(true)
  })

  it('NOTES-30 EC-1 a note open locked asks nothing about its contacts', async () => {
    const editor = makeEditor(`<p><a href="${HREF}">Cleo Example</a></p>`)
    await render(<ContactsInNote noteId="n1" editor={editor} head={head()} sealed />)
    await wait(60)
    expect(calls.filter((call) => call.path === '/api/notes/n1/contacts')).toHaveLength(0)
  })

  it('NOTES-30 AC-2 a number keeps only what a telephone dials', () => {
    expect(telHref('+49 (30) 123-4567')).toBe('tel:+49301234567')
    expect(telHref('javascript:alert(1)')).toBe('tel:1')
  })
})
