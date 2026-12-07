/**
 * Designs from nexdesign in notes ("Einfügen › Design", module verbinden 0.5.0, DESIGN-23) over the server
 * (`backend/app/routers/nexdesign_designs.py`).
 *
 * In the note a design is a link card to its design address (`backend/app/notedoc/designs.py`): the design in the
 * nexdesign of whoever put it in, the moment of its picture in the fragment. No node of its own, so every reader of
 * format "nexnotes-doc 1" keeps it (the iPhone app shows a link card that opens the design).
 */
import { api } from '../api/client'

/** The design address: `<nexdesign>/design/<id>#nexnotes-design=<milliseconds>`. */
const DESIGN = /^(https?:\/\/[^#\s]+?)\/design\/([A-Za-z0-9_-]{1,64})#nexnotes-design=(\d{1,15})$/i

export type DesignAddress = { base: string; design: string; at: number }

/** The parts of a design address, or null for any other link. */
export function designOf(href: string | null | undefined): DesignAddress | null {
  const found = DESIGN.exec((href ?? '').trim())
  return found ? { base: found[1], design: found[2], at: Number(found[3]) } : null
}

/** The design in nexdesign without the fragment: where a click leads. */
export function designPage(href: string): string {
  return href.replace(/#.*$/, '')
}

/** A design the search found. */
export type FoundDesign = { id: string; name: string; updated: string | null; open: string | null }

/** The attributes of the link card the server answers with (`linkPreview`). */
export type DesignCardAttrs = { href: string; title: string | null; site: string; description: string | null; image: string | null }

export const designsApi = {
  status: () => api<{ connected: boolean }>('/api/nexdesign/status'),
  search: (q: string) => api<{ designs: FoundDesign[]; more: boolean }>('/api/nexdesign/designs', { query: { q } }),
  /** A small picture of the design's first page, for the dialog. */
  thumb: (design: string) => `/api/nexdesign/designs/${encodeURIComponent(design)}/thumb`,
  /** A design into the note (or, with `href`, a new picture of the card with that address: "Auffrischen"). */
  put: (noteId: string, design: string, href?: string) =>
    api<DesignCardAttrs>(`/api/notes/${encodeURIComponent(noteId)}/designs`, { method: 'POST', body: { design, href: href ?? null } }),
}

/** Where Settings › Connections shows the card of nexdesign (module verbinden). */
export const CONNECTION_CARD = '/settings/connections#nexdesign'
