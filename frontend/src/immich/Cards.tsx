/**
 * The cards of the module immich in nexnotes' settings (NOTES-31): "Immich" under My account › Connections (beside the
 * other nex apps) and under Server › Connections (beside "Andere nex-Apps"). A change of the person's card reaches
 * the notes at once ("Aus Immich" appears or goes).
 */
import { useTranslation } from 'react-i18next'

import { useMe } from '../state/auth'
import { ImmichCard, ImmichOperatorCard } from '../vendor/neximmich'
import { immichRequest, keepImmich } from './api'

export function ImmichAccountCard() {
  const { i18n } = useTranslation()
  const operator = useMe()?.role === 'operator'
  return <ImmichCard app="nexnotes" request={immichRequest} language={i18n.language} operator={operator} onChange={keepImmich} />
}

export function ImmichServerCard() {
  const { i18n } = useTranslation()
  return <ImmichOperatorCard request={immichRequest} language={i18n.language} />
}
