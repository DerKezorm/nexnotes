/**
 * "Aus Immich" (NOTES-31, module immich) docks onto the frame: its card in Settings, Connections, right after the cards
 * of the other nex apps. The operator's card stands under Server › Connections (`pages/settings/SettingsAreas.tsx`),
 * "Aus Immich" itself beside "Anhängen" in an open note (`attachments/NoteParts.tsx`).
 */
import { CONNECTION_SECTIONS } from '../extensions'
import { ImmichAccountCard } from './Cards'

if (!CONNECTION_SECTIONS.some((section) => section.key === 'immich')) {
  const apps = CONNECTION_SECTIONS.findIndex((section) => section.key === 'apps')
  const section = { key: 'immich', render: () => <ImmichAccountCard /> }
  if (apps === -1) CONNECTION_SECTIONS.push(section)
  else CONNECTION_SECTIONS.splice(apps + 1, 0, section)
}
