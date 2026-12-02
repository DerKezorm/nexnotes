/**
 * NOTES-10 EC-12: the caret before, after and between blocks one cannot write in (pictures, files, videos, link
 * cards, contact cards, sketches, recordings), with the arrow keys, Enter, typing and a click. The editor runs as in
 * the app, on a Yjs document; the document keeps format "nexnotes-doc 1" (no node of its own for the gap).
 */
import { Editor, type JSONContent } from '@tiptap/core'
import { GapCursor } from '@tiptap/pm/gapcursor'
import { NodeSelection, TextSelection } from '@tiptap/pm/state'
import * as Y from 'yjs'

import i18n from '../i18n'
import { arrowFrom, besideBlock, blockGapsKey, clickedGap } from './blockGaps'
import { editorExtensions, editorProps } from './extensions'
import { presenceUser } from './presence'
import { NoteProvider } from './provider'

const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)
const made: Editor[] = []
const ID = 'abcdefghijklmnopqrstuv'
const ID2 = 'ABCDEFGHIJKLMNOPQRSTUV'

/** Every block one cannot write in, as a note holds it. */
const BLOCKS: Record<string, JSONContent> = {
  image: { type: 'image', attrs: { id: ID, name: 'photo.jpg' } },
  attachment: { type: 'attachment', attrs: { id: ID, name: 'paper.pdf' } },
  video: { type: 'attachment', attrs: { id: ID, name: 'clip.mov' } },
  linkPreview: { type: 'linkPreview', attrs: { href: 'https://example.org/', title: 'Example' } },
  contact: { type: 'linkPreview', attrs: { href: `https://folk.example/?k=7#nexnotes-contact=${ID2}`, title: 'Anna', site: 'nexfolk' } },
  drawing: { type: 'drawing', attrs: { id: ID, name: 'sketch' } },
  recording: { type: 'recording', attrs: { id: ID, name: 'memo' } },
  line: { type: 'horizontalRule' },
}

function makeEditor(content?: JSONContent[]): Editor {
  const element = document.createElement('div')
  document.body.appendChild(element)
  const doc = new Y.Doc()
  const provider = new NoteProvider('note', doc, { socket: () => { throw new Error('offline in tests') } })
  const editor = new Editor({ element, extensions: editorExtensions({ doc, provider, me: presenceUser(1, 'person'), t, placeholder: 'Start writing', noteId: 'note' }), editorProps })
  if (content) editor.commands.setContent({ type: 'doc', content })
  made.push(editor)
  return editor
}

function press(editor: Editor, key: string): boolean {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
  return Boolean(editor.view.someProp('handleKeyDown', (handler) => handler(editor.view, event)))
}

function typeText(editor: Editor, text: string): void {
  const { from, to } = editor.state.selection
  const handled = editor.view.someProp('handleTextInput', (handler) => handler(editor.view, from, to, text, () => editor.state.tr.insertText(text, from, to)))
  if (!handled) editor.view.dispatch(editor.state.tr.insertText(text, from, to))
}

function shape(editor: Editor): string[] {
  const out: string[] = []
  editor.state.doc.forEach((node) => out.push(node.isTextblock ? `${node.type.name}:${node.textContent}` : node.type.name))
  return out
}

function choose(editor: Editor, index: number): void {
  let at = -1
  editor.state.doc.forEach((_node, pos, i) => {
    if (i === index) at = pos
  })
  editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, at)))
}

/** Gives the top-level blocks of the editor stacked places on the page, 100 px each with 10 px between. */
function layOut(editor: Editor): HTMLElement[] {
  const doms: HTMLElement[] = []
  let top = 0
  editor.state.doc.forEach((_node, pos) => {
    const dom = editor.view.nodeDOM(pos) as HTMLElement
    const rect = new DOMRect(0, top + 10, 600, 100)
    dom.getBoundingClientRect = () => rect
    doms.push(dom)
    top += 110
  })
  return doms
}

function mouseDown(editor: Editor, target: Element, y: number): boolean {
  const event = new MouseEvent('mousedown', { button: 0, clientX: 300, clientY: y, bubbles: true, cancelable: true })
  Object.defineProperty(event, 'target', { value: target })
  return Boolean(editor.view.someProp('handleDOMEvents', (handlers) => handlers.mousedown?.(editor.view, event)))
}

beforeAll(async () => {
  await i18n.changeLanguage('en')
  const noRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList
  Range.prototype.getClientRects = noRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
  Element.prototype.getClientRects = noRects
})

afterEach(() => {
  while (made.length) made.pop()!.destroy()
  document.body.innerHTML = ''
})

describe('NOTES-10 EC-12 the caret around blocks one cannot write in', () => {
  it('NOTES-10 EC-12 a picture put into an empty note: a line stays after it, the arrow up leads before it and typing writes there', () => {
    const editor = makeEditor()
    editor.chain().insertContentAt(editor.state.selection.to, [BLOCKS.image]).run()
    expect(shape(editor)).toEqual(['image', 'paragraph:'])
    choose(editor, 0)
    expect(press(editor, 'ArrowUp')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(GapCursor)
    expect(editor.state.selection.head).toBe(0)
    typeText(editor, 'Before')
    expect(shape(editor)).toEqual(['paragraph:Before', 'image', 'paragraph:'])
    expect(editor.state.selection).toBeInstanceOf(TextSelection)
    // And after it: the line at the end.
    choose(editor, 1)
    expect(press(editor, 'ArrowDown')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(TextSelection)
    expect(editor.state.selection.$head.parent.type.name).toBe('paragraph')
    expect(editor.state.selection.$head.index(0)).toBe(2)
    typeText(editor, 'After')
    expect(shape(editor)).toEqual(['paragraph:Before', 'image', 'paragraph:After'])
  })

  it.each(Object.keys(BLOCKS))('NOTES-10 EC-12 %s: between two of them and before the first the arrows find a gap, Enter opens a line there', (kind) => {
    const editor = makeEditor([BLOCKS[kind], BLOCKS[kind]])
    // The line at the end is always there (the editor adds it, as before).
    expect(shape(editor)).toEqual([BLOCKS[kind].type, BLOCKS[kind].type, 'paragraph:'])
    choose(editor, 0)
    const first = editor.state.doc.firstChild!.nodeSize
    for (const key of ['ArrowDown', 'ArrowRight']) {
      choose(editor, 0)
      expect(press(editor, key)).toBe(true)
      expect(editor.state.selection).toBeInstanceOf(GapCursor)
      expect(editor.state.selection.head).toBe(first)
    }
    // From the gap on to the next block, and back.
    expect(press(editor, 'ArrowDown')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(NodeSelection)
    expect(editor.state.selection.from).toBe(first)
    expect(press(editor, 'ArrowLeft')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(GapCursor)
    expect(press(editor, 'ArrowUp')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(NodeSelection)
    expect(editor.state.selection.from).toBe(0)
    expect(press(editor, 'ArrowLeft')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(GapCursor)
    expect(editor.state.selection.head).toBe(0)
    // At the very start the gap stays.
    expect(press(editor, 'ArrowUp')).toBe(true)
    expect(editor.state.selection.head).toBe(0)
    // Enter between the two opens a line with the caret in it.
    choose(editor, 0)
    press(editor, 'ArrowDown')
    expect(press(editor, 'Enter')).toBe(true)
    expect(shape(editor)).toEqual([BLOCKS[kind].type, 'paragraph:', BLOCKS[kind].type, 'paragraph:'])
    expect(editor.state.selection.$head.index(0)).toBe(1)
    // The blocks keep what they name.
    expect(editor.state.doc.child(0).attrs).toEqual(editor.state.doc.child(2).attrs)
  })

  it('NOTES-10 EC-12 Enter on a chosen block opens a line after it; a block beside text leads into that text', () => {
    const editor = makeEditor([{ type: 'paragraph', content: [{ type: 'text', text: 'Top' }] }, BLOCKS.image, BLOCKS.contact])
    choose(editor, 1)
    expect(press(editor, 'ArrowUp')).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(TextSelection)
    expect(editor.state.selection.head).toBe(4)
    choose(editor, 1)
    expect(press(editor, 'Enter')).toBe(true)
    expect(shape(editor)).toEqual(['paragraph:Top', 'image', 'paragraph:', 'linkPreview', 'paragraph:'])
    typeText(editor, 'between')
    expect(shape(editor)).toEqual(['paragraph:Top', 'image', 'paragraph:between', 'linkPreview', 'paragraph:'])
  })

  it('NOTES-10 EC-12 a block beside a list leads into the list\'s nearest text', () => {
    const editor = makeEditor([
      { type: 'bulletList', content: [{ type: 'listItem', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'one' }] }] }] },
      BLOCKS.image,
    ])
    const at = editor.state.doc.firstChild!.nodeSize
    const before = besideBlock(editor.state.doc, at, 'before')
    expect(before).toBeInstanceOf(TextSelection)
    expect(before!.$head.parent.textContent).toBe('one')
  })

  it('NOTES-10 EC-12 a phone keyboard (no key press) types at a gap: the line opens first', () => {
    const editor = makeEditor([BLOCKS.image, BLOCKS.attachment])
    editor.view.dispatch(editor.state.tr.setSelection(new GapCursor(editor.state.doc.resolve(0))))
    const event = new InputEvent('beforeinput', { inputType: 'insertText', data: 'H', bubbles: true, cancelable: true })
    const handled = editor.view.someProp('handleDOMEvents', (handlers) => handlers.beforeinput?.(editor.view, event))
    // The browser's own input goes on, into the new line.
    expect(handled).toBeFalsy()
    expect(shape(editor)).toEqual(['paragraph:', 'image', 'attachment', 'paragraph:'])
    expect(editor.state.selection).toBeInstanceOf(TextSelection)
    expect(editor.state.selection.head).toBe(1)
  })

  it('NOTES-10 EC-12 a click beside a block puts the caret before (upper half) or after it (lower half), a click in the space between two blocks into that gap', () => {
    const editor = makeEditor([BLOCKS.image, BLOCKS.contact])
    const [image, card, line] = layOut(editor)
    const second = editor.state.doc.firstChild!.nodeSize
    // On the free width beside the picture, upper half: before it.
    expect(mouseDown(editor, image, 30)).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(GapCursor)
    expect(editor.state.selection.head).toBe(0)
    // Lower half: after it, which is the gap before the card.
    expect(mouseDown(editor, image, 100)).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(GapCursor)
    expect(editor.state.selection.head).toBe(second)
    // In the space above the first block and between the two.
    expect(mouseDown(editor, editor.view.dom, 5)).toBe(true)
    expect(editor.state.selection.head).toBe(0)
    expect(mouseDown(editor, editor.view.dom, 115)).toBe(true)
    expect(editor.state.selection.head).toBe(second)
    // Below the card: its line after it, the text line at the end.
    expect(mouseDown(editor, card, 200)).toBe(true)
    expect(editor.state.selection).toBeInstanceOf(TextSelection)
    expect(editor.state.selection.$head.index(0)).toBe(2)
    // A click into the text line itself is the browser's.
    expect(mouseDown(editor, line, 250)).toBe(false)
    expect(mouseDown(editor, editor.view.dom, 400)).toBe(false)
  })

  it('NOTES-10 EC-12 a click on the card, the picture or a button of a block stays theirs', () => {
    const editor = makeEditor([BLOCKS.image, BLOCKS.attachment])
    const [image] = layOut(editor)
    const frame = document.createElement('div')
    frame.setAttribute('data-block-frame', '')
    const picture = document.createElement('button')
    frame.append(picture)
    image.append(frame)
    // The free width of the frame around a narrower picture is free space …
    expect(mouseDown(editor, frame, 90)).toBe(true)
    // … the picture is not (it opens large), nor is anything else drawn in the block.
    expect(mouseDown(editor, picture, 90)).toBe(false)
    expect(clickedGap(editor.view, picture, 90)).toBeNull()
  })

  it('NOTES-10 EC-12 EC-10 a note one only reads: no gap, no new line', () => {
    const editor = makeEditor([BLOCKS.image, BLOCKS.image])
    editor.setEditable(false)
    choose(editor, 0)
    const keys = blockGapsKey.get(editor.state)!.props.handleKeyDown!.bind(blockGapsKey.get(editor.state)!)
    for (const key of ['ArrowDown', 'ArrowUp', 'Enter']) expect(keys(editor.view, new KeyboardEvent('keydown', { key }))).toBe(false)
    const [image] = layOut(editor)
    expect(mouseDown(editor, image, 100)).toBe(false)
    expect(shape(editor)).toEqual(['image', 'image', 'paragraph:'])
  })

  it('NOTES-10 EC-12 text keeps its own arrows', () => {
    const editor = makeEditor([{ type: 'paragraph', content: [{ type: 'text', text: 'abc' }] }, BLOCKS.image])
    editor.view.dispatch(editor.state.tr.setSelection(TextSelection.create(editor.state.doc, 2)))
    expect(arrowFrom(editor.state, 'ArrowDown')).toBeNull()
    expect(arrowFrom(editor.state, 'Home')).toBeNull()
  })
})
