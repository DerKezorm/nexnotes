/** What contacts from nexfolk do in the editor (NOTES-30): put a name or a card at the caret, find the contacts a
 * document names, where a click leads, the target of a number. */
import type { Editor } from '@tiptap/core'
import type { Fragment, Node as PMNode } from '@tiptap/pm/model'

import { contactRef, pageOf, type Inserted } from './api'
import { contactOf } from './store'

/** A number as the target of a `tel:` link: digits, `+`, `*` and `#` only. */
export function telHref(value: string): string {
  return 'tel:' + value.replace(/[^0-9+*#]/g, '')
}

/** The name at the caret as a link to its contact address, a space after it (typing goes on outside the link). */
export function insertName(editor: Editor, done: Inserted): void {
  editor
    .chain()
    .focus()
    .insertContent([
      { type: 'text', text: done.name || '?', marks: [{ type: 'link', attrs: { href: done.href } }] },
      { type: 'text', text: ' ' },
    ])
    .run()
}

/** The card at the caret: a link card to the contact address, with the name and the picture the note keeps. */
export function insertCard(editor: Editor, done: Inserted): void {
  editor
    .chain()
    .focus()
    .insertContent({ type: 'linkPreview', attrs: { href: done.href, title: done.name || null, site: 'nexfolk', description: null, image: done.image } })
    .run()
}

/** The references of the contacts a document (or a pasted piece of one) names, as names and as cards. */
export function refsOf(doc: PMNode | Fragment): string[] {
  const found = new Set<string>()
  doc.descendants((node) => {
    if (node.type.name === 'linkPreview') {
      const ref = contactRef(node.attrs.href as string | null)
      if (ref) found.add(ref)
      return false
    }
    for (const mark of node.marks) {
      if (mark.type.name !== 'link') continue
      const ref = contactRef(mark.attrs.href as string | null)
      if (ref) found.add(ref)
    }
    return true
  })
  return [...found]
}

/** Where a click on a contact leads: the contact in nexfolk as the server names it, else the page the link names. */
export function contactTarget(noteId: string, href: string): string {
  const ref = contactRef(href)
  const known = ref ? contactOf(noteId, ref) : null
  return known?.open ?? pageOf(href)
}
