/**
 * The server's side of links between notes (NOTES-33): finding a note to link, what a link's target is now, the
 * headings of another note, the notes that link here, and links that follow a renamed heading.
 */
import { api } from '../api/client'

export type FoundNote = { id: string; title: string; icon?: string | null; color?: string | null; folder_id: string | null; folder_name: string | null; folder_inbox?: boolean; updated_at: string }

/** The folder a found note stands in, as the lists name it (the inbox in the page's language). */
export function placeOf(note: FoundNote, inbox: string): string | null {
  return note.folder_inbox ? inbox : note.folder_name || null
}

/** What a link's target is for the account: there, in the trash, gone, or a note it may not see (no title then). */
export type Target =
  | { state: 'ok' | 'trash'; title: string; icon?: string | null; color?: string | null; locked?: boolean }
  | { state: 'gone' | 'hidden' }

export type Heading = { level: number; text: string; anchor: string }

export type Backlink = { id: string; title: string; icon?: string | null; color?: string | null; folder_id: string | null; updated_at: string }

export type AnchorMove = { from: string; to: string; old_text: string; new_text: string }

export const noteLinksApi = {
  find: (q: string, limit = 20) => api<{ notes: FoundNote[] }>('/api/note-links/find', { query: { q, limit } }),
  targets: (ids: string[]) => api<{ targets: Record<string, Target> }>('/api/note-links/targets', { query: { ids: ids.join(',') } }),
  headings: (note: string) => api<{ headings: Heading[] }>(`/api/notes/${encodeURIComponent(note)}/headings`),
  backlinks: (note: string) => api<{ notes: Backlink[]; more: number }>(`/api/notes/${encodeURIComponent(note)}/backlinks`),
  anchorsMoved: (note: string, moves: AnchorMove[]) =>
    api<{ changed: number }>(`/api/notes/${encodeURIComponent(note)}/anchors-moved`, { method: 'POST', body: { moves } }),
}
