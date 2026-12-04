/**
 * Links between notes in this window (NOTES-33):
 *
 * - what each linked note is now (`Target`), asked of the server in batches and again when notes changed here or the
 *   window comes back; the editors listen and redraw their links (AC-7);
 * - opening the target of a link in the tab on show (AC-3), with where it should arrive (a heading, the link that led
 *   here) and where "Zurück" leads (the note and place the link stood at). The editor of the target takes it when
 *   its text is there (`takeArrival`).
 */
import { ApiError } from '../api/client'
import { NOTES_CHANGED_EVENT } from '../notes/api'
import { goTo } from '../notes/context'
import { currentList, hrefIn } from '../notes/workspace'
import { onAccountChange } from '../state/account'
import { openNoteInNewTab, openPath } from '../tabs/open'
import { noteLinksApi, type Target } from './api'

const known = new Map<string, Target>()
const asked = new Set<string>()
const listeners = new Set<() => void>()
let waiting: Set<string> | null = null
let generation = 0

function tell(): void {
  for (const listener of listeners) listener()
}

/** Called whenever something about the targets changed. Returns the way to stop listening. */
export function onTargets(listener: () => void): () => void {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

/** What is known of a target; undefined while it is being asked. */
export function targetOf(note: string): Target | undefined {
  return known.get(note)
}

/** Asks the server about these notes, once each, gathered over a moment (one request for a whole note). */
export function wantTargets(notes: Iterable<string>): void {
  for (const note of notes) {
    if (known.has(note) || asked.has(note)) continue
    asked.add(note)
    if (!waiting) {
      waiting = new Set()
      setTimeout(flush, 30)
    }
    waiting.add(note)
  }
}

function flush(): void {
  const ids = [...(waiting ?? [])]
  waiting = null
  const mine = generation
  for (let start = 0; start < ids.length; start += 200) {
    const part = ids.slice(start, start + 200)
    noteLinksApi
      .targets(part)
      .then((answer) => {
        if (mine !== generation) return
        for (const id of part) known.set(id, answer.targets[id] ?? { state: 'gone' })
        tell()
      })
      .catch((error: unknown) => {
        // Asked again next time; a signed-out window has nothing to show anyway.
        for (const id of part) asked.delete(id)
        if (!(error instanceof ApiError)) throw error
      })
  }
}

/** Ask everything known again (notes changed here, the window is back): a target may be renamed, trashed, shared. */
export function refreshTargets(): void {
  const ids = [...known.keys()]
  known.clear()
  asked.clear()
  if (ids.length) wantTargets(ids)
}

/** Forget everything (another account). */
function forget(): void {
  generation += 1
  known.clear()
  asked.clear()
  waiting = null
  tell()
}

if (typeof window !== 'undefined') {
  window.addEventListener(NOTES_CHANGED_EVENT, refreshTargets)
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') refreshTargets()
  })
  onAccountChange(forget)
}

/** For the tests: start empty. */
export function resetTargets(targets: Record<string, Target> = {}): void {
  forget()
  for (const [id, target] of Object.entries(targets)) known.set(id, target)
  tell()
}

// --- Arriving at a note ----------------------------------------------------------------------------------------------

/** Where "Zurück" leads: the note and the place in it. */
export type Away = { note: string; pos: number }

export type Arrival = {
  /** The heading to jump to (AC-3). */
  anchor?: string | null
  /** Arrive at the first link to this note (a click on a note in "Verweise hierher", AC-5). */
  linkTo?: string
  /** Arrive at this place ("Zurück"). */
  pos?: number
  /** Where "Zurück" leads from there. */
  away?: Away
}

const arrivals = new Map<string, Arrival>()

/** The editor of `note` takes what the way here asked for, once. */
export function takeArrival(note: string): Arrival | undefined {
  const arrival = arrivals.get(note)
  arrivals.delete(note)
  return arrival
}

/** Opens `note` in the tab on show (the address follows), or in a new tab of nexnotes. */
export function openNote(note: string, arrival: Arrival = {}, inNewTab = false): void {
  arrivals.set(note, arrival)
  if (inNewTab) openNoteInNewTab(note)
  else openPath(hrefIn(currentList(), note))
}

/** Outside the tabs (a phone, a page without them) the note opens by its address. */
export function openNoteByAddress(note: string, arrival: Arrival = {}): void {
  arrivals.set(note, arrival)
  goTo(hrefIn(currentList(), note))
}
