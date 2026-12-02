/**
 * A contact card in the note (NOTES-30 AC-3): a link card whose target is a contact address, drawn as the contact with
 * picture, name, company, numbers and mail addresses, current from nexfolk; the name and picture the card itself holds
 * while the server knows nothing more (AC-5, EC-5).
 */
import { X } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { openLink } from '../attachments/open'
import { thumbUrl } from '../attachments/api'
import { contactRef, photoUrl } from './api'
import { ContactDetails } from './ContactDetails'
import { useNoteContact } from './store'

export function ContactCardBlock({
  noteId,
  attrs,
  editable,
  onRemove,
}: {
  noteId: string
  attrs: { href: string; title: string | null; image: string | null }
  editable: boolean
  onRemove: () => void
}) {
  const { t } = useTranslation()
  const ref = contactRef(attrs.href)
  const contact = useNoteContact(noteId, ref)
  const picture = contact?.photo && ref ? photoUrl(noteId, ref) : attrs.image ? thumbUrl(attrs.image) : null
  return (
    <div className="nn-attachment nn-contact-card relative flex max-w-[460px] rounded-[12px] border border-ink-700 bg-ink-850 px-3.5 py-3" data-testid="contact-card">
      <ContactDetails contact={contact} name={attrs.title ?? ''} picture={picture} onOpen={openLink} />
      {editable && (
        <button type="button" className="nn-btn nn-btn-quiet absolute top-1.5 right-1.5 h-7 w-7 px-0" aria-label={t('contacts.remove')} onClick={onRemove} data-testid="contact-card-remove">
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      )}
    </div>
  )
}
