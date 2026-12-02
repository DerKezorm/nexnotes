/**
 * What nexnotes shows of a contact from nexfolk (NOTES-30 AC-2, AC-3, AC-5): picture (or the first letter on the
 * hue of the name), name, company, the numbers as `tel:` and the mail addresses as `mailto:` links, and while nexfolk
 * cannot be asked the name and picture as kept with why. The same in the tooltip of a name and in a card.
 */
import { ExternalLink, Mail, Phone } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { avatarPlaceholder } from '../vendor/nexkonten/konten'
import type { NoteContact } from './api'
import { telHref } from './editing'

export function ContactFace({ name, picture, size = 44 }: { name: string; picture: string | null; size?: number }) {
  const [failed, setFailed] = useState<string | null>(null)
  if (picture && failed !== picture)
    return (
      <img src={picture} alt="" aria-hidden width={size} height={size} onError={() => setFailed(picture)} className="shrink-0 rounded-full object-cover" style={{ width: size, height: size }} data-testid="contact-picture" />
    )
  const { letter, hue } = avatarPlaceholder(name || '?')
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-full text-sm font-bold"
      style={{ width: size, height: size, background: `hsl(${hue} var(--nexui-avatar-saturation) var(--nexui-avatar-lightness))`, color: 'var(--nexui-avatar-text)' }}
      data-testid="contact-initial"
    >
      {letter}
    </span>
  )
}

export function ContactDetails({
  contact,
  name,
  picture,
  onOpen,
}: {
  /** What the server read; `null` while it is not known, or for a reference it knows none of (EC-5). */
  contact: NoteContact | null | undefined
  /** The name the note itself holds: shown until (or unless) the server says more. */
  name: string
  picture: string | null
  /** Opens the contact in nexfolk (only where the server named its address). */
  onOpen?: (url: string) => void
}) {
  const { t } = useTranslation()
  const shown = contact?.name || name
  return (
    <div className="flex min-w-0 items-start gap-3" data-testid="contact-details">
      <ContactFace name={shown} picture={picture} />
      <div className="flex min-w-0 flex-col gap-0.5 text-[13.5px] leading-snug">
        <span className="truncate font-semibold text-mist-100" data-testid="contact-name">
          {shown}
        </span>
        {contact?.company && <span className="truncate text-mist-400">{contact.company}</span>}
        {contact?.phones.map((phone) => (
          <a key={'p' + phone.value} href={telHref(phone.value)} className="flex min-w-0 items-center gap-1.5 text-accent-400 hover:underline" data-testid="contact-phone">
            <Phone className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <span className="truncate">{phone.value}</span>
          </a>
        ))}
        {contact?.emails.map((mail) => (
          <a key={'m' + mail.value} href={'mailto:' + mail.value} className="flex min-w-0 items-center gap-1.5 text-accent-400 hover:underline" data-testid="contact-mail">
            <Mail className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <span className="truncate">{mail.value}</span>
          </a>
        ))}
        {contact?.state === 'fallback' && (
          <span className="text-[12px] text-mist-500" data-testid="contact-fallback">
            {contact.reason === 'gone' ? t('contacts.gone') : t('contacts.unreachable')}
          </span>
        )}
        {contact === undefined && <span className="text-[12px] text-mist-500">{t('contacts.loading')}</span>}
        {contact?.open && onOpen && (
          <button type="button" className="mt-1 flex items-center gap-1.5 self-start text-[12.5px] text-mist-300 hover:text-mist-100" onClick={() => onOpen(contact.open!)} data-testid="contact-open">
            <ExternalLink className="h-3.5 w-3.5" aria-hidden />
            {t('contacts.open')}
          </button>
        )}
      </div>
    </div>
  )
}
