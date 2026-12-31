/**
 * An account that signs in through a provider confirms an operator act (or a new vault, NOTES-16 EC-2) with a fresh
 * sign-in there: a small button per provider the refusal names, back to this page afterwards (`signInAgain`; the server
 * asks the provider for `prompt=login`). Nothing for every other refusal. From the ui kit. The boxes of Security show
 * theirs inside their dialogs (konten 1.5.0).
 */
import { useTranslation } from 'react-i18next'

import { go, signInAgain } from '../../lib/providers'
import { Button, Buttons } from '../../vendor/nexui'

export function SignInAgain({ refusal }: { refusal: unknown }) {
  const { t } = useTranslation()
  const ways = signInAgain(refusal, t, go)
  if (ways.length === 0) return null
  return (
    <div className="mt-2" data-testid="sign-in-again">
      <Buttons>
        {ways.map((way) => (
          <Button key={way.key} kind="secondary" icon="LogIn" size="sm" onClick={way.go}>
            {way.label}
          </Button>
        ))}
      </Buttons>
    </div>
  )
}
