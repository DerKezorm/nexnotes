/**
 * Contacts from nexfolk in notes (NOTES-30) dock onto the editor: the tool "Kontakt" beside "Link" in the toolbar
 * (Ctrl/⌘+Alt+P) of a note one may write (never locked, never in the trash), the contacts of the open note with their tooltip, and the contact cards
 * (`attachments/NodeView.tsx`). The connection is the module verbinden's card "nexfolk" under Settings › Connections.
 */
import { UserRound } from 'lucide-react'

import { INSERT_TOOLS, NOTE_HEAD_PARTS, type InsertTool } from '../editor/noteParts'
import { onAccountChange } from '../state/account'
import { ContactDialog } from './ContactDialog'
import { ContactsInNote } from './ContactHover'
import { forgetContacts } from './store'
import './contacts.css'

export const CONTACT_TOOL: InsertTool = {
  key: 'contact',
  label: (t) => t('contacts.insert'),
  icon: UserRound,
  // Beside the link's Ctrl/⌘+Alt+K and the table's Ctrl/⌘+Alt+T: P for person.
  keys: 'Mod-Alt-p',
  offered: ({ head, sealed }) => Boolean(head?.can_write) && !sealed && !head?.locked && !head?.deleted_at,
  Dialog: ContactDialog,
}

if (!INSERT_TOOLS.includes(CONTACT_TOOL)) INSERT_TOOLS.push(CONTACT_TOOL)
if (!NOTE_HEAD_PARTS.includes(ContactsInNote)) NOTE_HEAD_PARTS.push(ContactsInNote)
// Another account in this tab sees other notes.
onAccountChange(() => forgetContacts())
