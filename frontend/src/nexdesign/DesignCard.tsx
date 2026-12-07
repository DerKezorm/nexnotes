/**
 * A design from nexdesign in the note (verbinden 0.5.0, "Einfügen › Design", DESIGN-23): a link card whose target is a
 * design address, drawn with the picture of its first page the note keeps, the design's name, when the picture was
 * taken, "In nexdesign öffnen", "Design entfernen" for whoever may write the note, and "Auffrischen" for whoever also
 * has nexdesign connected (a snapshot, a new one only on a click, over the connection of the one who clicks). Without
 * a connection the card says so instead of "Auffrischen". When the design is gone or nexdesign cannot be reached, the
 * card says so and keeps what it showed.
 */
import { ExternalLink, Frame, RefreshCw, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { thumbUrl } from '../attachments/api'
import { openLink } from '../attachments/open'
import { designOf, designPage, designsApi, type DesignCardAttrs } from './api'
import { designProblem } from './editing'
import { useDesignConnected } from './status'

export function DesignCardBlock({
  noteId,
  attrs,
  editable,
  onRemove,
  onRefreshed,
}: {
  noteId: string
  attrs: { href: string; title: string | null; image: string | null }
  editable: boolean
  onRemove: () => void
  onRefreshed: (attrs: DesignCardAttrs) => void
}) {
  const { t, i18n } = useTranslation()
  const address = designOf(attrs.href)
  const connected = useDesignConnected()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [broken, setBroken] = useState(false)
  const taken = address ? new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(address.at)) : ''

  const refresh = async () => {
    if (!address) return
    setBusy(true)
    setProblem('')
    try {
      const fresh = await designsApi.put(noteId, address.design, attrs.href)
      setBroken(false)
      onRefreshed(fresh)
    } catch (error) {
      // The card keeps the last picture and says why there is no new one.
      setProblem(designProblem(error, t))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="nn-attachment nn-design-card relative flex max-w-[520px] flex-col overflow-hidden rounded-[12px] border border-ink-700 bg-ink-850" data-testid="design-card">
      <button type="button" className="flex flex-col text-left" onClick={() => openLink(designPage(attrs.href))} aria-label={t('designs.open')}>
        {attrs.image && !broken ? (
          <img src={thumbUrl(attrs.image)} alt={t('designs.pictureOf', { name: attrs.title ?? '' })} className="block max-h-[420px] w-full bg-white object-contain" loading="lazy" onError={() => setBroken(true)} data-testid="design-card-picture" />
        ) : (
          <span className="flex h-24 items-center justify-center bg-ink-800 text-mist-500">
            <Frame className="h-7 w-7" aria-hidden />
          </span>
        )}
      </button>
      <span className="flex min-w-0 flex-col gap-0.5 px-3 pt-2.5 pb-1">
        <span className="truncate text-sm font-semibold text-mist-100" data-testid="design-card-title">
          {attrs.title || t('designs.untitled')}
        </span>
        <span className="truncate text-xs text-mist-400">nexdesign</span>
        {taken && (
          <span className="text-xs text-mist-500" data-testid="design-card-taken">
            {t('designs.taken', { when: taken })}
          </span>
        )}
        {busy && (
          <span className="text-xs text-mist-400" role="status" data-testid="design-card-loading">
            {t('designs.loading')}
          </span>
        )}
        {editable && connected === false && (
          <span className="text-xs text-mist-400" data-testid="design-card-not-connected">
            {t('designs.notConnected')}
          </span>
        )}
        {problem && (
          <span className="text-xs text-warn-500" role="alert" data-testid="design-card-problem">
            {problem}
          </span>
        )}
      </span>
      <span className="flex flex-wrap justify-end gap-1 border-t border-ink-700 px-2 py-1">
        {editable && connected === true && (
          <button type="button" className="nn-btn nn-btn-quiet h-8 gap-1.5 px-2 text-[12.5px]" disabled={busy} onClick={() => void refresh()} data-testid="design-card-refresh">
            <RefreshCw className={'h-3.5 w-3.5' + (busy ? ' animate-spin' : '')} aria-hidden />
            {t('designs.refresh')}
          </button>
        )}
        <button type="button" className="nn-btn nn-btn-quiet h-8 gap-1.5 px-2 text-[12.5px]" onClick={() => openLink(designPage(attrs.href))} data-testid="design-card-open">
          <ExternalLink className="h-3.5 w-3.5" aria-hidden />
          {t('designs.open')}
        </button>
        {editable && (
          <button type="button" className="nn-btn nn-btn-quiet h-8 gap-1.5 px-2 text-[12.5px]" onClick={onRemove} data-testid="design-card-remove">
            <X className="h-3.5 w-3.5" aria-hidden />
            {t('designs.remove')}
          </button>
        )}
      </span>
    </div>
  )
}
