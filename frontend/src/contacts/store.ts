/**
 * The contacts of the open notes as the server reads them (NOTES-30 AC-4, EC-8): asked once for all references a note
 * names (a short pause gathers them), kept a minute like the server keeps nexfolk's answers, then asked again.
 */
import { useEffect, useSyncExternalStore } from 'react'

import { contactsApi, type NoteContact } from './api'

/** How long an answer counts, in milliseconds (the server keeps nexfolk's answers as long). */
const FRESH_MS = 60_000
/** References one question names at most. */
const BATCH = 100

type Entry = { at: number; found: NoteContact | null }

const known = new Map<string, Entry>()
const asking = new Map<string, Set<string>>()
const waiting = new Map<string, Set<string>>()
const listeners = new Set<() => void>()
let version = 0

const key = (noteId: string, ref: string) => `${noteId}\u0000${ref}`

function changed(): void {
  version++
  for (const listener of listeners) listener()
}

/** The note's contact under `ref`: what the server said, `null` when it knows none, `undefined` while unknown. */
export function contactOf(noteId: string, ref: string): NoteContact | null | undefined {
  return known.get(key(noteId, ref))?.found
}

function flush(noteId: string): void {
  const refs = [...(waiting.get(noteId) ?? [])]
  waiting.delete(noteId)
  if (!refs.length) return
  const busy = asking.get(noteId) ?? new Set<string>()
  asking.set(noteId, busy)
  for (const ref of refs) busy.add(ref)
  for (let start = 0; start < refs.length; start += BATCH) {
    const part = refs.slice(start, start + BATCH)
    contactsApi.resolve(noteId, part).then(
      (answer) => {
        const now = Date.now()
        const found = new Map(answer.contacts.map((contact) => [contact.ref, contact]))
        for (const ref of part) {
          known.set(key(noteId, ref), { at: now, found: found.get(ref) ?? null })
          busy.delete(ref)
        }
        changed()
      },
      () => {
        // Asked again with the next look; what was known stays.
        for (const ref of part) busy.delete(ref)
      },
    )
  }
}

/** Asks for the references of a note that are not known or older than a minute. */
export function wantContacts(noteId: string, refs: Iterable<string>): void {
  if (!noteId) return
  const now = Date.now()
  const busy = asking.get(noteId)
  let added = false
  for (const ref of refs) {
    const entry = known.get(key(noteId, ref))
    if ((entry && now - entry.at < FRESH_MS) || busy?.has(ref)) continue
    const list = waiting.get(noteId) ?? new Set<string>()
    if (!waiting.has(noteId)) waiting.set(noteId, list)
    if (!list.has(ref)) {
      list.add(ref)
      added = true
    }
  }
  if (added) setTimeout(() => flush(noteId), 30)
}

/** Asks again for references of a note now, whatever is known (they were just bound to it). */
export function refreshContacts(noteId: string, refs: Iterable<string>): void {
  const list = [...refs]
  for (const ref of list) known.delete(key(noteId, ref))
  wantContacts(noteId, list)
}

/** Forgets what is known (a new account in this tab, a test). */
export function forgetContacts(): void {
  known.clear()
  asking.clear()
  waiting.clear()
  changed()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The note's contact under `ref`, asked for when unknown; re-renders when the answer comes. */
export function useNoteContact(noteId: string, ref: string | null): NoteContact | null | undefined {
  useSyncExternalStore(subscribe, () => version)
  useEffect(() => {
    if (ref) wantContacts(noteId, [ref])
  }, [noteId, ref])
  return ref ? contactOf(noteId, ref) : null
}
