/** Whether nexcanvas is connected to the account, asked once per account: "Auffrischen" on a board card shows only
 * then (F1 of the plan: a new picture goes over the connection of the one who clicks). */
import { useSyncExternalStore } from 'react'

import { onAccountChange } from '../state/account'
import { boardsApi } from './api'

let connected: boolean | null = null
let asked = false
const listeners = new Set<() => void>()

function hear(listener: () => void): () => void {
  listeners.add(listener)
  if (!asked) {
    asked = true
    boardsApi.status().then(
      (answer) => {
        connected = answer.connected
        for (const each of listeners) each()
      },
      () => {
        asked = false
      },
    )
  }
  return () => listeners.delete(listener)
}

/** Forgets whether nexcanvas is connected (another account, a test). */
export function forgetCanvasStatus(): void {
  connected = null
  asked = false
}

onAccountChange(forgetCanvasStatus)

export function useCanvasConnected(): boolean | null {
  return useSyncExternalStore(hear, () => connected)
}
