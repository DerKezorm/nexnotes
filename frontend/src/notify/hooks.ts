/**
 * What an open note does for the notifications (NOTES-14): it tells the server it is in view, so this browser gets no
 * notification about it (AC-9), and it opens at the line a notification named (AC-5).
 */
import { Extension } from '@tiptap/core'
import type { Node as ProseNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, TextSelection } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import type { Editor } from '@tiptap/react'
import { useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'

import { notifyApi } from './api'
import './notify.css'
import { browserSubscribed } from './browser'

/** How often an open note in view says so again; the server's word holds 75 s. */
export const VIEWING_EVERY_MS = 30_000

/** While the note is open and the page in view, the server hears it every half minute; hidden or closed, it hears
 * "none". Only in a browser signed up for notifications: the others have nothing to hold back. */
export function useViewing(noteId: string, active = true): void {
  useEffect(() => {
    if (!active) return
    let stopped = false
    let timer: ReturnType<typeof setInterval> | null = null
    let said = false
    const say = () => {
      if (stopped) return
      const shown = document.visibilityState !== 'hidden'
      if (!shown && !said) return
      said = shown
      notifyApi.viewing(shown ? noteId : null).catch(() => {})
    }
    void browserSubscribed().then((yes) => {
      if (!yes || stopped) return
      say()
      timer = setInterval(say, VIEWING_EVERY_MS)
      document.addEventListener('visibilitychange', say)
    })
    return () => {
      stopped = true
      if (timer) clearInterval(timer)
      document.removeEventListener('visibilitychange', say)
      if (said) notifyApi.viewing(null).catch(() => {})
    }
  }, [noteId, active])
}

/** The position of the text block number `index` (in the order of the text), or null. The server counts the same
 * blocks (`TEXT_BLOCKS` in `backend/app/services/notify.py`). */
export function textBlockAt(editor: Editor, index: number): number | null {
  return textBlockIn(editor.state.doc, index)
}

function textBlockIn(doc: ProseNode, index: number): number | null {
  let seen = 0
  let found: number | null = null
  doc.descendants((node, pos) => {
    if (found !== null) return false
    if (node.isTextblock) {
      if (seen === index) {
        found = pos + 1 + node.content.size
        return false
      }
      seen += 1
      return false
    }
    return true
  })
  return found
}

/** How long the line a notification named stays marked. */
export const CHANGE_MARK_MS = 4000

/** The mark on that line: a decoration of the editor, not a class set on its element. ProseMirror draws a block again
 * when something changes its element from outside, and a class set by hand went with the old element at once. The
 * line's number is kept too: when the whole text is drawn anew (y-prosemirror does so whenever the editor's plugins
 * change, as when nextasks' marks come in), the decoration does not survive the mapping and is put on that line again. */
export const changeFoundKey = new PluginKey<ChangeFoundState>('noteChangeFound')

type ChangeFoundState = { index: number | null; set: DecorationSet }
type ChangeMeta = { index: number } | null

/** The block of text number `index` as a range of the document, or null. */
function blockRange(doc: ProseNode, index: number): { from: number; to: number } | null {
  const pos = textBlockIn(doc, index)
  if (pos === null) return null
  const block = doc.resolve(pos)
  const from = block.before()
  return { from, to: from + block.parent.nodeSize }
}

function markLine(doc: ProseNode, index: number): DecorationSet {
  const range = blockRange(doc, index)
  return range ? DecorationSet.create(doc, [Decoration.node(range.from, range.to, { class: 'nn-change-found' })]) : DecorationSet.empty
}

const NONE: ChangeFoundState = { index: null, set: DecorationSet.empty }

export const ChangeFound = Extension.create({
  name: 'changeFound',
  addProseMirrorPlugins() {
    return [
      new Plugin<ChangeFoundState>({
        key: changeFoundKey,
        state: {
          init: () => NONE,
          apply: (tr, old) => {
            const meta = tr.getMeta(changeFoundKey) as ChangeMeta | undefined
            if (meta === null) return NONE
            if (meta) return { index: meta.index, set: markLine(tr.doc, meta.index) }
            if (old.index === null) return old
            const set = old.set.map(tr.mapping, tr.doc)
            // Typing keeps the mark on its line; a text drawn anew as a whole loses it, so it is put back by number.
            if (set.find().length || !tr.docChanged) return { index: old.index, set }
            return { index: old.index, set: markLine(tr.doc, old.index) }
          },
        },
        props: { decorations: (state) => changeFoundKey.getState(state)?.set },
      }),
    ]
  },
})

/** `?change=<n>` in the address (a tapped notification): the cursor goes to the end of that line, which comes into
 * view marked for a few seconds, once the note is there. The editor needs `ChangeFound` among its extensions. */
export function useJumpToChange(editor: Editor | null, ready: boolean): void {
  const [params] = useSearchParams()
  const wanted = params.get('change')
  useEffect(() => {
    if (!editor || !ready || wanted === null || !/^\d{1,6}$/.test(wanted)) return
    const index = Number(wanted)
    const pos = textBlockAt(editor, index)
    if (pos === null) return
    const from = editor.state.doc.resolve(pos).before()
    editor.view.dispatch(
      editor.state.tr.setSelection(TextSelection.create(editor.state.doc, pos)).setMeta(changeFoundKey, { index } satisfies ChangeMeta).scrollIntoView(),
    )
    const element = editor.view.nodeDOM(from)
    if (element instanceof HTMLElement) element.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
    const unmark = () => {
      if (!editor.isDestroyed && changeFoundKey.getState(editor.state)?.index != null)
        editor.view.dispatch(editor.state.tr.setMeta(changeFoundKey, null))
    }
    const timer = setTimeout(unmark, CHANGE_MARK_MS)
    return () => {
      clearTimeout(timer)
      unmark()
    }
  }, [editor, ready, wanted])
}
