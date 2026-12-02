/**
 * Contacts from nexfolk in notes (NOTES-30) over the server (`backend/app/routers/contacts.py`).
 *
 * In the note a contact is a link to its contact address (`backend/app/notedoc/contacts.py`): the contact's page in the
 * nexfolk of whoever put it in, the reference nexnotes keeps for it in the fragment. No node of its own, so every
 * reader of format "nexnotes-doc 1" keeps it (the published iPhone app, a tab opened before).
 */
import { api } from '../api/client'

/** The fragment that marks a link as a contact, with its reference. */
const REFERENCE = /#nexnotes-contact=([A-Za-z0-9_-]{16,32})$/

/** The reference of a contact address, or null for any other link (only http and https). */
export function contactRef(href: string | null | undefined): string | null {
  const target = (href ?? '').trim()
  if (!/^https?:\/\//i.test(target)) return null
  return REFERENCE.exec(target)?.[1] ?? null
}

/** The contact's page in nexfolk without the reference: where an older reader's click leads as well. */
export function pageOf(href: string): string {
  return href.replace(/#.*$/, '')
}

export type ContactLine = { kind: string; value: string }

/** A card the search found. */
export type FoundCard = { id: string; name: string; company: string; phones: ContactLine[]; emails: ContactLine[]; photo: boolean }

/** A contact of a note as the server reads it: current from nexfolk (`live`) or as kept (`fallback`). */
export type NoteContact = {
  ref: string
  state: 'live' | 'fallback'
  reason: 'unreachable' | 'gone' | null
  name: string
  company: string
  phones: ContactLine[]
  emails: ContactLine[]
  photo: boolean
  /** The contact in nexfolk (only for members; guests never get one). */
  open: string | null
}

export type Inserted = { ref: string; href: string; name: string; image: string | null }

export const contactsApi = {
  status: () => api<{ connected: boolean }>('/api/contacts/status'),
  search: (q: string) => api<{ cards: FoundCard[]; more: boolean }>('/api/contacts/search', { query: { q } }),
  insert: (noteId: string, contact: string, card: boolean) =>
    api<Inserted>(`/api/notes/${encodeURIComponent(noteId)}/contacts`, { method: 'POST', body: { contact, card } }),
  /** After a paste: binds the contacts the account may see elsewhere to this note too (the server decides). */
  bind: (noteId: string, refs: string[]) =>
    api<{ bound: string[] }>(`/api/notes/${encodeURIComponent(noteId)}/contacts/bind`, { method: 'POST', body: { refs } }),
  resolve: (noteId: string, refs: string[]) =>
    api<{ contacts: NoteContact[] }>(`/api/notes/${encodeURIComponent(noteId)}/contacts`, { query: { ref: refs } }),
}

export const photoUrl = (noteId: string, ref: string) => `/api/notes/${encodeURIComponent(noteId)}/contacts/${ref}/photo`

/** Where Settings › Connections shows the card of nexfolk (module verbinden). */
export const CONNECTION_CARD = '/settings/connections#nexfolk'
