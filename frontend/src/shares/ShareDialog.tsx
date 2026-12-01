/**
 * "Teilen …" of an own note or folder (NOTES-13) since the shared module teilen (1.3.0): the module's dialog
 * (`vendor/nexteilen`), the same in every nex app, on its routes under `/api/sharing` with nexnotes' client. Every
 * account of the server as a picture with its name, "Lesen" or "Bearbeiten" (AC-1), "Hat Zugriff" with the owner on top,
 * the hint that the operator invites new people, and for a note the link for guests, nexnotes' read link (AC-9), while
 * the operator allows read links (AC-10). Sidebar, "Mit mir geteilt" and the marks hear of every change.
 */
import { useTranslation } from 'react-i18next'

import { api } from '../api/client'
import { NexuiLanguage } from '../vendor/nexui'
import { ShareDialog as ModuleShareDialog } from '../vendor/nexteilen/ShareDialog'
import type { ShareRequest } from '../vendor/nexteilen/teilen'
import { sharesChanged, type ShareKind } from './api'

/** nexnotes' client in the form the module asks for (its `ApiError` carries the module's code). */
const shareRequest: ShareRequest = (path, init) => api(path, init ?? {})

export function ShareDialog({ kind, id, title, onClose }: { kind: ShareKind; id: string; title: string; onClose: () => void }) {
  // The module's words in the page's language, as everything around them.
  const { t, i18n } = useTranslation()
  return (
    <NexuiLanguage language={i18n.language}>
      <ModuleShareDialog
        kind={kind}
        id={id}
        name={title || t('notes.untitled')}
        request={shareRequest}
        accountsHref="/settings/accounts"
        onChange={() => sharesChanged()}
        onClose={onClose}
        testId="share-dialog"
      />
    </NexuiLanguage>
  )
}
