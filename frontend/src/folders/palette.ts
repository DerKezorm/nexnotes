/**
 * The twelve colors a folder can carry (NOTES-4 AC-10); its symbols are those of the kit's catalogue (ui 1.6.0,
 * `vendor/nexui`, lucide names). The server knows the same keys (`FOLDER_COLORS` in `backend/app/services/folders.py`); a test there reads this file and compares.
 */
import type { TFunction } from 'i18next'

import { hexOf, readableColor } from '../lib/color'
import type { ColorChoice } from '../vendor/nexui'

export type FolderColor = { key: string; hex: string }

export const FOLDER_COLORS: FolderColor[] = [
  { key: 'honey', hex: '#f2c14e' },
  { key: 'orange', hex: '#fb923c' },
  { key: 'red', hex: '#fb7185' },
  { key: 'berry', hex: '#e36fd8' },
  { key: 'violet', hex: '#a78bfa' },
  { key: 'blue', hex: '#60a5fa' },
  { key: 'sky', hex: '#38bdf8' },
  { key: 'teal', hex: '#2dd4bf' },
  { key: 'green', hex: '#4ade80' },
  { key: 'lime', hex: '#a3e635' },
  { key: 'gray', hex: '#9a9aa8' },
  { key: 'silver', hex: '#d4d4d8' },
]

const HEX = new Map(FOLDER_COLORS.map((color) => [color.key, color.hex]))

/** The color of a folder as CSS; a folder without one in the dimmed text color. */
export function colorOf(key: string): string {
  const own = key.startsWith('#') ? hexOf(key) : null
  if (own) return readableColor(own)
  return HEX.get(key) ?? 'var(--color-mist-500)'
}

/** The twelve as the fixed colors of the kit's `ColorField` and `SymbolColorDialog`, named in the page's language. */
export function colorChoices(t: TFunction): ColorChoice[] {
  return FOLDER_COLORS.map((color) => ({ value: color.key, fill: color.hex, label: t(`folders.colors.${color.key}`) }))
}

/** Where this browser keeps the own colors used last, per account (where `lib/devicePref` kept them before ui 1.6.0;
 *  0 before the account is known, as there). */
export function recentColorsKey(account: number | null): string {
  return `nexnotes.folder.colors.${account ?? 0}`
}
