import type { Folder } from './api'
import { SymbolMark } from '../vendor/nexui'
import { colorOf } from './palette'

/** A folder's look: its symbol in its color; without a symbol of its own the folder symbol, so every folder reads as
 *  one (NOTES-4 AC-10, review of 21.11.2026). A smart folder shows its look the same way, with the funnel as the
 *  symbol it falls back to (`fallback`). Drawn by the kit (ui 1.6.0). */
export function FolderMark({ folder, size = 14, fallback = DEFAULT_SYMBOL }: { folder: Pick<Folder, 'icon' | 'color'>; size?: number; fallback?: string }) {
  return <SymbolMark name={folder.icon} color={colorOf(folder.color)} size={size} fallback={fallback} />
}

/** What a folder without a symbol of its own shows. */
export const DEFAULT_SYMBOL = 'folder'
