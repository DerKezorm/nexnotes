/**
 * Photos and videos from Immich into a note (NOTES-31): each chosen one becomes a block at the cursor at once, as a
 * dropped file does (`attachments/editing.ts`), and waits in the same line of uploads (`attachments/uploads.ts`, at
 * most three at a time). Its "upload" is the server fetching the original from Immich and keeping it the way of
 * `POST /api/attachments` (`POST /api/immich/assets/{id}/take` with the note and the block's id). What is larger than
 * the operator allows, or anything while the storage is full, never becomes a block: the note says so, as for a file.
 */
import type { Editor } from '@tiptap/core'

import { ApiError, tabId } from '../api/client'
import { newAttachmentId, type AttachmentInfo, type Sending } from '../attachments/api'
import { MB, refuse } from '../attachments/editing'
import { loadLimits } from '../attachments/info'
import { enqueue, type Sender } from '../attachments/uploads'
import { IMMICH_BASE, type ImmichAsset, type ImmichForm } from '../vendor/neximmich'

/** How a file from Immich "uploads": the server fetches it; `cancel` stops waiting for it. */
export function immichSender(asset: string, form: ImmichForm): Sender {
  return (noteId, id): Sending => {
    const stop = new AbortController()
    const done = fetch(`${IMMICH_BASE}/assets/${encodeURIComponent(asset)}/take`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-Nexnotes-Client': tabId() },
      body: JSON.stringify({ form, target: { note_id: noteId, id } }),
      signal: stop.signal,
    }).then(
      async (response) => {
        const data = (await response.json().catch(() => null)) as { detail?: Record<string, unknown> } | AttachmentInfo | null
        if (response.ok) return data as AttachmentInfo
        const { code, message: _message, ...values } = ((data as { detail?: Record<string, unknown> } | null)?.detail ?? {}) as { code?: string; message?: string }
        throw new ApiError(response.status, typeof code === 'string' ? code : 'internal_error', values)
      },
      (failure: unknown) => {
        throw new ApiError(0, failure instanceof DOMException && failure.name === 'AbortError' ? 'cancelled' : 'network')
      },
    )
    return { done, cancel: () => stop.abort() }
  }
}

/** The chosen photos and videos as blocks at `at` (the selection without it), each in line; returns the ids. */
export async function attachFromImmich(editor: Editor, noteId: string, assets: ImmichAsset[], form: ImmichForm, at?: number): Promise<string[]> {
  if (!assets.length || !editor.isEditable || editor.isDestroyed) return []
  const limits = await loadLimits()
  const accepted: ImmichAsset[] = []
  for (const asset of assets) {
    const size = asset.size ?? 0
    if (limits && form === 'original' && size > limits.max_mb * MB) refuse(noteId, { name: asset.name, size, reason: 'too_large', maxMb: limits.max_mb })
    else if (limits?.full) refuse(noteId, { name: asset.name, size, reason: 'full', used: limits.used, limit: limits.limit })
    else accepted.push(asset)
  }
  if (!accepted.length || editor.isDestroyed) return []
  const blocks = accepted.map((asset) => ({ asset, id: newAttachmentId(), type: asset.kind === 'image' ? 'image' : 'attachment' }))
  const size = editor.state.doc.content.size
  const where = Math.max(0, Math.min(at ?? editor.state.selection.to, size))
  editor
    .chain()
    .insertContentAt(
      where,
      blocks.map((block) => ({ type: block.type, attrs: { id: block.id, name: block.asset.name || null } })),
    )
    .run()
  for (const block of blocks) {
    enqueue(noteId, block.id, new Blob([]), block.asset.name || 'Immich', { sender: immichSender(block.asset.id, form), source: 'immich', size: block.asset.size ?? 0 })
  }
  return blocks.map((block) => block.id)
}
