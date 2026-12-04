/**
 * NOTES-32 Sprungmarken in the page: the link dialog's list of the note's headings (AC-1), the anchors (AC-2, the
 * cases shared with server and iPhone app), jumping with a click (AC-3), opening folded sections (AC-4), "Zurück"
 * (AC-5), links following a renamed heading (AC-6), links whose heading is gone (AC-7, EC-5), pasting (EC-2), headings
 * without an anchor (EC-3), two windows (EC-4) and the version view. The editor runs as in the app, on a Yjs document.
 */
import { Editor, type JSONContent } from '@tiptap/core'
import { TextSelection } from '@tiptap/pm/state'
import { ySyncPluginKey } from '@tiptap/y-tiptap'
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import * as Y from 'yjs'

import i18n from '../i18n'
import { VersionView } from '../history/VersionView'
import { editorExtensions, editorProps } from './extensions'
import { FLASH_MS, jumpsKey, jumpLinks, NOTICE_MS } from './jumps'
import { JumpBar } from './JumpBar'
import { LinkDialog } from './NoteEditor'
import { presenceUser } from './presence'
import { NoteProvider } from './provider'
import { countAnchors } from './schema.mjs'

type Files = { readFileSync: (file: string, encoding: string) => string }
const fsName = 'node:fs'
const files = (await import(/* @vite-ignore */ fsName)) as Files

const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)
const made: Editor[] = []
const roots: Root[] = []

function makeEditor(content?: JSONContent[], doc: Y.Doc = new Y.Doc()): Editor {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const provider = new NoteProvider('note', doc, { socket: () => { throw new Error('offline in tests') } })
  const editor = new Editor({ element, extensions: editorExtensions({ doc, provider, me: presenceUser(1, 'person'), t, placeholder: 'Start writing', noteId: 'note' }), editorProps })
  if (content) editor.commands.setContent({ type: 'doc', content })
  made.push(editor)
  return editor
}

const H = (text: string, level = 2, collapsed = false): JSONContent => ({ type: 'heading', attrs: { level, collapsed }, content: text ? [{ type: 'text', text }] : [] })
const P = (...content: JSONContent[]): JSONContent => ({ type: 'paragraph', content })
const T = (text: string): JSONContent => ({ type: 'text', text })
const L = (text: string, href: string): JSONContent => ({ type: 'text', text, marks: [{ type: 'link', attrs: { href } }] })

function hrefs(editor: Editor): string[] {
  return jumpLinks(editor.state.doc).map((link) => `#${link.anchor}`)
}

function linkElement(editor: Editor, text: string): HTMLAnchorElement {
  const found = Array.from(editor.view.dom.querySelectorAll('a')).find((a) => a.textContent === text)
  if (!found) throw new Error(`no link ${text}`)
  return found
}

function click(editor: Editor, text: string, init: MouseEventInit = {}, type = 'click'): void {
  linkElement(editor, text).dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, ...init }))
}

/** The position just inside the end of the top-level block number `index`. */
function endOf(editor: Editor, index: number): number {
  let at = -1
  editor.state.doc.forEach((node, pos, i) => {
    if (i === index) at = pos + node.nodeSize - 1
  })
  return at
}

function caretAt(editor: Editor, pos: number): void {
  editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, pos)))
}

function typeAt(editor: Editor, pos: number, text: string): void {
  editor.view.dispatch(editor.state.tr.insertText(text, pos))
}

async function mount(node: React.ReactNode): Promise<HTMLElement> {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const root = createRoot(host)
  roots.push(root)
  await act(async () => root.render(node))
  return host
}

beforeAll(() => {
  // jsdom lays nothing out: the editor's late scroll after a focus asks for rectangles (as in tags.test.ts).
  const noRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList
  Range.prototype.getClientRects = noRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
  Element.prototype.getClientRects = noRects
})

beforeEach(async () => {
  await i18n.changeLanguage('de')
})

afterEach(async () => {
  vi.useRealTimers()
  for (const root of roots.splice(0)) await act(async () => root.unmount())
  while (made.length) made.pop()!.destroy()
  document.body.innerHTML = ''
})

const LONG = [P(L('Zum Ziel', '#ziel'), T(' und '), L('ins Leere', '#nirgends')), H('Einleitung'), P(T('a')), H('Ziel', 3), P(T('b'))]

describe('NOTES-32 Sprungmarken', () => {
  it('NOTES-32 AC-2 anchors are made like GitHub and counted in text order, as on the server and the iPhone', () => {
    const cases = JSON.parse(files.readFileSync('../interop/anchor-cases.json', 'utf-8')).cases as Array<{ headings: string[]; anchors: Array<string | null> }>
    expect(cases.length).toBeGreaterThan(10)
    for (const one of cases) expect(countAnchors(one.headings)).toEqual(one.anchors)
  })

  it('NOTES-32 AC-1 the link dialog lists the headings by level and a click links the caret to one', async () => {
    const editor = makeEditor([P(T('Text')), H('Einleitung', 1), H('Ziel', 3), H('🎉')])
    caretAt(editor, endOf(editor, 0))
    const closed = vi.fn()
    const host = await mount(<LinkDialog editor={editor} onClose={closed} />)
    expect(host.ownerDocument.body.textContent).toContain('Stelle in dieser Notiz')
    await act(async () => document.querySelector<HTMLButtonElement>('[data-testid="link-kind-place"]')!.click())
    const places = Array.from(document.querySelectorAll<HTMLButtonElement>('[data-testid="link-place"]'))
    // EC-3: a heading without letters or digits has no anchor and is not offered.
    expect(places.map((place) => place.textContent)).toEqual(['Einleitung', 'Ziel'])
    expect(places[0].style.paddingLeft).toBe('8px')
    expect(places[1].style.paddingLeft).toBe('36px')
    await act(async () => places[1].click())
    expect(closed).toHaveBeenCalled()
    expect(editor.state.doc.firstChild?.textContent).toBe('TextZiel')
    expect(hrefs(editor)).toEqual(['#ziel'])
  })

  it('NOTES-32 AC-1 a typed #anchor links the selection; a broken one is refused; without headings the dialog says so', async () => {
    const editor = makeEditor([P(T('siehe unten')), H('Ziel')])
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 1, 6)))
    await mount(<LinkDialog editor={editor} onClose={() => undefined} />)
    const input = document.querySelector<HTMLInputElement>('[data-testid="link-input"]')!
    const form = input.closest('form')!
    const typeInto = async (value: string) => {
      await act(async () => {
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!
        setter.call(input, value)
        input.dispatchEvent(new Event('input', { bubbles: true }))
      })
    }
    await typeInto('#zi el')
    await act(async () => form.requestSubmit())
    expect(input.getAttribute('aria-invalid')).toBe('true')
    expect(hrefs(editor)).toEqual([])
    await typeInto('#ziel')
    await act(async () => form.requestSubmit())
    expect(hrefs(editor)).toEqual(['#ziel'])
    expect(jumpLinks(editor.state.doc)[0]).toMatchObject({ from: 1, to: 6 })

    await act(async () => roots.splice(0).forEach((root) => root.unmount()))
    const bare = makeEditor([P(T('nur Text'))])
    await mount(<LinkDialog editor={bare} onClose={() => undefined} />)
    await act(async () => document.querySelector<HTMLButtonElement>('[data-testid="link-kind-place"]')!.click())
    expect(document.querySelector('[data-testid="link-no-places"]')?.textContent).toBe('Diese Notiz hat noch keine Überschriften.')
  })

  it('NOTES-32 AC-3 writing: a plain click puts the caret, Ctrl or ⌘ and the middle button jump, never a page', () => {
    vi.useFakeTimers()
    const opened = vi.spyOn(window, 'open').mockImplementation(() => null)
    const editor = makeEditor(LONG)
    caretAt(editor, 2)
    click(editor, 'Zum Ziel')
    expect(editor.state.selection.head).toBe(2)
    click(editor, 'Zum Ziel', { ctrlKey: true })
    expect(editor.state.selection.head).toBe(endOf(editor, 3))
    expect(editor.view.dom.querySelector('.nn-jump-flash')?.textContent).toContain('Ziel')
    vi.advanceTimersByTime(FLASH_MS + 10)
    expect(editor.view.dom.querySelector('.nn-jump-flash')).toBeNull()
    caretAt(editor, 2)
    click(editor, 'Zum Ziel', { metaKey: true })
    expect(editor.state.selection.head).toBe(endOf(editor, 3))
    caretAt(editor, 2)
    click(editor, 'Zum Ziel', { button: 1 }, 'auxclick')
    expect(editor.state.selection.head).toBe(endOf(editor, 3))
    expect(opened).not.toHaveBeenCalled()
    opened.mockRestore()
  })

  it('NOTES-32 AC-3 reading: a plain click jumps', () => {
    const editor = makeEditor(LONG)
    editor.setEditable(false)
    click(editor, 'Zum Ziel')
    expect(jumpsKey.getState(editor.state)?.flash).toBe('ziel')
    expect(jumpsKey.getState(editor.state)?.back).not.toBeNull()
  })

  it('NOTES-32 AC-4 folded sections around the target open: in the document when writing, in the view when reading', () => {
    const content = [P(L('hin', '#tief')), H('Oben', 1, true), P(T('x')), H('Mitte', 2, true), H('Tief', 3), P(T('y'))]
    const writing = makeEditor(content)
    click(writing, 'hin', { ctrlKey: true })
    const folded: boolean[] = []
    writing.state.doc.forEach((node) => node.type.name === 'heading' && folded.push(Boolean(node.attrs.collapsed)))
    expect(folded).toEqual([false, false, false])
    expect(writing.view.dom.querySelectorAll('.nn-hidden')).toHaveLength(0)

    const reading = makeEditor(content)
    reading.setEditable(false)
    expect(reading.view.dom.querySelectorAll('.nn-hidden').length).toBeGreaterThan(0)
    click(reading, 'hin')
    const still: boolean[] = []
    reading.state.doc.forEach((node) => node.type.name === 'heading' && still.push(Boolean(node.attrs.collapsed)))
    expect(still).toEqual([true, true, false])
    expect(reading.view.dom.querySelectorAll('.nn-hidden')).toHaveLength(0)
  })

  it('NOTES-32 AC-5 "Zurück" brings the caret back and goes; typing forgets the place; a new jump starts anew', async () => {
    const editor = makeEditor(LONG)
    await mount(<JumpBar editor={editor} />)
    expect(document.querySelector('[data-testid="jump-back"]')).toBeNull()
    caretAt(editor, 3)
    await act(async () => click(editor, 'Zum Ziel', { ctrlKey: true }))
    const back = document.querySelector<HTMLButtonElement>('[data-testid="jump-back"]')!
    expect(back.textContent).toBe('Zurück')
    await act(async () => back.click())
    expect(editor.state.selection.head).toBe(3)
    expect(document.querySelector('[data-testid="jump-back"]')).toBeNull()

    await act(async () => click(editor, 'Zum Ziel', { ctrlKey: true }))
    expect(jumpsKey.getState(editor.state)?.back).toBe(3)
    await act(async () => typeAt(editor, endOf(editor, 4), 'c'))
    expect(document.querySelector('[data-testid="jump-back"]')).toBeNull()
  })

  it('NOTES-32 AC-6 renaming a heading takes the links along, one undo takes both back, emptied and new text too', () => {
    const editor = makeEditor([P(L('hin', '#ziel'), T(' '), L('auch', '#ziel')), H('Ziel'), P(T('x'))])
    typeAt(editor, endOf(editor, 1), 'e')
    expect(editor.state.doc.child(1).textContent).toBe('Ziele')
    expect(hrefs(editor)).toEqual(['#ziele', '#ziele'])
    editor.commands.undo()
    expect(editor.state.doc.child(1).textContent).toBe('Ziel')
    expect(hrefs(editor)).toEqual(['#ziel', '#ziel'])
    // Emptied: the links wait; written anew: they follow the new text.
    const heading = endOf(editor, 1)
    editor.view.dispatch(editor.state.tr.delete(heading - 4, heading))
    expect(editor.state.doc.child(1).textContent).toBe('')
    expect(hrefs(editor)).toEqual(['#ziel', '#ziel'])
    typeAt(editor, endOf(editor, 1), 'N')
    typeAt(editor, endOf(editor, 1), 'eu')
    expect(hrefs(editor)).toEqual(['#neu', '#neu'])
  })

  it('NOTES-32 AC-6 a heading of the same name ahead keeps each link on its own heading', () => {
    // "Zie" ahead becomes "Ziel": the heading behind it turns from #ziel into #ziel-1, and the link goes with it.
    const editor = makeEditor([P(L('zum zweiten', '#ziel')), H('Zie'), H('Ziel')])
    typeAt(editor, endOf(editor, 1), 'l')
    expect(hrefs(editor)).toEqual(['#ziel-1'])
  })

  it('NOTES-32 AC-7 EC-5 a link whose heading is gone is dashed with a hint, says so when used and changes with the heading', () => {
    vi.useFakeTimers()
    const editor = makeEditor(LONG)
    const gone = linkElement(editor, 'ins Leere').closest('.nn-jump-gone') ?? linkElement(editor, 'ins Leere').querySelector('.nn-jump-gone')
    expect(gone?.getAttribute('title')).toBe('Diese Stelle gibt es nicht mehr')
    expect(linkElement(editor, 'Zum Ziel').closest('.nn-jump-gone')).toBeNull()
    caretAt(editor, 2)
    click(editor, 'ins Leere', { ctrlKey: true })
    expect(editor.state.selection.head).toBe(2)
    expect(jumpsKey.getState(editor.state)?.notice).toBe('gone')
    vi.advanceTimersByTime(NOTICE_MS + 10)
    expect(jumpsKey.getState(editor.state)?.notice).toBeNull()
    // EC-5: the heading comes, the link is a link again.
    editor.commands.insertContentAt(editor.state.doc.content.size, H('Nirgends'))
    const after = linkElement(editor, 'ins Leere')
    expect(after.closest('.nn-jump-gone') ?? after.querySelector('.nn-jump-gone')).toBeNull()
  })

  it('NOTES-32 AC-11 every link says on hover what Ctrl-click does; holding Ctrl or ⌘ shows the pointer', () => {
    const editor = makeEditor([P(L('Zum Ziel', '#ziel'), T(' und '), L('Seite', 'https://example.org/')), H('Ziel')])
    const titled = (text: string) => {
      const link = linkElement(editor, text)
      return (link.closest('[title]') ?? link.querySelector('[title]'))?.getAttribute('title')
    }
    expect(titled('Zum Ziel')).toBe('Strg + Klick: zu „Ziel“ springen')
    expect(titled('Seite')).toBe('Strg + Klick: Link öffnen')
    // The pointer: the class on the editor's frame follows the key, and goes with the window's focus.
    const frame = editor.view.dom.parentElement!
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Control', ctrlKey: true }))
    expect(frame.classList.contains('nn-follow')).toBe(true)
    window.dispatchEvent(new KeyboardEvent('keyup', { key: 'Control' }))
    expect(frame.classList.contains('nn-follow')).toBe(false)
    editor.view.dom.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, metaKey: true }))
    expect(frame.classList.contains('nn-follow')).toBe(true)
    window.dispatchEvent(new Event('blur'))
    expect(frame.classList.contains('nn-follow')).toBe(false)
    const css = files.readFileSync('src/editor/editor.css', 'utf-8')
    expect(css).toContain('.nn-follow .ProseMirror a[href]')
  })

  it('NOTES-32 AC-7 the notice under the text says the place is gone', async () => {
    const editor = makeEditor(LONG)
    await mount(<JumpBar editor={editor} />)
    await act(async () => click(editor, 'ins Leere', { ctrlKey: true }))
    expect(document.querySelector('[data-testid="jump-notice"]')?.textContent).toBe('Diese Stelle gibt es nicht mehr')
  })

  it('NOTES-32 EC-2 pasted # links stay only when the note has their heading', () => {
    const editor = makeEditor([P(T('x')), H('Ziel')])
    const html = '<p><a href="#ziel">hier</a> und <a href="#cite_note-1">[1]</a> und <a href="https://example.org">web</a></p>'
    const out = editorProps.transformPastedHTML(html, editor.view)
    expect(out).toContain('href="#ziel"')
    expect(out).not.toContain('cite_note')
    expect(out).toContain('href="https://example.org"')
  })

  it('NOTES-32 EC-4 only the window that renamed moves the links; the other gets them once', () => {
    const one = new Y.Doc()
    const two = new Y.Doc()
    one.on('update', (update: Uint8Array, origin: unknown) => origin !== 'two' && Y.applyUpdate(two, update, 'one'))
    two.on('update', (update: Uint8Array, origin: unknown) => origin !== 'one' && Y.applyUpdate(one, update, 'two'))
    const a = makeEditor([P(L('hin', '#ziel')), H('Ziel')], one)
    const b = makeEditor(undefined, two)
    expect(hrefs(b)).toEqual(['#ziel'])
    typeAt(a, endOf(a, 1), 'e')
    expect(hrefs(a)).toEqual(['#ziele'])
    expect(hrefs(b)).toEqual(['#ziele'])
    expect(b.state.doc.toJSON()).toEqual(a.state.doc.toJSON())
    // A rename that comes from elsewhere without its links (the iPhone app, MCP): this window leaves the links alone.
    b.view.dispatch(b.state.tr.insertText('n', endOf(b, 1)).setMeta(ySyncPluginKey, { isChangeOrigin: true }))
    expect(b.state.doc.child(1).textContent).toBe('Zielen')
    expect(hrefs(b)).toEqual(['#ziele'])
  })

  it('NOTES-32 AC-3 the version view jumps inside itself and shows a lost target dashed', async () => {
    const doc = { type: 'doc', content: [P(L('Zum Ziel', '#ziel'), L('weg', '#weg')), H('Ziel'), H('Ziel')] }
    const host = await mount(<VersionView doc={doc as never} />)
    const headings = Array.from(host.querySelectorAll('h2'))
    expect(headings.map((heading) => heading.dataset.anchor)).toEqual(['ziel', 'ziel-1'])
    const scrolled = vi.fn()
    headings[0].scrollIntoView = scrolled
    const link = Array.from(host.querySelectorAll('a')).find((a) => a.textContent === 'Zum Ziel')!
    expect(link.getAttribute('target')).toBeNull()
    await act(async () => link.click())
    expect(scrolled).toHaveBeenCalled()
    expect(headings[0].classList.contains('nn-jump-flash')).toBe(true)
    expect(host.querySelector('.nn-jump-gone')?.getAttribute('title')).toBe('Diese Stelle gibt es nicht mehr')
  })
})
