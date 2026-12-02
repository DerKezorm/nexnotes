/**
 * NOTES-27 "Code kopieren": the button on every whole code block of the editor (also when it only reads) and of the
 * read view of a version, its name, what it copies, the tick, and that the note stays as it was.
 */
import { Editor } from '@tiptap/core'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import * as Y from 'yjs'

import i18n from '../i18n'
import { CodeBlock } from './CodeCopy'
import { CONFIRM_MS } from './codeCopy'
import { editorExtensions, editorProps } from './extensions'
import { presenceUser } from './presence'
import { NoteProvider } from './provider'

const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)
const made: Editor[] = []
let copied: string[] = []

function makeEditor(html: string, editable = true): Editor {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const doc = new Y.Doc()
  const provider = new NoteProvider('note', doc, { socket: () => { throw new Error('offline in tests') } })
  const editor = new Editor({
    element,
    extensions: editorExtensions({ doc, provider, me: presenceUser(1, 'person 1'), t, placeholder: 'Start writing' }),
    editorProps,
    editable,
  })
  editor.commands.setContent(html)
  made.push(editor)
  return editor
}

const buttons = (scope: ParentNode = document.body) => [...scope.querySelectorAll<HTMLButtonElement>('[data-testid="code-copy"]')]

async function press(button: HTMLButtonElement): Promise<void> {
  await act(async () => {
    button.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }))
    button.click()
    await Promise.resolve()
    await Promise.resolve()
  })
}

type Files = { readFileSync: (file: string, encoding: string) => string }
const fsName = 'node:fs'
const css = ((await import(/* @vite-ignore */ fsName)) as Files).readFileSync('src/editor/editor.css', 'utf-8')

beforeAll(async () => {
  await i18n.changeLanguage('en')
  const noRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList
  Range.prototype.getClientRects = noRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
  Element.prototype.getClientRects = noRects
})

beforeEach(() => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  copied = []
  vi.stubGlobal('isSecureContext', true)
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText: async (text: string) => void copied.push(text) },
  })
})

afterEach(() => {
  while (made.length) made.pop()!.destroy()
  document.body.innerHTML = ''
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const CODE = 'ssh relay\n  docker compose up -d   \n\tcat "a b" && echo $HOME'

describe('NOTES-27 Code kopieren', () => {
  it('NOTES-27 AC-1 every code block has a button with a name, and it copies the text exactly as it stands', async () => {
    const editor = makeEditor('<p>one</p><pre><code>x</code></pre><p>two</p><pre><code>second</code></pre>')
    editor.commands.setContent({ type: 'doc', content: [{ type: 'codeBlock', content: [{ type: 'text', text: CODE }] }, { type: 'codeBlock', content: [{ type: 'text', text: 'second' }] }] })
    const found = buttons(editor.view.dom)
    expect(found).toHaveLength(2)
    expect(found[0].getAttribute('aria-label')).toBe('Copy code')
    expect(found[0].type).toBe('button')
    expect(found[0].closest('.nn-code')!.querySelector('pre code')!.textContent).toBe(CODE)
    await press(found[0])
    expect(copied).toEqual([CODE])
    await press(found[1])
    expect(copied).toEqual([CODE, 'second'])
  })

  it('NOTES-27 AC-2 a tick confirms it for a moment, then the button is as before', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const editor = makeEditor('<pre><code>ls -la</code></pre>')
    const [button] = buttons(editor.view.dom)
    await press(button)
    expect(button.dataset.state).toBe('done')
    expect(button.getAttribute('aria-label')).toBe('Code copied')
    expect(button.querySelector('path')!.getAttribute('d')).toBe('M20 6 9 17l-5-5')
    act(() => void vi.advanceTimersByTime(CONFIRM_MS + 10))
    expect(button.dataset.state).toBe('idle')
    expect(button.getAttribute('aria-label')).toBe('Copy code')
  })

  it('NOTES-27 AC-3 the button is faint until the pointer is over the block, always there without hover, and never printed', () => {
    expect(css).toMatch(/\.nn-code-copy \{[^}]*opacity: 0;/)
    expect(css).toMatch(/\.nn-code:hover \.nn-code-copy,\s*\.nn-code-copy:focus-visible/)
    expect(css).toMatch(/@media \(hover: none\) \{ \.nn-code-copy \{ opacity: 1; \} \}/)
    expect(css).toMatch(/@media print \{ \.nn-code-copy \{ display: none; \} \}/)
  })

  it('NOTES-27 AC-4 the button is there when the note can only be read', async () => {
    const editor = makeEditor('<pre><code>read only</code></pre>', false)
    const [button] = buttons(editor.view.dom)
    expect(button).toBeDefined()
    await press(button)
    expect(copied).toEqual(['read only'])
  })

  it('NOTES-27 AC-4 the read view of a version has it too', async () => {
    const box = document.createElement('div')
    document.body.append(box)
    const root = createRoot(box)
    await act(async () => root.render(<CodeBlock text={CODE} />))
    const [button] = buttons(box)
    expect(button.getAttribute('aria-label')).toBe('Copy code')
    await press(button)
    expect(copied).toEqual([CODE])
    await act(async () => root.unmount())
  })

  it('NOTES-27 AC-5 code inside a paragraph has no button', () => {
    const editor = makeEditor('<p>run <code>ls</code> now</p>')
    expect(editor.view.dom.querySelector('code')).not.toBeNull()
    expect(buttons(editor.view.dom)).toHaveLength(0)
  })

  it('NOTES-27 EC-1 when the clipboard refuses, the button says so instead of a tick', async () => {
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async () => Promise.reject(new Error('no')) } })
    document.execCommand = () => false
    const editor = makeEditor('<pre><code>x</code></pre>')
    const [button] = buttons(editor.view.dom)
    await press(button)
    await act(async () => await Promise.resolve())
    expect(button.dataset.state).toBe('failed')
    expect(button.getAttribute('aria-label')).toBe('Copying did not work')
  })

  it('NOTES-27 EC-2 copying changes nothing in the note, and the button is no part of its text', async () => {
    const editor = makeEditor('<pre><code>echo 1</code></pre><p>after</p>')
    const before = JSON.stringify(editor.getJSON())
    const selection = editor.state.selection.toJSON()
    await press(buttons(editor.view.dom)[0])
    expect(JSON.stringify(editor.getJSON())).toBe(before)
    expect(editor.state.selection.toJSON()).toEqual(selection)
    expect(editor.getText()).not.toContain('Copy code')
    // Typing in the block still works around the button.
    editor.commands.setTextSelection(3)
    editor.commands.insertContent('X')
    expect(editor.view.dom.querySelector('pre code')!.textContent).toContain('X')
    expect(buttons(editor.view.dom)).toHaveLength(1)
  })

  it('NOTES-27 AC-1 the button speaks German too', async () => {
    await i18n.changeLanguage('de')
    try {
      const editor = makeEditor('<pre><code>x</code></pre>')
      expect(buttons(editor.view.dom)[0].getAttribute('aria-label')).toBe('Code kopieren')
    } finally {
      await i18n.changeLanguage('en')
    }
  })
})
