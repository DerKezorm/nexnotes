/**
 * Jump links inside a note (NOTES-32): a link whose target is `#<anchor>` leads to a heading of the same note. Nothing
 * of it is in the document beyond the link mark (format 1 unchanged); the anchors come from the headings' texts
 * (`headingAnchors` in `schema.mjs`, the same rule as the server and the iPhone app).
 *
 * - jumping (AC-3): the heading comes to the top, the caret to its end (when writing), the heading lights up briefly;
 * - sections folded around the target open first (AC-4): in the document when writing, in this view only when reading;
 * - "Zurück" brings view and caret to where the jump began (AC-5); typing or another jump forgets that place;
 * - renaming a heading takes the links to it along, in the same step (AC-6), only in the window that renamed (EC-4);
 * - a link whose heading is gone is drawn dashed with a hint (AC-7, EC-5);
 * - every link says on hover what a click does, and the pointer shows while Ctrl or ⌘ is held (AC-11).
 */
import { Extension } from '@tiptap/core'
import type { Mark, Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, TextSelection, type EditorState, type Transaction } from '@tiptap/pm/state'
import { Mapping } from '@tiptap/pm/transform'
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view'
import { ySyncPluginKey } from '@tiptap/y-tiptap'

import { headingAnchors, jumpAnchor, noteLink } from './schema.mjs'

type T = (key: string, values?: Record<string, unknown>) => string

/** How long the heading lights up after a jump (AC-3), and how long a notice stays. */
export const FLASH_MS = 1500
export const NOTICE_MS = 2500

type Pending = { pos: number; anchor: string }

export type JumpsState = {
  /** Where the last jump began (AC-5), mapped through every change; null when there is nothing to go back to. */
  back: number | null
  /** The note and place "Zurück" leads to after arriving by a link from another note (NOTES-33 AC-3). */
  away: Away | null
  /** The anchor of the heading that lights up (AC-3). */
  flash: string | null
  /** The notice under the text: the target of a jump is gone (AC-7). */
  notice: Notice | null
  /** Folded headings opened in this view only (AC-4, a note one may only read), by position. */
  opened: number[]
  /** Headings that lost their anchor by being emptied, with the anchor they had: when they get text again, the links
   * follow them (AC-6). */
  pending: Pending[]
  decorations: DecorationSet
}

/** What the notice under the text says: a jump's heading is gone (AC-7), or a linked note is not there (NOTES-33
 * AC-7). */
export type Notice = 'gone' | 'trash' | 'note-gone' | 'hidden'

/** A place in another note. */
export type Away = { note: string; pos: number }

type JumpsMeta =
  | { back: number | null; flash?: string | null; opened?: number[] }
  | { away: Away | null }
  | { flash: null }
  | { notice: Notice | null }
  | { forget: true }

export const jumpsKey = new PluginKey<JumpsState>('noteJumps')

/** Whether a transaction is this window's own (not another window's change, not an undo coming back from Yjs). */
function own(tr: Transaction): boolean {
  return tr.docChanged && !tr.getMeta(ySyncPluginKey)
}

/** The key that follows a link in the editor, as the toolbar names it. */
const MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)

/** The anchors of the document's headings by position. */
function anchorsAt(doc: PMNode): Map<number, string> {
  return new Map(headingAnchors(doc).map((heading) => [heading.pos, heading.anchor]))
}

function headingAt(doc: PMNode, pos: number): PMNode | null {
  const node = pos >= 0 && pos < doc.content.size ? doc.nodeAt(pos) : null
  return node?.type.name === 'heading' ? node : null
}

function mapPositions(positions: number[], mapping: Mapping | Transaction['mapping'], doc: PMNode): number[] {
  const out: number[] = []
  for (const pos of positions) {
    const result = mapping.mapResult(pos, 1)
    if (!result.deleted && headingAt(doc, result.pos)) out.push(result.pos)
  }
  return out
}

/** Every jump link of the document: where its text runs and the anchor it names. */
export function jumpLinks(doc: PMNode): Array<{ from: number; to: number; anchor: string; mark: Mark }> {
  const out: Array<{ from: number; to: number; anchor: string; mark: Mark }> = []
  doc.descendants((node, pos) => {
    if (!node.isText) return true
    for (const mark of node.marks) {
      if (mark.type.name !== 'link') continue
      const anchor = jumpAnchor(mark.attrs.href)
      if (anchor === null) continue
      const last = out[out.length - 1]
      // One link over several text nodes (bold in the middle) is one range.
      if (last && last.to === pos && last.anchor === anchor) last.to = pos + node.nodeSize
      else out.push({ from: pos, to: pos + node.nodeSize, anchor, mark })
    }
    return false
  })
  return out
}

/** Every other link (an address, not a jump): where its text runs. */
function addressLinks(doc: PMNode): Array<{ from: number; to: number; href: string }> {
  const out: Array<{ from: number; to: number; href: string }> = []
  doc.descendants((node, pos) => {
    if (!node.isText) return true
    for (const mark of node.marks) {
      if (mark.type.name !== 'link' || jumpAnchor(mark.attrs.href) !== null || noteLink(mark.attrs.href) !== null) continue
      const href = String(mark.attrs.href ?? '')
      const last = out[out.length - 1]
      if (last && last.to === pos && last.href === href) last.to = pos + node.nodeSize
      else out.push({ from: pos, to: pos + node.nodeSize, href })
    }
    return false
  })
  return out
}

function decorate(state: { doc: PMNode }, flash: string | null, t: T): DecorationSet {
  const anchors = anchorsAt(state.doc)
  const headings = new Map<string, string>()
  for (const [pos, anchor] of anchors) if (!headings.has(anchor)) headings.set(anchor, state.doc.nodeAt(pos)?.textContent.trim() ?? '')
  const key = MAC ? '⌘' : t('editor.jump.ctrl')
  const decorations: Decoration[] = []
  for (const link of jumpLinks(state.doc)) {
    const heading = headings.get(link.anchor)
    decorations.push(
      Decoration.inline(
        link.from,
        link.to,
        heading !== undefined ? { class: 'nn-jump', title: t('editor.jump.hint', { key, heading }) } : { class: 'nn-jump nn-jump-gone', title: t('editor.jump.gone') },
      ),
    )
  }
  // AC-11: an address says how it opens too.
  for (const link of addressLinks(state.doc)) decorations.push(Decoration.inline(link.from, link.to, { class: 'nn-link', title: t('editor.jump.open', { key }) }))
  if (flash) {
    for (const [pos, anchor] of anchors) {
      const node = state.doc.nodeAt(pos)
      if (anchor === flash && node) decorations.push(Decoration.node(pos, pos + node.nodeSize, { class: 'nn-jump-flash' }))
    }
  }
  return DecorationSet.create(state.doc, decorations)
}

/** AC-6: anchors that changed with this step, old to new, for links to follow. */
export function renamed(trs: readonly Transaction[], before: EditorState, after: EditorState): Map<string, string> {
  const mapping = new Mapping()
  for (const tr of trs) mapping.appendMapping(tr.mapping)
  const now = anchorsAt(after.doc)
  const moves = new Map<string, string>()
  for (const [pos, anchor] of anchorsAt(before.doc)) {
    const result = mapping.mapResult(pos, 1)
    if (result.deleted) continue
    const next = now.get(result.pos)
    if (next && next !== anchor) moves.set(anchor, next)
  }
  for (const pending of jumpsKey.getState(before)?.pending ?? []) {
    const result = mapping.mapResult(pending.pos, 1)
    const next = result.deleted ? undefined : now.get(result.pos)
    if (next && next !== pending.anchor && !moves.has(pending.anchor)) moves.set(pending.anchor, next)
  }
  return moves
}

/** The links of a document moved to new anchors, in one transaction (or null when none points to a moved one). */
function follow(state: EditorState, moves: Map<string, string>): Transaction | null {
  if (!moves.size) return null
  const tr = state.tr
  for (const link of jumpLinks(state.doc)) {
    const next = moves.get(link.anchor)
    if (!next) continue
    const type = link.mark.type
    tr.removeMark(link.from, link.to, type)
    tr.addMark(link.from, link.to, type.create({ ...link.mark.attrs, href: `#${next}` }))
  }
  return tr.docChanged ? tr.setMeta(jumpsKey, { forget: true } satisfies JumpsMeta).setMeta('addToHistory', true) : null
}

function jumpsPlugin(t: T): Plugin<JumpsState> {
  return new Plugin<JumpsState>({
    key: jumpsKey,
    state: {
      init: (_config, state) => ({ back: null, away: null, flash: null, notice: null, opened: [], pending: [], decorations: decorate(state, null, t) }),
      apply: (tr, old, before, after) => {
        const meta = tr.getMeta(jumpsKey) as JumpsMeta | undefined
        let { back, away, flash, notice, opened, pending } = old
        if (tr.docChanged) {
          back = back === null ? null : tr.mapping.map(back, -1)
          opened = mapPositions(opened, tr.mapping, tr.doc)
          // Headings emptied by this step keep the anchor they had (AC-6), until they get one again or go.
          const kept: Pending[] = []
          for (const item of pending) {
            const result = tr.mapping.mapResult(item.pos, 1)
            const node = result.deleted ? null : headingAt(tr.doc, result.pos)
            if (node && !node.textContent.trim()) kept.push({ pos: result.pos, anchor: item.anchor })
          }
          const now = anchorsAt(after.doc)
          for (const [pos, anchor] of anchorsAt(before.doc)) {
            const result = tr.mapping.mapResult(pos, 1)
            const node = result.deleted ? null : headingAt(tr.doc, result.pos)
            if (node && !now.has(result.pos) && !kept.some((item) => item.pos === result.pos)) kept.push({ pos: result.pos, anchor })
          }
          pending = kept
          // Typing forgets where the jump began (AC-5); unfolding for a jump and links following a heading do not.
          if (own(tr) && !meta) {
            back = null
            away = null
          }
        }
        if (meta && 'back' in meta) {
          back = meta.back
          if (meta.flash !== undefined) flash = meta.flash
          if (meta.opened) opened = [...new Set([...opened, ...meta.opened])]
          notice = null
        } else if (meta && 'away' in meta) {
          away = meta.away
        } else if (meta && 'flash' in meta) {
          flash = meta.flash
        } else if (meta && 'notice' in meta) {
          notice = meta.notice
        }
        const decorations = tr.docChanged || flash !== old.flash ? decorate(after, flash, t) : old.decorations.map(tr.mapping, tr.doc)
        return { back, away, flash, notice, opened, pending, decorations }
      },
    },
    appendTransaction: (trs, before, after) => (trs.some(own) ? follow(after, renamed(trs.filter(own), before, after)) : null),
    // AC-11: while Ctrl or ⌘ is held, links show the pointer (a plain click puts the caret into them).
    view: (view) => {
      const hold = (on: boolean) => view.dom.parentElement?.classList.toggle('nn-follow', on)
      const keys = (event: KeyboardEvent) => hold(event.ctrlKey || event.metaKey)
      const off = () => hold(false)
      window.addEventListener('keydown', keys)
      window.addEventListener('keyup', keys)
      window.addEventListener('blur', off)
      return {
        destroy: () => {
          window.removeEventListener('keydown', keys)
          window.removeEventListener('keyup', keys)
          window.removeEventListener('blur', off)
          off()
        },
      }
    },
    props: {
      decorations: (state) => jumpsKey.getState(state)?.decorations,
      handleDOMEvents: {
        // Ctrl held before the mouse came into the window: the key events went elsewhere.
        mousemove: (view, event) => {
          view.dom.parentElement?.classList.toggle('nn-follow', event.ctrlKey || event.metaKey)
          return false
        },
      },
    },
  })
}

export function noteJumps(t: T) {
  return Extension.create({
    name: 'noteJumps',
    // Before the folding of `extensions.ts`, which reads what a jump opened in this view (AC-4).
    priority: 101,
    addProseMirrorPlugins() {
      return [jumpsPlugin(t)]
    },
  })
}

// --- Jumping -------------------------------------------------------------------------------------------------------

type FoldedRanges = (doc: PMNode, opened?: number[]) => Array<{ heading: number; from: number; to: number }>

let foldedRangesOf: FoldedRanges = () => []

/** The folding of `extensions.ts` tells which sections hide what (set there, to keep the two files apart). */
export function setFoldedRanges(ranges: FoldedRanges): void {
  foldedRangesOf = ranges
}

/** The folded headings that hide `pos`, outermost first, opening one after the other (nested sections, AC-4). */
function foldsAround(doc: PMNode, pos: number, opened: number[]): number[] {
  const open = [...opened]
  const out: number[] = []
  for (let round = 0; round < 50; round++) {
    const hiding = foldedRangesOf(doc, open).find((range) => pos >= range.from && pos < range.to)
    if (!hiding) break
    out.push(hiding.heading)
    open.push(hiding.heading)
  }
  return out
}

function scrollToHeading(view: EditorView, pos: number, block: ScrollLogicalPosition): void {
  const element = view.nodeDOM(pos)
  if (element instanceof HTMLElement) element.scrollIntoView?.({ block, behavior: 'smooth' })
}

const timers = new WeakMap<EditorView, { flash?: ReturnType<typeof setTimeout>; notice?: ReturnType<typeof setTimeout> }>()

function later(view: EditorView, which: 'flash' | 'notice', ms: number, meta: JumpsMeta): void {
  const own = timers.get(view) ?? {}
  clearTimeout(own[which])
  own[which] = setTimeout(() => {
    if (!view.isDestroyed) view.dispatch(view.state.tr.setMeta(jumpsKey, meta))
  }, ms)
  timers.set(view, own)
}

/** Jumps to the heading of `anchor` (AC-3, AC-4); false (and the notice of AC-7) when the note has no such heading. */
export function jumpTo(view: EditorView, anchor: string, remember = true): boolean {
  const { state } = view
  const target = headingAnchors(state.doc).find((heading) => heading.anchor === anchor)
  if (!target) {
    view.dispatch(state.tr.setMeta(jumpsKey, { notice: 'gone' } satisfies JumpsMeta))
    later(view, 'notice', NOTICE_MS, { notice: null })
    return false
  }
  const opened = jumpsKey.getState(state)?.opened ?? []
  const folds = foldsAround(state.doc, target.pos, opened)
  // The start of the selection: a Ctrl-click selects the whole paragraph around the link, whose end is the next block.
  const from = remember ? state.selection.from : null
  let tr = state.tr
  if (view.editable) {
    // Opened for everyone, as a click on the arrow would (AC-4).
    for (const heading of folds) {
      const node = tr.doc.nodeAt(heading)
      if (node) tr = tr.setNodeMarkup(heading, undefined, { ...node.attrs, collapsed: false })
    }
    const end = target.pos + target.node.nodeSize - 1
    tr = tr.setSelection(TextSelection.create(tr.doc, end))
    tr.setMeta(jumpsKey, { back: from, flash: anchor } satisfies JumpsMeta)
  } else {
    tr.setMeta(jumpsKey, { back: from, flash: anchor, opened: folds } satisfies JumpsMeta)
  }
  view.dispatch(tr)
  if (view.editable) view.focus()
  scrollToHeading(view, target.pos, 'start')
  later(view, 'flash', FLASH_MS, { flash: null })
  return true
}

let goAway: (away: Away) => void = () => {}

/** How "Zurück" goes to another note (set by the links between notes, to keep the two files apart). */
export function setGoAway(go: (away: Away) => void): void {
  goAway = go
}

/** Arrived by a link from another note: "Zurück" leads there (NOTES-33 AC-3). */
export function setAway(view: EditorView, away: Away | null): void {
  view.dispatch(view.state.tr.setMeta(jumpsKey, { away } satisfies JumpsMeta))
}

/** Shows a notice under the text for a moment. */
export function showNotice(view: EditorView, notice: Notice): void {
  view.dispatch(view.state.tr.setMeta(jumpsKey, { notice } satisfies JumpsMeta))
  later(view, 'notice', NOTICE_MS, { notice: null })
}

/** "Zurück" (AC-5): view and caret where the last jump began; the button goes. After a jump inside the note, back
 * there first; else to the note a link came from (NOTES-33 AC-3). */
export function jumpBack(view: EditorView): boolean {
  const state = jumpsKey.getState(view.state)
  const back = state?.back
  if ((back === null || back === undefined) && state?.away) {
    const away = state.away
    view.dispatch(view.state.tr.setMeta(jumpsKey, { away: null } satisfies JumpsMeta))
    goAway(away)
    return true
  }
  if (back === null || back === undefined) return false
  const at = Math.min(back, view.state.doc.content.size)
  let tr = view.state.tr.setMeta(jumpsKey, { back: null } satisfies JumpsMeta)
  if (view.editable) {
    tr = tr.setSelection(TextSelection.near(view.state.doc.resolve(at)))
  }
  view.dispatch(tr)
  if (view.editable) view.focus()
  // The block that holds the place (its outermost one: a list or a table as a whole) comes to the middle.
  const $at = view.state.doc.resolve(at)
  const block = $at.depth >= 1 ? $at.before(1) : at
  const element = view.nodeDOM(block)
  if (element instanceof HTMLElement) element.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
  return true
}

/** AC-3: what a click on a jump link does: true when it jumped (or said the target is gone). */
export function clickedJump(view: EditorView, href: string | null, withModifier: boolean): boolean | null {
  const anchor = jumpAnchor(href)
  if (anchor === null) return null
  // Writing: a plain click puts the caret into the link, as with every link; Ctrl or ⌘ jumps. Reading: a click jumps.
  if (view.editable && !withModifier) return false
  jumpTo(view, anchor)
  return true
}

/** EC-2: in pasted HTML, `#` links lose their target unless this note has the heading they name. */
export function keepKnownJumps(html: string, doc: PMNode): string {
  if (!html.includes('href="#') && !html.includes("href='#")) return html
  const known = new Set(headingAnchors(doc).map((heading) => heading.anchor))
  const parsed = new DOMParser().parseFromString(html, 'text/html')
  let changed = false
  parsed.querySelectorAll('a[href^="#"]').forEach((element) => {
    const anchor = jumpAnchor(element.getAttribute('href'))
    if (anchor !== null && known.has(anchor)) return
    element.removeAttribute('href')
    changed = true
  })
  return changed ? parsed.body.innerHTML : html
}
