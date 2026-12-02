/**
 * The symbol of a note before its title (NOTES-3 AC-18): in the note's color (NOTES-6 AC-8) when it has one, else in
 * the color of the text around it. Nothing for a note without a symbol or with one the catalogue does not know. Drawn
 * by the kit (ui 1.6.0).
 */
import { colorOf } from '../folders/palette'
import { SymbolMark, isSymbol } from '../vendor/nexui'

export function NoteIcon({ icon, color, size = 15, className = '' }: { icon?: string | null; color?: string | null; size?: number; className?: string }) {
  if (!isSymbol(icon)) return null
  return (
    <span aria-hidden className={'inline-flex shrink-0 ' + className} data-testid="note-icon" data-icon={icon}>
      <SymbolMark name={icon} color={color ? colorOf(color) : undefined} size={size} />
    </span>
  )
}
