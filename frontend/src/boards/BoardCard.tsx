/**
 * A board from nexcanvas in the note (verbinden 0.4.0, "Einfügen › Board"): a link card whose target is a board
 * address, drawn with the picture the note keeps, the board's name and space, when the picture was taken, "In nexcanvas
 * öffnen" and, for whoever may write the note and has nexcanvas connected, "Auffrischen" (rules N2 and F1 of the plan:
 * a snapshot, a new one only on a click, over the connection of the one who clicks). When the board is gone or
 * nexcanvas cannot be reached, the card says so and keeps what it showed.
 */
import { ExternalLink, LayoutDashboard, RefreshCw, X } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { thumbUrl } from '../attachments/api'
import { openLink } from '../attachments/open'
import { boardOf, boardPage, boardsApi, type BoardCardAttrs } from './api'
import { boardProblem } from './editing'
import { boardPicture } from './picture'
import { useCanvasConnected } from './status'

// --- The card ---------------------------------------------------------------------------------------------------------

export function BoardCardBlock({
  noteId,
  attrs,
  editable,
  onRemove,
  onRefreshed,
}: {
  noteId: string
  attrs: { href: string; title: string | null; description: string | null; image: string | null }
  editable: boolean
  onRemove: () => void
  onRefreshed: (attrs: BoardCardAttrs) => void
}) {
  const { t, i18n } = useTranslation()
  const address = boardOf(attrs.href)
  const canRefresh = useCanvasConnected() === true && editable
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [broken, setBroken] = useState(false)
  const taken = address ? new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(address.at)) : ''

  const refresh = async () => {
    if (!address) return
    setBusy(true)
    setProblem('')
    try {
      const picture = await boardPicture(address.board)
      const fresh = await boardsApi.put(noteId, address.board, picture, attrs.href)
      setBroken(false)
      onRefreshed(fresh)
    } catch (error) {
      // N2: the card keeps the last picture and says why there is no new one.
      setProblem(boardProblem(error, t))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="nn-attachment nn-board-card relative flex max-w-[520px] flex-col overflow-hidden rounded-[12px] border border-ink-700 bg-ink-850" data-testid="board-card">
      <button type="button" className="flex flex-col text-left" onClick={() => openLink(boardPage(attrs.href))} aria-label={t('boards.open')}>
        {attrs.image && !broken ? (
          <img src={thumbUrl(attrs.image)} alt={t('boards.pictureOf', { title: attrs.title ?? '' })} className="block max-h-[260px] w-full bg-ink-800 object-contain" loading="lazy" onError={() => setBroken(true)} data-testid="board-card-picture" />
        ) : (
          <span className="flex h-24 items-center justify-center bg-ink-800 text-mist-500">
            <LayoutDashboard className="h-7 w-7" aria-hidden />
          </span>
        )}
      </button>
      <span className="flex min-w-0 flex-col gap-0.5 px-3 pt-2.5 pb-1">
        <span className="truncate text-sm font-semibold text-mist-100" data-testid="board-card-title">
          {attrs.title || t('boards.untitled')}
        </span>
        <span className="truncate text-xs text-mist-400">{[attrs.description, 'nexcanvas'].filter(Boolean).join(' · ')}</span>
        {taken && (
          <span className="text-xs text-mist-500" data-testid="board-card-taken">
            {t('boards.taken', { when: taken })}
          </span>
        )}
        {problem && (
          <span className="text-xs text-warn-500" role="alert" data-testid="board-card-problem">
            {problem}
          </span>
        )}
      </span>
      <span className="flex flex-wrap justify-end gap-1 border-t border-ink-700 px-2 py-1">
        {canRefresh && (
          <button type="button" className="nn-btn nn-btn-quiet h-8 gap-1.5 px-2 text-[12.5px]" disabled={busy} onClick={() => void refresh()} data-testid="board-card-refresh">
            <RefreshCw className={'h-3.5 w-3.5' + (busy ? ' animate-spin' : '')} aria-hidden />
            {t('boards.refresh')}
          </button>
        )}
        <button type="button" className="nn-btn nn-btn-quiet h-8 gap-1.5 px-2 text-[12.5px]" onClick={() => openLink(boardPage(attrs.href))} data-testid="board-card-open">
          <ExternalLink className="h-3.5 w-3.5" aria-hidden />
          {t('boards.open')}
        </button>
      </span>
      {editable && (
        <button type="button" className="nn-btn nn-btn-quiet absolute top-1.5 right-1.5 h-7 w-7 bg-ink-850/80 px-0" aria-label={t('boards.remove')} onClick={onRemove} data-testid="board-card-remove">
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      )}
    </div>
  )
}
