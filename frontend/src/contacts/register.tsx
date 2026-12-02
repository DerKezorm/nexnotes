/**
 * Contacts from nexfolk in notes (NOTES-30) dock onto the editor: "Kontakt …" under "Einfügen" in the head of an
 * open note one may write (never locked), the contacts of the open note with their tooltip, and the contact cards
 * (`attachments/NodeView.tsx`). The connection is the module verbinden's card "nexfolk" under Settings › Connections.
 */
import { UserRound } from 'lucide-react'

import { INSERT_ITEMS, NOTE_HEAD_PARTS, type InsertItem } from '../editor/noteParts'
import { onAccountChange } from '../state/account'
import { ContactDialog } from './ContactDialog'
import { ContactsInNote } from './ContactHover'
import { forgetContacts } from './store'
import './contacts.css'

export const CONTACT_ITEM: InsertItem = {
  key: 'contact',
  label: (t) => t('contacts.insert'),
  icon: UserRound,
  offered: ({ head, sealed }) => Boolean(head?.can_write) && !sealed && !head?.locked && !head?.deleted_at,
  Dialog: ContactDialog,
}

if (!INSERT_ITEMS.includes(CONTACT_ITEM)) INSERT_ITEMS.push(CONTACT_ITEM)
if (!NOTE_HEAD_PARTS.includes(ContactsInNote)) NOTE_HEAD_PARTS.push(ContactsInNote)
// Another account in this tab sees other notes.
onAccountChange(() => forgetContacts())
