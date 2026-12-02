/**
 * nexnotes' side of the shared module immich (`vendor/neximmich`, NOTES-31) in the page: its client for the module's
 * routes (`/api/immich`), and what the page knows of the account's connection (`useImmich`), asked once per page and
 * kept up to date by the card under My account › Connections. "Aus Immich" shows only while it says `connected`.
 */
import { useSyncExternalStore } from 'react'

import { api } from '../api/client'
import { onAccountChange } from '../state/account'
import { IMMICH_BASE, type ImmichRequest, type ImmichState } from '../vendor/neximmich'

export const immichRequest: ImmichRequest = <T,>(path: string, init: Parameters<ImmichRequest>[1] = {}) =>
  api<T>(path, { method: init.method, body: init.body, query: init.query })

let known: ImmichState | null = null
let asking: Promise<void> | null = null
const listeners = new Set<() => void>()

function publish(): void {
  for (const listener of listeners) listener()
}

/** The connection as the server says it now (and everybody who shows "Aus Immich" hears it). */
export function keepImmich(state: ImmichState | null): void {
  known = state
  publish()
}

/** Asks the server once per page (again with `fresh`); a refusal leaves "Aus Immich" away. */
export function loadImmich(fresh = false): Promise<void> {
  if (asking && !fresh) return asking
  asking = immichRequest<ImmichState>(IMMICH_BASE).then(
    (state) => keepImmich(state),
    () => keepImmich(null),
  )
  return asking
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  if (!asking) void loadImmich()
  return () => listeners.delete(listener)
}

/** The account's connection, or null while it is not known (or Immich is not there for it). */
export function useImmich(): ImmichState | null {
  return useSyncExternalStore(subscribe, () => known)
}

/** Forgets what the page knew (another account, the tests). */
export function forgetImmich(): void {
  known = null
  asking = null
  publish()
}

onAccountChange(forgetImmich)
