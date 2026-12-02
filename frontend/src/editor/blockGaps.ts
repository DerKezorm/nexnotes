/**
 * Writing before, after and between blocks one cannot write in (NOTES-10 EC-12): pictures, files, videos, link cards,
 * contact cards, sketches, recordings, lines. A note may hold such a block with no line of text beside it (a picture
 * as the first thing of a note, two pictures in a row). The caret gets there all the same:
 *
 * - the arrow keys on a chosen block lead into the line beside it, or, where there is none, to a gap cursor (the
 *   honey bar between the blocks); from a gap cursor they go on to the next block or line;
 * - a click beside a block (on its free width, in the space above or below it) puts the caret there the same way:
 *   in the upper half of a block before it, in the lower half after it;
 * - Enter on a chosen block or at a gap cursor opens a new line there; typing at a gap cursor writes into a new line
 *   (on phones too, whose keyboards send no key presses).
 *
 * Only the editor changes: no node, no mark, no attribute. Format "nexnotes-doc 1" stays as it is; a line comes into
 * the document only when one writes (NOTES-12 Technik, "Schreibmarke um Blöcke").
 */
import { Extension, type AnyExtension } from '@tiptap/core'
import { GapCursor } from '@tiptap/pm/gapcursor'
import type { Node as PMNode, ResolvedPos } from '@tiptap/pm/model'
import { NodeSelection, Plugin, PluginKey, Selection, TextSelection, type EditorState, type Transaction } from '@tiptap/pm/state'
import type { EditorView } from '@tiptap/pm/view'

export type Side = 'before' | 'after'

/** ProseMirror's own rule for where a gap cursor may stand (between blocks where a line of text could go); public in
 * the library, missing from its types. */
const gapAllowed = (GapCursor as unknown as { valid: ($pos: ResolvedPos) => boolean }).valid

/** A block one cannot write in. */
export function isWall(node: PMNode | null | undefined): boolean {
  return Boolean(node && node.isBlock && node.isAtom)
}

/** Where the caret goes for the line on `side` of the block at `pos`: into the text beside it when there is some, at
 * a gap cursor when there is none. */
export function besideBlock(doc: PMNode, pos: number, side: Side): Selection | null {
  const node = doc.nodeAt(pos)
  if (!node) return null
  const gap = side === 'before' ? pos : pos + node.nodeSize
  const $gap = doc.resolve(gap)
  const neighbour = side === 'before' ? $gap.nodeBefore : $gap.nodeAfter
  if (neighbour?.isTextblock) return TextSelection.create(doc, side === 'before' ? gap - 1 : gap + 1)
  if (gapAllowed($gap)) return new GapCursor($gap)
  // A list, a table or a quote beside it: the nearest text inside.
  return Selection.findFrom($gap, side === 'before' ? -1 : 1, true)
}

/** A new empty line at the gap cursor or after the chosen block, with the caret in it. */
export function openLine(state: EditorState): Transaction | null {
  const { selection } = state
  let at: number
  if (selection instanceof GapCursor) at = selection.head
  else if (selection instanceof NodeSelection && isWall(selection.node)) at = selection.to
  else return null
  const $at = state.doc.resolve(at)
  const type = $at.parent.contentMatchAt($at.index()).defaultType
  if (!type?.isTextblock) return null
  const tr = state.tr.insert(at, type.create())
  return tr.setSelection(TextSelection.create(tr.doc, at + 1)).scrollIntoView()
}

const DIRECTIONS: Record<string, -1 | 1> = { ArrowUp: -1, ArrowLeft: -1, ArrowDown: 1, ArrowRight: 1 }

/** Where an arrow key leads from a chosen block or a gap cursor; null leaves the key to ProseMirror. */
export function arrowFrom(state: EditorState, key: string): Selection | null {
  const dir = DIRECTIONS[key]
  if (!dir) return null
  const { selection, doc } = state
  if (selection instanceof NodeSelection && isWall(selection.node)) return besideBlock(doc, selection.from, dir < 0 ? 'before' : 'after')
  if (!(selection instanceof GapCursor)) return null
  const $head = selection.$head
  const neighbour = dir < 0 ? $head.nodeBefore : $head.nodeAfter
  // At the very start or end the gap cursor stays.
  if (!neighbour) return selection
  if (isWall(neighbour)) return NodeSelection.create(doc, dir < 0 ? $head.pos - neighbour.nodeSize : $head.pos)
  if (neighbour.isTextblock) return TextSelection.create(doc, dir < 0 ? $head.pos - 1 : $head.pos + 1)
  return Selection.findFrom($head, dir, true) ?? selection
}

/** Whether a click on `target` hit nothing of the block at `dom` itself: its free width or its frame. */
function onFreeSpace(target: HTMLElement, dom: HTMLElement): boolean {
  return target === dom || target.hasAttribute('data-node-view-wrapper') || target.hasAttribute('data-block-frame')
}

/** The top-level block whose drawing holds `target`, with its place. */
function blockOf(view: EditorView, target: HTMLElement): { node: PMNode; pos: number; dom: HTMLElement } | null {
  let found: { node: PMNode; pos: number; dom: HTMLElement } | null = null
  view.state.doc.forEach((node, pos) => {
    if (found) return
    const dom = view.nodeDOM(pos)
    if (dom instanceof HTMLElement && dom.contains(target)) found = { node, pos, dom }
  })
  return found
}

function sideOf(dom: HTMLElement, y: number): Side {
  const rect = dom.getBoundingClientRect()
  return y < rect.top + rect.height / 2 ? 'before' : 'after'
}

/**
 * Where a click at (`x`, `y`) on `target` puts the caret, when it hit the free space beside a block one cannot write
 * in; null leaves the click to the browser and ProseMirror (text, a card, a picture, a button).
 */
export function clickedGap(view: EditorView, target: HTMLElement, y: number): Selection | null {
  const { doc } = view.state
  if (target !== view.dom) {
    const block = blockOf(view, target)
    if (!block || !isWall(block.node) || !onFreeSpace(target, block.dom)) return null
    return besideBlock(doc, block.pos, sideOf(block.dom, y))
  }
  // On the editor itself: in the space between two blocks, above the first or below the last.
  let previous: { node: PMNode; pos: number } | null = null
  let result: Selection | null | undefined
  doc.forEach((node, pos) => {
    if (result !== undefined) return
    const dom = view.nodeDOM(pos)
    if (!(dom instanceof HTMLElement)) return
    const rect = dom.getBoundingClientRect()
    if (y < rect.top) {
      if (isWall(node)) result = besideBlock(doc, pos, 'before')
      else if (previous && isWall(previous.node)) result = besideBlock(doc, previous.pos, 'after')
      else result = null
      return
    }
    if (y <= rect.bottom) {
      result = isWall(node) ? besideBlock(doc, pos, sideOf(dom, y)) : null
      return
    }
    previous = { node, pos }
  })
  if (result !== undefined) return result
  const last = previous as { node: PMNode; pos: number } | null
  return last && isWall(last.node) ? besideBlock(doc, last.pos, 'after') : null
}

/** Input that writes text; at a gap cursor it first needs a line to go into. */
const WRITING = new Set(['insertText', 'insertCompositionText', 'insertReplacementText'])

export const blockGapsKey = new PluginKey('noteBlockGaps')

export function blockGapsPlugin(): Plugin {
  return new Plugin({
    key: blockGapsKey,
    props: {
      handleKeyDown(view, event) {
        if (!view.editable || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.isComposing) return false
        if (event.key === 'Enter') {
          const tr = openLine(view.state)
          if (!tr) return false
          view.dispatch(tr)
          return true
        }
        const next = arrowFrom(view.state, event.key)
        if (!next) return false
        if (!next.eq(view.state.selection)) view.dispatch(view.state.tr.setSelection(next).scrollIntoView())
        return true
      },
      handleTextInput(view, _from, _to, text) {
        if (!(view.state.selection instanceof GapCursor)) return false
        const tr = openLine(view.state)
        if (!tr) return false
        view.dispatch(tr.insertText(text))
        return true
      },
      handleDOMEvents: {
        mousedown(view, event) {
          if (!view.editable || event.button !== 0 || event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return false
          const target = event.target
          if (!(target instanceof HTMLElement)) return false
          const place = clickedGap(view, target, event.clientY)
          if (!place) return false
          event.preventDefault()
          view.focus()
          view.dispatch(view.state.tr.setSelection(place).scrollIntoView())
          return true
        },
        // Phones send no key presses: the line is opened just before the keyboard's text goes in.
        beforeinput(view, event) {
          if (!view.editable || !WRITING.has((event as InputEvent).inputType) || !(view.state.selection instanceof GapCursor)) return false
          const tr = openLine(view.state)
          if (tr) view.dispatch(tr)
          return false
        },
      },
    },
  })
}

/** The editor's extension; before the other key handlers, so an arrow on a chosen block never gets lost. */
export function blockGaps(): AnyExtension {
  return Extension.create({
    name: 'noteBlockGaps',
    priority: 1000,
    addProseMirrorPlugins() {
      return [blockGapsPlugin()]
    },
  })
}
