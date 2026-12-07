/**
 * The tool "Design" beside "Board" (verbinden 0.5.0, "Einfügen › Design", DESIGN-23): the designs of nexdesign the
 * connection may read (the ones changed last, or by name and words on them), each with a small picture and its name;
 * "Einfügen" puts the chosen one at the caret as a link card with the picture of its first page. Without nexdesign
 * connected the dialog says so and leads to the card of nexdesign under Settings › Connections.
 */
import type { Editor } from '@tiptap/core'
import { Frame } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { SearchField } from '../vendor/nexui'
import { CONNECTION_CARD, designsApi, type FoundDesign } from './api'
import { designProblem, insertDesign } from './editing'

/** How long the dialog waits after the last key before it asks nexdesign. */
const PAUSE_MS = 250

function Thumb({ design }: { design: FoundDesign }) {
  const { t } = useTranslation()
  const [broken, setBroken] = useState(false)
  return (
    <span className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-[6px] bg-white">
      {broken ? (
        <Frame className="h-4 w-4 text-mist-500" aria-hidden />
      ) : (
        <img src={designsApi.thumb(design.id)} alt={t('designs.pictureOf', { name: design.name })} className="max-h-full max-w-full object-contain" loading="lazy" onError={() => setBroken(true)} />
      )}
    </span>
  )
}

export function DesignDialog({ noteId, editor, onClose }: { noteId: string; editor: Editor; onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [connected, setConnected] = useState<boolean | null>(null)
  const [words, setWords] = useState('')
  const [found, setFound] = useState<{ words: string; designs: FoundDesign[]; more: boolean } | null>(null)
  const [chosen, setChosen] = useState<FoundDesign | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const asked = useRef(0)

  useEffect(() => {
    designsApi.status().then(
      (answer) => setConnected(answer.connected),
      () => setConnected(false),
    )
  }, [])

  useEffect(() => {
    if (!connected) return
    const typed = words.trim()
    const number = ++asked.current
    const timer = setTimeout(() => {
      designsApi.search(typed).then(
        (answer) => {
          if (number !== asked.current) return
          setProblem('')
          setFound({ words: typed, ...answer })
        },
        (error) => {
          if (number !== asked.current) return
          if (error instanceof ApiError && error.code === 'nexdesign_not_connected') setConnected(false)
          setProblem(designProblem(error, t))
        },
      )
    }, PAUSE_MS)
    return () => clearTimeout(timer)
  }, [words, connected, t])

  const take = async () => {
    if (!chosen) return
    setBusy(true)
    setProblem('')
    try {
      const attrs = await designsApi.put(noteId, chosen.id)
      if (editor.isDestroyed) return
      insertDesign(editor, attrs)
      onClose()
    } catch (error) {
      setProblem(designProblem(error, t))
    } finally {
      setBusy(false)
    }
  }

  const shown = found?.words === words.trim() ? found : null
  const empty = shown !== null && shown.designs.length === 0 && !problem
  return (
    <Dialog title={t('designs.dialog.title')} onClose={onClose} medium>
      {connected === false ? (
        <div className="flex flex-col gap-3" data-testid="design-not-connected">
          <p className="text-sm text-mist-300">{t('designs.dialog.notConnected')}</p>
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-ghost" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button
              type="button"
              className="nn-btn nn-btn-accent"
              data-testid="design-to-connections"
              onClick={() => {
                onClose()
                navigate(CONNECTION_CARD)
              }}
            >
              {t('designs.dialog.toConnections')}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3" data-testid="design-dialog">
          <SearchField value={words} onValue={setWords} label={t('designs.dialog.search')} placeholder={t('designs.dialog.placeholder')} autoFocus maxLength={200} testId="design-search" disabled={connected === null} />
          {problem && (
            <p className="text-sm text-bad-500" role="alert" data-testid="design-problem">
              {problem}
            </p>
          )}
          {empty && shown.words === '' && (
            <div className="flex flex-col gap-0.5 py-2" data-testid="design-empty">
              <p className="text-sm font-semibold text-mist-200">{t('designs.dialog.empty')}</p>
              <p className="text-sm text-mist-400">{t('designs.dialog.emptyHint')}</p>
            </div>
          )}
          {empty && shown.words !== '' && (
            <p className="text-sm text-mist-400" data-testid="design-none">
              {t('designs.dialog.none')}
            </p>
          )}
          {shown && shown.designs.length > 0 && (
            <ul className="flex max-h-[280px] flex-col gap-1 overflow-y-auto" data-testid="design-results" role="listbox" aria-label={t('designs.dialog.search')}>
              {shown.designs.map((design) => (
                <li key={design.id} role="option" aria-selected={chosen?.id === design.id}>
                  <button
                    type="button"
                    className={'flex w-full items-center gap-3 rounded-[10px] px-2 py-1.5 text-left hover:bg-ink-800 ' + (chosen?.id === design.id ? 'bg-ink-800' : '')}
                    onClick={() => {
                      setProblem('')
                      setChosen(design)
                    }}
                    data-testid="design-result"
                  >
                    <Thumb design={design} />
                    <span className="min-w-0 flex-1 truncate text-[13.5px] font-semibold text-mist-100">{design.name || t('designs.untitled')}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {shown?.more && <p className="text-[12.5px] text-mist-500" data-testid="design-more">{t('designs.dialog.more')}</p>}
          <p className="text-[12.5px] text-mist-500" data-testid="design-hint">
            {t('designs.dialog.hint')}
          </p>
          {busy && (
            <p className="text-sm text-mist-400" role="status" data-testid="design-loading">
              {t('designs.loading')}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-ghost" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button type="button" className="nn-btn nn-btn-accent" disabled={!chosen || busy} onClick={() => void take()} data-testid="design-insert">
              {t('designs.dialog.insert')}
            </button>
          </div>
        </div>
      )}
    </Dialog>
  )
}
