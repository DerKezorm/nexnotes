/**
 * The question of the handover in the dialog that deletes an account (plan "Teilen – Modul", since 0.2.0, decision of
 * nexmark D17): per shared thing of the account, who takes it over, one of the people with access, or nobody (then the
 * app puts it into the trash and its link for guests ends). What the account shares with nobody goes with it; the
 * question says so. The app puts this into its own dialog, fetches the things (`makeShareApi(...).handover(account)`,
 * `router(handover=True)`) and sends the choices (`HandoverChoices`, by `handoverKey`) with its own request to delete
 * the account, where the server calls `nexteilen.handover.apply`.
 *
 * Copied unchanged into frontend/src/vendor/nexteilen/ by bauplaene/teilen/tools/sync.py; changed only there.
 */
import { SelectField } from '../nexui'
import { fillShare, handoverKey, type HandoverChoices, type HandoverThing, useShareTexts } from './teilen'

export type HandoverQuestionProps = {
  /** The name of the account about to be deleted ("Finn", or the asking person's own). */
  name: string
  /** What the account shares, as the route gives it. */
  things: HandoverThing[]
  /** The choices so far: per thing the id of the person who takes it, '' or missing for the trash. */
  value: HandoverChoices
  onChange: (next: HandoverChoices) => void
  disabled?: boolean
  language?: string
  testId?: string
}

export function HandoverQuestion({ name, things, value, onChange, disabled, language, testId = 'share-handover' }: HandoverQuestionProps) {
  const texts = useShareTexts(language).handover
  if (things.length === 0) {
    return (
      <p className="m-0 text-sm leading-5 text-[var(--nexui-text-muted)]" data-testid={`${testId}-none`}>
        {fillShare(texts.none, { name })} {fillShare(texts.rest, { name })}
      </p>
    )
  }
  return (
    <section className="flex flex-col gap-3" aria-label={texts.title} data-testid={testId}>
      <h3 className="m-0 text-sm leading-5 font-semibold text-[var(--nexui-text)]">{texts.title}</h3>
      <p className="m-0 text-sm leading-5 text-[var(--nexui-text-muted)]">
        {fillShare(texts.text, { name })} {fillShare(texts.rest, { name })}
      </p>
      {things.map((thing) => {
        const key = handoverKey(thing)
        const chosen = value[key] ?? ''
        return (
          <SelectField
            key={key}
            label={fillShare(texts.to, { thing: thing.name })}
            value={chosen}
            disabled={disabled}
            options={[{ value: '', label: texts.nobody }, ...thing.people.map((person) => ({ value: String(person.id), label: person.name }))]}
            hints={thing.guest && !chosen ? [texts.guest] : []}
            onChange={(event) => onChange({ ...value, [key]: event.target.value })}
            data-testid="share-handover-choice"
          />
        )
      })}
    </section>
  )
}
