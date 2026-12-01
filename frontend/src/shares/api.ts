/**
 * Sharing over the server (`backend/app/routers/shares.py`, NOTES-13). The dialog "Teilen" is the module teilen's
 * (`ShareDialog.tsx`, its own calls under `/api/sharing`); here what stays nexnotes' own: "Mit mir geteilt", shared
 * folders, the question before moving, and the read links in "Mein Konto".
 */
import { api } from '../api/client'

/** The levels of the module teilen (`write` was `edit`'s name up to 1.2.1). */
export type Level = 'read' | 'edit'
export type ShareKind = 'note' | 'folder'

export type ReadLink = {
  id: number
  note_id: string
  /** The last day; null for a link that holds until it is revoked. */
  expires_on: string | null
  expires_at: string | null
  created_at: string
  expired: boolean
  title?: string
  /** Its address, for a link made since 1.3.0 (one of before kept only its hash). */
  path?: string
  note_gone?: boolean
}

export type WithMeItem = {
  kind: ShareKind
  id: string
  title: string
  level: Level
  updated_at: string | null
  icon: string
  color: string
  /** A folder: how many notes are in it and below. */
  notes?: number
}

export type WithMeGroup = { owner: { id: number; name: string; avatar: string | null }; items: WithMeItem[] }
export type ShareNotice = { id: number; reason: 'ended' | 'owner_gone'; kind: ShareKind; title: string; owner: string; at: string }
export type WithMe = { groups: WithMeGroup[]; count: number; notices: ShareNotice[] }

export type SharedFolder = {
  id: string
  name: string
  icon: string
  color: string
  level: Level
  owner: { id: number; name: string }
  folders: { id: string; name: string; icon: string; color: string }[]
}

const enc = encodeURIComponent

export const sharesApi = {
  withMe: () => api<WithMe>('/api/shares/with-me'),
  leave: (kind: ShareKind, id: string) => api<void>(`/api/shares/with-me/${kind}/${enc(id)}`, { method: 'DELETE' }),
  dropNotice: (id: number) => api<void>(`/api/shares/notices/${id}`, { method: 'DELETE' }),
  folder: (id: string) => api<SharedFolder>(`/api/shared-folders/${enc(id)}`),
  moveCheck: (noteIds: string[], targetId: string | null) =>
    api<{ notes: { id: string; title: string; people: string[] }[] }>('/api/shares/move-check', { method: 'POST', body: { note_ids: noteIds, target_id: targetId } }),
  links: () => api<ReadLink[]>('/api/read-links'),
  revokeLink: (id: number) => api<void>(`/api/read-links/${id}`, { method: 'DELETE' }),
}

/** Sent on `window` when shares changed (the sidebar's count, "Mit mir geteilt"). */
export const SHARES_CHANGED_EVENT = 'nexnotes:shares-changed'

export function sharesChanged(): void {
  window.dispatchEvent(new Event(SHARES_CHANGED_EVENT))
}
