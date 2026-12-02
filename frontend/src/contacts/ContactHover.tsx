/**
 * The contacts in an open note (NOTES-30 AC-2, AC-4): asks the server once for every contact the note names (and
 * again when the text names a new one); after a paste with contacts in it, asks the server to bind them to this note
 * (they show here too when the member may see them in another note, EC-2), shows the details of a name in a tooltip when the pointer rests on it or the
 * caret stands in it, and lets a click open the contact in nexfolk where a click opens links: in a note one only reads,
 * and with Ctrl or ⌘ while writing (as every link). Never in a note open locked: its text goes nowhere.
 */
import type { Editor } from '@tiptap/core'
import type { Slice } from '@tiptap/pm/model'
import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

import { openLink } from '../attachments/open'
import type { NoteHeadPartProps } from '../editor/noteParts'
import { contactRef, contactsApi, photoUrl } from './api'
import { ContactDetails } from './ContactDetails'
import { contactTarget, refsOf } from './editing'
import { refreshContacts, useNoteContact, wantContacts } from './store'

const SELECTOR = 'a[href*="#nexnotes-contact="]'
/** How long the pointer rests before the tooltip shows, and how long it stays after the pointer left. */
const SHOW_MS = 250
const HIDE_MS = 250

type Shown = { href: string; name: string; box: { left: number; top: number; bottom: number } }

function anchorOf(target: EventTarget | null): HTMLAnchorElement | null {
  return target instanceof Element ? (target.closest(SELECTOR) as HTMLAnchorElement | null) : null
}

export function ContactsInNote({ noteId, editor, sealed }: NoteHeadPartProps) {
  const [shown, setShown] = useState<Shown | null>(null)

  useEffect(() => {
    if (sealed || editor.isDestroyed) return
    const ask = () => {
      if (!editor.isDestroyed) wantContacts(noteId, refsOf(editor.state.doc))
    }
    ask()
    editor.on('update', ask)
    // A contact pasted (from another note, a copy of this one): the server binds what the member may see elsewhere.
    const pasted = ({ slice }: { slice: Slice }) => {
      const refs = refsOf(slice.content)
      if (!refs.length || !editor.isEditable) return
      contactsApi.bind(noteId, refs).then(
        (answer) => {
          if (answer.bound.length) refreshContacts(noteId, answer.bound)
        },
        () => undefined,
      )
    }
    editor.on('paste', pasted)
    return () => {
      editor.off('update', ask)
      editor.off('paste', pasted)
    }
  }, [noteId, editor, sealed])

  useEffect(() => {
    if (sealed || editor.isDestroyed) return
    const root = editor.view.dom as HTMLElement
    let showTimer: ReturnType<typeof setTimeout> | undefined
    let hideTimer: ReturnType<typeof setTimeout> | undefined
    const show = (anchor: HTMLAnchorElement) => {
      clearTimeout(hideTimer)
      clearTimeout(showTimer)
      showTimer = setTimeout(() => {
        const box = anchor.getBoundingClientRect()
        setShown({ href: anchor.getAttribute('href') ?? '', name: anchor.textContent ?? '', box: { left: box.left, top: box.top, bottom: box.bottom } })
      }, SHOW_MS)
    }
    const hide = () => {
      clearTimeout(showTimer)
      hideTimer = setTimeout(() => setShown(null), HIDE_MS)
    }
    const over = (event: MouseEvent) => {
      const anchor = anchorOf(event.target)
      if (anchor) show(anchor)
    }
    const out = (event: MouseEvent) => {
      if (anchorOf(event.target) && !anchorOf(event.relatedTarget)) hide()
    }
    const click = (event: MouseEvent) => {
      const anchor = anchorOf(event.target)
      if (!anchor || (editor.isEditable && !(event.ctrlKey || event.metaKey))) return
      event.preventDefault()
      event.stopPropagation()
      openLink(contactTarget(noteId, anchor.getAttribute('href') ?? ''))
    }
    const caret = () => {
      const { from, empty } = editor.state.selection
      if (!empty) return
      const at = editor.view.domAtPos(from).node
      const anchor = anchorOf(at instanceof Element ? at : at.parentElement)
      if (anchor && editor.isFocused) show(anchor)
    }
    // The tooltip stays while the pointer is on it (to click a number or an address).
    const keep = () => clearTimeout(hideTimer)
    window.addEventListener('nexnotes:contact-pop-enter', keep)
    window.addEventListener('nexnotes:contact-pop-leave', hide)
    root.addEventListener('mouseover', over)
    root.addEventListener('mouseout', out)
    root.addEventListener('click', click, true)
    editor.on('selectionUpdate', caret)
    return () => {
      clearTimeout(showTimer)
      clearTimeout(hideTimer)
      window.removeEventListener('nexnotes:contact-pop-enter', keep)
      window.removeEventListener('nexnotes:contact-pop-leave', hide)
      root.removeEventListener('mouseover', over)
      root.removeEventListener('mouseout', out)
      root.removeEventListener('click', click, true)
      editor.off('selectionUpdate', caret)
    }
  }, [noteId, editor, sealed])

  if (!shown || sealed) return null
  return createPortal(<ContactPop noteId={noteId} shown={shown} onClose={() => setShown(null)} editor={editor} />, document.body)
}

function ContactPop({ noteId, shown, onClose, editor }: { noteId: string; shown: Shown; onClose: () => void; editor: Editor }) {
  const ref = contactRef(shown.href)
  const contact = useNoteContact(noteId, ref)
  useEffect(() => {
    const away = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', away)
    return () => window.removeEventListener('keydown', away)
  }, [onClose])
  const below = shown.box.bottom + 6
  const style = { left: Math.max(8, Math.min(shown.box.left, window.innerWidth - 328)), top: below + 220 > window.innerHeight ? undefined : below, bottom: below + 220 > window.innerHeight ? window.innerHeight - shown.box.top + 6 : undefined }
  return (
    <div
      role="tooltip"
      className="fixed z-50 w-[320px] max-w-[calc(100vw-16px)] rounded-[12px] border border-ink-700 bg-ink-900 px-3.5 py-3 shadow-xl"
      style={style}
      data-testid="contact-pop"
      onMouseEnter={() => window.dispatchEvent(new Event('nexnotes:contact-pop-enter'))}
      onMouseLeave={() => window.dispatchEvent(new Event('nexnotes:contact-pop-leave'))}
    >
      <ContactDetails
        contact={contact}
        name={shown.name}
        picture={contact?.photo && ref ? photoUrl(noteId, ref) : null}
        onOpen={(url) => {
          openLink(url)
          if (!editor.isDestroyed) onClose()
        }}
      />
    </div>
  )
}
