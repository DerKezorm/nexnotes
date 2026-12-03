/**
 * The tool "Board" beside "Kontakt" and "Link" (verbinden 0.4.0, "Einfügen › Board"): the boards of nexcanvas the
 * connection may read (the ones changed last, or by words), one chosen shows its picture, "Einfügen" puts it at the
 * caret as a link card with that picture, its name and its space. Without nexcanvas connected the dialog says so and
 * leads to the card of nexcanvas under Settings › Connections.
 */
import type { Editor } from '@tiptap/core'
import { LayoutDashboard } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { SearchField, SymbolMark, isSymbol } from '../vendor/nexui'
import { CONNECTION_CARD, boardsApi, type FoundBoard } from './api'
import { boardProblem, insertBoard } from './editing'
import { boardPicture } from './picture'

/** How long the dialog waits after the last key before it asks nexcanvas. */
const PAUSE_MS = 250

export function SpaceMark({ space }: { space: FoundBoard['space'] }) {
  if (!space) return null
  return (
    <span className="inline-flex min-w-0 items-center gap-1">
      {isSymbol(space.symbol) && <SymbolMark name={space.symbol} color={space.color || undefined} size={13} />}
      <span className="truncate">{space.name}</span>
    </span>
  )
}

export function BoardDialog({ noteId, editor, onClose }: { noteId: string; editor: Editor; onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [connected, setConnected] = useState<boolean | null>(null)
  const [words, setWords] = useState('')
  const [found, setFound] = useState<{ words: string; boards: FoundBoard[]; more: boolean } | null>(null)
  const [chosen, setChosen] = useState<FoundBoard | null>(null)
  const [preview, setPreview] = useState<{ board: string; picture: string | null } | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const asked = useRef(0)

  useEffect(() => {
    boardsApi.status().then(
      (answer) => setConnected(answer.connected),
      () => setConnected(false),
    )
  }, [])

  useEffect(() => {
    if (!connected) return
    const typed = words.trim()
    const number = ++asked.current
    const timer = setTimeout(() => {
      boardsApi.search(typed).then(
        (answer) => {
          if (number !== asked.current) return
          setProblem('')
          setFound({ words: typed, ...answer })
        },
        (error) => {
          if (number !== asked.current) return
          if (error instanceof ApiError && error.code === 'nexcanvas_not_connected') setConnected(false)
          setProblem(boardProblem(error, t))
        },
      )
    }, PAUSE_MS)
    return () => clearTimeout(timer)
  }, [words, connected, t])

  useEffect(() => {
    if (!chosen) return
    let current = true
    boardPicture(chosen.id).then(
      (picture) => current && setPreview({ board: chosen.id, picture }),
      (error) => {
        if (!current) return
        setPreview({ board: chosen.id, picture: null })
        setProblem(boardProblem(error, t))
      },
    )
    return () => {
      current = false
    }
  }, [chosen, t])

  const ready = chosen !== null && preview?.board === chosen.id
  const take = async () => {
    if (!chosen || !ready) return
    setBusy(true)
    setProblem('')
    try {
      const attrs = await boardsApi.put(noteId, chosen.id, preview.picture)
      if (editor.isDestroyed) return
      insertBoard(editor, attrs)
      onClose()
    } catch (error) {
      setProblem(boardProblem(error, t))
    } finally {
      setBusy(false)
    }
  }

  const shown = found?.words === words.trim() ? found : null
  return (
    <Dialog title={t('boards.dialog.title')} onClose={onClose} medium>
      {connected === false ? (
        <div className="flex flex-col gap-3" data-testid="board-not-connected">
          <p className="text-sm text-mist-300">{t('boards.dialog.notConnected')}</p>
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-ghost" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button
              type="button"
              className="nn-btn nn-btn-accent"
              data-testid="board-to-connections"
              onClick={() => {
                onClose()
                navigate(CONNECTION_CARD)
              }}
            >
              {t('boards.dialog.toConnections')}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3" data-testid="board-dialog">
          <SearchField value={words} onValue={setWords} label={t('boards.dialog.search')} placeholder={t('boards.dialog.placeholder')} autoFocus maxLength={200} testId="board-search" disabled={connected === null} />
          {problem && (
            <p className="text-sm text-bad-500" role="alert" data-testid="board-problem">
              {problem}
            </p>
          )}
          {shown && shown.boards.length === 0 && !problem && (
            <p className="text-sm text-mist-400" data-testid="board-none">
              {t('boards.dialog.none')}
            </p>
          )}
          {shown && shown.boards.length > 0 && (
            <ul className="flex max-h-[220px] flex-col gap-1 overflow-y-auto" data-testid="board-results" role="listbox" aria-label={t('boards.dialog.search')}>
              {shown.boards.map((board) => (
                <li key={board.id} role="option" aria-selected={chosen?.id === board.id}>
                  <button
                    type="button"
                    className={'flex w-full items-center gap-3 rounded-[10px] px-2 py-2 text-left hover:bg-ink-800 ' + (chosen?.id === board.id ? 'bg-ink-800' : '')}
                    onClick={() => {
                      setProblem('')
                      setChosen(board)
                    }}
                    data-testid="board-result"
                  >
                    <LayoutDashboard className="h-4 w-4 shrink-0 text-mist-400" aria-hidden />
                    <span className="flex min-w-0 flex-1 flex-col text-[13.5px] leading-snug">
                      <span className="truncate font-semibold text-mist-100">{board.title || t('boards.untitled')}</span>
                      {board.space && (
                        <span className="text-mist-400">
                          <SpaceMark space={board.space} />
                        </span>
                      )}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {shown?.more && <p className="text-[12.5px] text-mist-500">{t('boards.dialog.more')}</p>}
          {chosen && (
            <div className="flex flex-col gap-2 rounded-[12px] border border-ink-700 bg-ink-850 p-2" data-testid="board-preview">
              {!ready ? (
                <p className="px-1 py-6 text-center text-sm text-mist-400">{t('boards.loading')}</p>
              ) : preview.picture ? (
                <img src={`data:image/png;base64,${preview.picture}`} alt={t('boards.pictureOf', { title: chosen.title })} className="block max-h-[220px] w-full rounded-[8px] object-contain" data-testid="board-preview-picture" />
              ) : (
                <p className="px-1 py-6 text-center text-sm text-mist-400">{t('boards.noPicture')}</p>
              )}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-ghost" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button type="button" className="nn-btn nn-btn-accent" disabled={!ready || busy} onClick={() => void take()} data-testid="board-insert">
              {t('boards.dialog.insert')}
            </button>
          </div>
        </div>
      )}
    </Dialog>
  )
}
