/**
 * The words of sharing outside the dialog come from the module teilen (0.1.3, decision 10): "Teilen …", "Mit mir
 * geteilt", "Verlassen", "Links für Gäste" and the operator's switch, the same in every nex app and its iPhone app. In
 * the page's language (i18next), also where no `NexuiLanguage` wraps the page.
 */
import { useTranslation } from 'react-i18next'

import { useShareTexts, type ShareTexts } from '../vendor/nexteilen'

export function useShareTerms(): ShareTexts['terms'] {
  const { i18n } = useTranslation()
  return useShareTexts(i18n.language).terms
}
