/**
 * Since 1.10.0: the way out of a refusal that asks an account without a password for a fresh sign-in at its provider:
 * the sentence, below it a small button per provider. `ConfirmDialog` shows it for `again`; a page may place it itself.
 */
import type { ReactNode } from 'react'

import { Button, Buttons } from './Button'

/** A provider the person signs in at again. `label`: the words of its button (the app's, as on its sign-in page);
 * `go`: off to the provider, which asks for the sign-in again, and back to this page. */
export interface FreshSignIn {
  key: string
  label: string
  go: () => void
}

export function SignInAgain({ text, ways, busy = false }: { text: ReactNode; ways: readonly FreshSignIn[]; busy?: boolean }) {
  if (ways.length === 0) return null
  return (
    <div className="flex flex-col gap-2" data-testid="sign-in-again">
      <p role="alert" className="m-0 text-sm leading-5 text-[var(--nexui-danger)]">
        {text}
      </p>
      <Buttons>
        {ways.map((way) => (
          <Button key={way.key} kind="secondary" icon="LogIn" size="sm" disabled={busy} onClick={way.go}>
            {way.label}
          </Button>
        ))}
      </Buttons>
    </div>
  )
}
