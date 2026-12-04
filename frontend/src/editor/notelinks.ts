/**
 * Links to other notes in the editor (NOTES-33). A link to a note is the link mark with the note's address in the web
 * and the mark `#nexnotes-note` (`noteLink` in `schema.mjs`); nothing else of it is in the document (EC-1).
 *
 * - drawn with a small note symbol before it (AC-4), dashed with the reason when its note is in the trash, gone or one
 *   the account may not see (AC-7), with the hint on hover (AC-3, as NOTES-32 AC-11);
 * - Ctrl/⌘-click (reading: a click) opens the note in the tab on show, at the heading it names, with "Zurück"; the
 *   middle button opens a new tab (AC-3); a link to this note itself jumps inside it (EC-4);
 * - typing `[[` lists notes to link, `[[Title#` the headings of one (AC-2);
 * - renaming a heading here takes the links of other notes along (AC-6, the server does the work);
 * - a pasted address of a note of this server becomes a link to it (EC-7).
 */
import { Extension, type AnyExtension } from '@tiptap/core'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, TextSelection, type EditorState, type Transaction } from '@tiptap/pm/state'
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view'
import { ySyncPluginKey } from '@tiptap/y-tiptap'

import { noteOf } from '../notes/workspace'
import { noteLinksApi, placeOf, type AnchorMove, type FoundNote, type Heading } from '../notelinks/api'
import { onTargets, openNote, targetOf, wantTargets } from '../notelinks/store'
import { jumpTo, jumpsKey, renamed, setGoAway, showNotice } from './jumps'
import { headingAnchors, noteHref, noteLink } from './schema.mjs'

type T = (key: string, values?: Record<string, unknown>) => string

const MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)
/** Suggestions shown at most (AC-2). */
export const MAX_NOTE_SUGGESTIONS = 8
/** How long typing rests before the server is asked. */
const FIND_WAIT_MS = 120
/** Heading renames gathered before the server hears of them. */
const MOVES_WAIT_MS = 800
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

// "Zurück" from a note reached by a link goes back to the note the link stood in (AC-3).
setGoAway((away) => openNote(away.note, { pos: away.pos }))

/** The address links to notes get: the one the page is open at. */
function origin(): string {
  return typeof window === 'undefined' ? 'http://localhost' : window.location.origin
}

/** Every link to a note in the document: where its text runs, the note, the heading. */
export function noteLinksIn(doc: PMNode): Array<{ from: number; to: number; note: string; anchor: string | null; href: string }> {
  const out: Array<{ from: number; to: number; note: string; anchor: string | null; href: string }> = []
  doc.descendants((node, pos) => {
    if (!node.isText) return true
    for (const mark of node.marks) {
      if (mark.type.name !== 'link') continue
      const found = noteLink(mark.attrs.href)
      if (!found) continue
      const last = out[out.length - 1]
      if (last && last.to === pos && last.href === mark.attrs.href) last.to = pos + node.nodeSize
      else out.push({ from: pos, to: pos + node.nodeSize, note: found.note, anchor: found.anchor, href: String(mark.attrs.href) })
    }
    return false
  })
  return out
}

/** EC-7: an address of a note on this server (`/notes/<id>`, a list with `?note=<id>`) as a link to that note. */
export function ownNoteAddress(href: unknown): string | null {
  if (typeof href !== 'string' || noteLink(href)) return null
  let url: URL
  try {
    url = new URL(href)
  } catch {
    return null
  }
  if (url.origin !== origin()) return null
  const note = noteOf(url.pathname, url.search)
  return note && UUID.test(note) ? noteHref(url.origin, note) : null
}

/** EC-7 in pasted HTML. */
export function keepOwnNoteAddresses(html: string): string {
  if (!html.includes('/notes/') && !html.includes('note=')) return html
  const parsed = new DOMParser().parseFromString(html, 'text/html')
  let changed = false
  parsed.querySelectorAll('a[href]').forEach((element) => {
    const next = ownNoteAddress(element.getAttribute('href'))
    if (!next) return
    element.setAttribute('href', next)
    changed = true
  })
  return changed ? parsed.body.innerHTML : html
}

// --- Drawing (AC-4, AC-7) --------------------------------------------------------------------------------------------

function icon(): HTMLElement {
  const element = document.createElement('span')
  element.className = 'nn-notelink-icon'
  element.setAttribute('aria-hidden', 'true')
  return element
}

function decorate(doc: PMNode, self: string, t: T): DecorationSet {
  const key = MAC ? '⌘' : t('editor.jump.ctrl')
  const decorations: Decoration[] = []
  for (const link of noteLinksIn(doc)) {
    const target = link.note === self ? { state: 'ok' as const, title: '' } : targetOf(link.note)
    let attrs: { class: string; title?: string }
    if (link.note === self) attrs = { class: 'nn-notelink', title: t('editor.noteLink.self', { key }) }
    else if (!target) attrs = { class: 'nn-notelink' }
    else if (target.state === 'ok') attrs = { class: 'nn-notelink', title: t('editor.noteLink.open', { key, title: target.title || t('notes.untitled') }) }
    else attrs = { class: 'nn-notelink nn-jump-gone', title: t(target.state === 'trash' ? 'editor.noteLink.trash' : target.state === 'gone' ? 'editor.noteLink.gone' : 'editor.noteLink.hidden') }
    decorations.push(Decoration.widget(link.from, icon, { side: -1, ignoreSelection: true, key: 'notelink-icon' }))
    decorations.push(Decoration.inline(link.from, link.to, attrs))
  }
  return DecorationSet.create(doc, decorations)
}

// --- What is being typed (AC-2) --------------------------------------------------------------------------------------

export type NoteTyping = {
  /** Where `[[` starts. */
  from: number
  /** The caret, or after a `]]` right behind it. */
  to: number
  /** What stands after `[[` up to the caret. */
  query: string
}

/** `[[` and what follows up to the caret, in the caret's text block; null elsewhere. */
export function noteTypingAt(state: EditorState): NoteTyping | null {
  const { selection } = state
  if (!selection.empty) return null
  const $at = selection.$from
  const block = $at.parent
  if (!block.isTextblock || block.type.spec.code) return null
  if ($at.marks().some((mark) => mark.type.name === 'code' || mark.type.name === 'link')) return null
  const before = block.textBetween(0, $at.parentOffset, '\n', '￼')
  const start = before.lastIndexOf('[[')
  if (start < 0) return null
  const query = before.slice(start + 2)
  if (query.length > 160 || /[\n￼]|\]\]|\[\[/.test(query)) return null
  const after = block.textBetween($at.parentOffset, Math.min(block.content.size, $at.parentOffset + 2), '\n', '￼')
  return { from: $at.start() + start, to: $at.pos + (after === ']]' ? 2 : 0), query }
}

export type NoteItem = { kind: 'note'; note: FoundNote } | { kind: 'heading'; note: FoundNote; heading: Heading | null }

type Found = { query: string; items: NoteItem[] }

type LinksState = {
  decorations: DecorationSet
  /** Targets drawn so far: a new answer from the server redraws. */
  drawn: number
  typing: NoteTyping | null
  index: number
  closedAt: number | null
  focused: boolean
  found: Found | null
  /** Heading renames of this window not yet told to the server. */
  moves: AnchorMove[]
}

type Meta = { index?: number; close?: boolean; focused?: boolean; found?: Found; redraw?: true; told?: true }

export const noteLinksKey = new PluginKey<LinksState>('noteLinks')

function own(tr: Transaction): boolean {
  return tr.docChanged && !tr.getMeta(ySyncPluginKey)
}

/** The texts of the headings with these anchors (the first of a name, as anchors count). */
function headingTexts(doc: PMNode): Map<string, string> {
  const out = new Map<string, string>()
  for (const heading of headingAnchors(doc)) if (!out.has(heading.anchor)) out.set(heading.anchor, heading.node.textContent.trim())
  return out
}

/** Joins renames: `a → b` then `b → c` is `a → c`; one back where it started is none. */
export function joinMoves(moves: AnchorMove[], next: AnchorMove[]): AnchorMove[] {
  const out = moves.map((move) => ({ ...move }))
  for (const move of next) {
    const chained = out.find((item) => item.to === move.from)
    if (chained) {
      chained.to = move.to
      chained.new_text = move.new_text
    } else out.push({ ...move })
  }
  return out.filter((move) => move.from !== move.to)
}

/** The suggestions for what is typed: notes whose title has it, newest first; after `Title#` that note's headings. */
async function find(query: string, self: string): Promise<NoteItem[]> {
  const hash = query.indexOf('#')
  if (hash < 0) {
    const { notes } = await noteLinksApi.find(query.trim(), MAX_NOTE_SUGGESTIONS)
    return notes.slice(0, MAX_NOTE_SUGGESTIONS).map((note) => ({ kind: 'note', note }))
  }
  const title = query.slice(0, hash).trim()
  const wanted = query.slice(hash + 1).trim().toLocaleLowerCase()
  const { notes } = await noteLinksApi.find(title, MAX_NOTE_SUGGESTIONS)
  const note = notes.find((item) => item.title.toLocaleLowerCase() === title.toLocaleLowerCase()) ?? notes[0]
  if (!note) return []
  const { headings } = note.id === self ? { headings: [] as Heading[] } : await noteLinksApi.headings(note.id)
  const items: NoteItem[] = headings
    .filter((heading) => !wanted || heading.text.toLocaleLowerCase().includes(wanted))
    .slice(0, MAX_NOTE_SUGGESTIONS)
    .map((heading) => ({ kind: 'heading', note, heading }))
  const whole: NoteItem = { kind: 'heading', note, heading: null }
  return wanted ? items : [whole, ...items].slice(0, MAX_NOTE_SUGGESTIONS)
}

/** The text a new link gets: the note's title, with the heading after `›`. */
export function linkText(title: string, heading?: string | null): string {
  return heading ? `${title} › ${heading}` : title
}

/** Puts the chosen note (or heading) in place of `[[…`, as a link with the title as its text and a blank after. */
export function completeNote(view: EditorView, typing: NoteTyping, item: NoteItem, t: T): void {
  const heading = item.kind === 'heading' ? item.heading : null
  const text = linkText(item.note.title || t('notes.untitled'), heading?.text)
  const link = view.state.schema.marks.link.create({ href: noteHref(origin(), item.note.id, heading?.anchor ?? null) })
  const next = view.state.doc.textBetween(typing.to, Math.min(typing.to + 1, view.state.doc.content.size), '\n', ' ')
  let tr = view.state.tr.replaceWith(typing.from, typing.to, view.state.schema.text(text, [link]))
  const end = typing.from + text.length
  if (next !== ' ') tr = tr.insert(end, view.state.schema.text(' '))
  tr = tr.setSelection(TextSelection.create(tr.doc, end + 1)).setStoredMarks([])
  view.dispatch(tr.scrollIntoView())
}

class Menu {
  private readonly box: HTMLDivElement
  private shown = ''

  constructor(
    private readonly view: EditorView,
    private readonly t: T,
  ) {
    this.box = document.createElement('div')
    this.box.className = 'nn-tag-menu nn-note-menu'
    this.box.setAttribute('role', 'listbox')
    this.box.setAttribute('aria-label', t('editor.noteLink.suggestions'))
    this.box.dataset.testid = 'note-suggestions'
    this.box.hidden = true
    document.body.append(this.box)
  }

  update(view: EditorView): void {
    const state = noteLinksKey.getState(view.state)
    const typing = state?.typing ?? null
    const open = typing && state?.focused && state.closedAt !== typing.from && state.found?.query === typing.query
    if (!typing || !open) {
      this.box.hidden = true
      this.shown = ''
      return
    }
    const items = state.found?.items ?? []
    const look = JSON.stringify([items.map((item) => item.note.id + (item.kind === 'heading' ? `#${item.heading?.anchor ?? ''}` : '')), state.index])
    if (look !== this.shown) {
      this.shown = look
      if (!items.length) {
        const empty = document.createElement('div')
        empty.className = 'nn-tag-option nn-note-empty'
        empty.textContent = this.t('editor.noteLink.noMatch')
        this.box.replaceChildren(empty)
      } else {
        this.box.replaceChildren(
          ...items.map((item, position) => {
            const option = document.createElement('div')
            option.className = 'nn-tag-option'
            option.setAttribute('role', 'option')
            option.setAttribute('aria-selected', String(position === state.index))
            option.dataset.testid = 'note-suggestion'
            const name = document.createElement('span')
            name.className = 'nn-tag-option-name'
            if (item.kind === 'heading') name.textContent = item.heading ? item.heading.text : this.t('editor.link.wholeNote', { title: item.note.title || this.t('notes.untitled') })
            else name.textContent = item.note.title || this.t('notes.untitled')
            option.append(name)
            const place = item.kind === 'note' ? placeOf(item.note, this.t('notes.inbox')) : item.heading ? item.note.title : null
            if (place) {
              const where = document.createElement('span')
              where.className = 'nn-tag-option-count'
              where.textContent = place
              option.append(where)
            }
            option.addEventListener('mousedown', (event) => {
              event.preventDefault()
              const now = noteLinksKey.getState(this.view.state)?.typing
              if (now) completeNote(this.view, now, item, this.t)
            })
            return option
          }),
        )
      }
    }
    this.box.hidden = false
    let at = { left: 8, bottom: 0 }
    try {
      at = view.coordsAtPos(typing.from)
    } catch {
      // Not laid out (a page without layout): the list stays where it was.
    }
    this.box.style.left = `${Math.max(8, Math.min(at.left, window.innerWidth - 288))}px`
    this.box.style.top = `${at.bottom + 4}px`
  }

  destroy(): void {
    this.box.remove()
  }
}

function linksPlugin(t: T, self: string): Plugin<LinksState> {
  let asking: ReturnType<typeof setTimeout> | null = null
  let telling: ReturnType<typeof setTimeout> | null = null
  return new Plugin<LinksState>({
    key: noteLinksKey,
    state: {
      init: (_config, state) => ({ decorations: decorate(state.doc, self, t), drawn: 0, typing: noteTypingAt(state), index: 0, closedAt: null, focused: true, found: null, moves: [] }),
      apply: (tr, old, before, after) => {
        const meta = tr.getMeta(noteLinksKey) as Meta | undefined
        const decorations = tr.docChanged || meta?.redraw ? decorate(after.doc, self, t) : old.decorations.map(tr.mapping, tr.doc)
        const typing = noteTypingAt(after)
        const sameTyping = typing !== null && old.typing !== null && typing.from === tr.mapping.map(old.typing.from)
        let index = sameTyping && typing.query === old.typing?.query ? old.index : 0
        if (meta?.index !== undefined) index = meta.index
        let closedAt = sameTyping && old.closedAt !== null ? typing.from : null
        if (meta?.close && typing) closedAt = typing.from
        const found = meta?.found ?? (typing ? old.found : null)
        // AC-6: renamed headings of this window; the links in other notes follow them through the server.
        let moves = meta?.told ? [] : old.moves
        if (own(tr) && !tr.getMeta(jumpsKey)) {
          const moved = renamed([tr], before, after)
          if (moved.size) {
            const was = headingTexts(before.doc)
            const now = headingTexts(after.doc)
            moves = joinMoves(moves, [...moved].map(([from, to]) => ({ from, to, old_text: was.get(from) ?? '', new_text: now.get(to) ?? '' })))
          }
        }
        return { decorations, drawn: old.drawn + (meta?.redraw ? 1 : 0), typing, index, closedAt, focused: meta?.focused ?? old.focused, found, moves }
      },
    },
    appendTransaction: (trs, _before, after) => {
      // EC-7: an address of a note of this server, pasted or typed, becomes a link to it.
      if (!trs.some((tr) => own(tr) && (tr.getMeta('paste') || tr.getMeta('uiEvent') === 'paste'))) return null
      const tr = after.tr
      after.doc.descendants((node, pos) => {
        if (!node.isText) return true
        for (const mark of node.marks) {
          if (mark.type.name !== 'link') continue
          const next = ownNoteAddress(mark.attrs.href)
          if (next) tr.addMark(pos, pos + node.nodeSize, mark.type.create({ ...mark.attrs, href: next }))
        }
        return false
      })
      return tr.docChanged ? tr : null
    },
    view: (view) => {
      const menu = new Menu(view, t)
      const want = () => wantTargets(noteLinksIn(view.state.doc).map((link) => link.note).filter((note) => note !== self))
      want()
      const stop = onTargets(() => {
        if (!view.isDestroyed) view.dispatch(view.state.tr.setMeta(noteLinksKey, { redraw: true } satisfies Meta))
      })
      let lastQuery: string | null = null
      return {
        update: (next, before) => {
          if (next.state.doc !== before.doc) want()
          menu.update(next)
          const state = noteLinksKey.getState(next.state)
          const typing = state?.typing
          if (typing && typing.query !== lastQuery && state?.closedAt !== typing.from) {
            lastQuery = typing.query
            const query = typing.query
            if (asking) clearTimeout(asking)
            asking = setTimeout(() => {
              find(query, self)
                .then((items) => {
                  if (!next.isDestroyed) next.dispatch(next.state.tr.setMeta(noteLinksKey, { found: { query, items } } satisfies Meta))
                })
                .catch(() => {})
            }, FIND_WAIT_MS)
          } else if (!typing) lastQuery = null
          if (state?.moves.length && next.editable && !telling) {
            telling = setTimeout(() => {
              telling = null
              if (next.isDestroyed) return
              const moves = noteLinksKey.getState(next.state)?.moves ?? []
              if (!moves.length) return
              next.dispatch(next.state.tr.setMeta(noteLinksKey, { told: true } satisfies Meta))
              noteLinksApi.anchorsMoved(self, moves).catch(() => {})
            }, MOVES_WAIT_MS)
          }
        },
        destroy: () => {
          stop()
          menu.destroy()
          if (asking) clearTimeout(asking)
          if (telling) clearTimeout(telling)
          // Renames not told yet go out now: the note closes.
          const moves = noteLinksKey.getState(view.state)?.moves ?? []
          if (moves.length && view.editable) noteLinksApi.anchorsMoved(self, moves).catch(() => {})
        },
      }
    },
    props: {
      decorations: (state) => noteLinksKey.getState(state)?.decorations,
      handleKeyDown: (view, event) => {
        const state = noteLinksKey.getState(view.state)
        const typing = state?.typing
        if (!state || !typing || !state.focused || state.closedAt === typing.from) return false
        if (state.found?.query !== typing.query) return false
        const items = state.found.items
        const move = (index: number) => {
          view.dispatch(view.state.tr.setMeta(noteLinksKey, { index } satisfies Meta))
          return true
        }
        if (event.key === 'Escape') {
          view.dispatch(view.state.tr.setMeta(noteLinksKey, { close: true } satisfies Meta))
          return true
        }
        if (!items.length) return false
        if (event.key === 'ArrowDown') return move((state.index + 1) % items.length)
        if (event.key === 'ArrowUp') return move(state.index <= 0 ? items.length - 1 : state.index - 1)
        if ((event.key === 'Enter' || event.key === 'Tab') && !event.shiftKey && items[state.index]) {
          completeNote(view, typing, items[state.index], t)
          return true
        }
        return false
      },
      handleDOMEvents: {
        focus: (view) => {
          view.dispatch(view.state.tr.setMeta(noteLinksKey, { focused: true } satisfies Meta))
          return false
        },
        blur: (view) => {
          view.dispatch(view.state.tr.setMeta(noteLinksKey, { focused: false } satisfies Meta))
          return false
        },
      },
    },
  })
}

/** The editor's extension for links to notes; `self` is the note it shows. */
export function noteLinks(t: T, self: string): AnyExtension {
  return Extension.create({
    name: 'noteLinks',
    // With the tags: Enter takes a suggestion while the list is open.
    priority: 1000,
    addProseMirrorPlugins() {
      return [linksPlugin(t, self)]
    },
  })
}

// --- Opening (AC-3) --------------------------------------------------------------------------------------------------

/** What a click on a link to a note does: null for any other link, false when it only puts the caret, true when it
 * opened (or said why not). `newTab`: the middle button. */
export function clickedNoteLink(view: EditorView, element: HTMLElement, href: string | null, withModifier: boolean, newTab: boolean, self: string): boolean | null {
  const found = noteLink(href)
  if (!found) return null
  if (view.editable && !withModifier && !newTab) return false
  if (found.note === self) {
    // EC-4: this note itself; with a heading a jump, without one to the start.
    if (found.anchor) jumpTo(view, found.anchor)
    else {
      view.dispatch(view.state.tr.setSelection(TextSelection.atStart(view.state.doc)))
      view.dom.firstElementChild?.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
    }
    return true
  }
  const target = targetOf(found.note)
  if (target && target.state !== 'ok') {
    showNotice(view, target.state === 'trash' ? 'trash' : target.state === 'gone' ? 'note-gone' : 'hidden')
    return true
  }
  if (newTab) openNote(found.note, { anchor: found.anchor }, true)
  else {
    let pos = view.state.selection.from
    try {
      pos = view.posAtDOM(element, 0)
    } catch {
      // The place of the selection does.
    }
    openNote(found.note, { anchor: found.anchor, away: { note: self, pos } })
  }
  return true
}
