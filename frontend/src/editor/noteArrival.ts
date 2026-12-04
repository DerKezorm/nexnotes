/**
 * A note reached by a link from another note (NOTES-33 AC-3), by a note in "Verweise hierher" (AC-5) or by "Zurück":
 * once its text is there, the editor goes where the way here asked, and "Zurück" leads to where the link stood.
 */
import type { Editor } from '@tiptap/core'
import { TextSelection } from '@tiptap/pm/state'
import { useEffect } from 'react'

import { takeArrival } from '../notelinks/store'
import { jumpTo, setAway } from './jumps'
import { noteLinksIn } from './notelinks'

function toMiddle(editor: Editor, pos: number): void {
  const { view } = editor
  const at = Math.max(0, Math.min(pos, view.state.doc.content.size))
  if (view.editable) {
    view.dispatch(view.state.tr.setSelection(TextSelection.near(view.state.doc.resolve(at))))
    view.focus()
  }
  const $at = view.state.doc.resolve(at)
  const element = view.nodeDOM($at.depth >= 1 ? $at.before(1) : at)
  if (element instanceof HTMLElement) element.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
}

/** Takes the arrival for `note` once the editor is `ready` (its text synced). */
export function arrive(editor: Editor, note: string): void {
  const arrival = takeArrival(note)
  if (!arrival) return
  if (arrival.anchor) jumpTo(editor.view, arrival.anchor, false)
  else if (arrival.linkTo) {
    const link = noteLinksIn(editor.state.doc).find((item) => item.note === arrival.linkTo)
    if (link) toMiddle(editor, link.from)
  } else if (arrival.pos !== undefined) toMiddle(editor, arrival.pos)
  if (arrival.away) setAway(editor.view, arrival.away)
}

export function useNoteArrival(editor: Editor | null, note: string, ready: boolean): void {
  useEffect(() => {
    if (!editor || !ready || editor.isDestroyed) return
    // After the text is drawn: the places come from it.
    const frame = requestAnimationFrame(() => {
      if (!editor.isDestroyed) arrive(editor, note)
    })
    return () => cancelAnimationFrame(frame)
  }, [editor, note, ready])
}
