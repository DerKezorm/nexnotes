/**
 * Boards from nexcanvas in notes ("Einfügen › Board", module verbinden 0.4.0) over the server
 * (`backend/app/routers/boards.py`).
 *
 * In the note a board is a link card to its board address (`backend/app/notedoc/boards.py`): the board in the nexcanvas
 * of whoever put it in, the moment of its picture in the fragment. No node of its own, so every reader of format
 * "nexnotes-doc 1" keeps it (the published iPhone app shows a link card that opens the board).
 */
import { api } from '../api/client'

/** The board address: `<nexcanvas>/b/<id>#nexnotes-board=<milliseconds>`. */
const BOARD = /^(https?:\/\/[^#\s]+?)\/b\/([A-Za-z0-9_-]{1,64})#nexnotes-board=(\d{1,15})$/i

export type BoardAddress = { base: string; board: string; at: number }

/** The parts of a board address, or null for any other link. */
export function boardOf(href: string | null | undefined): BoardAddress | null {
  const found = BOARD.exec((href ?? '').trim())
  return found ? { base: found[1], board: found[2], at: Number(found[3]) } : null
}

/** The board in nexcanvas without the fragment: where a click leads. */
export function boardPage(href: string): string {
  return href.replace(/#.*$/, '')
}

export type BoardSpace = { name: string; symbol: string; color: string }

/** A board the search found. */
export type FoundBoard = { id: string; title: string; space: BoardSpace | null; updated: string | null; open: string | null }

/** The attributes of the link card the server answers with (`linkPreview`). */
export type BoardCardAttrs = { href: string; title: string | null; site: string; description: string | null; image: string | null }

export const boardsApi = {
  status: () => api<{ connected: boolean }>('/api/canvas/status'),
  search: (q: string) => api<{ boards: FoundBoard[]; more: boolean }>('/api/canvas/boards', { query: { q } }),
  /** The board's picture as an SVG in the page's look (`dark` or `light`). */
  picture: (board: string, look: 'dark' | 'light') => api<{ svg: string }>(`/api/canvas/boards/${encodeURIComponent(board)}/picture`, { query: { look } }),
  /** A board into the note (or, with `href`, a new picture of the card with that address: "Auffrischen"). */
  put: (noteId: string, board: string, picture: string | null, href?: string) =>
    api<BoardCardAttrs>(`/api/notes/${encodeURIComponent(noteId)}/boards`, { method: 'POST', body: { board, picture, href: href ?? null } }),
}

/** Where Settings › Connections shows the card of nexcanvas (module verbinden). */
export const CONNECTION_CARD = '/settings/connections#nexcanvas'
