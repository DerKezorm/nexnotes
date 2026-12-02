/**
 * The tool "Kontakt" beside "Link" (NOTES-30 AC-1 to AC-3, AC-9, EC-7): a search in the member's own nexfolk, then a
 * contact as its name (a link to its contact address, with the tooltip) or as a card with its picture, at the caret. Without
 * nexfolk connected the dialog says so and leads to the card of nexfolk under Settings › Connections.
 */
import type { Editor } from '@tiptap/core'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'

import { ApiError } from '../api/client'
import { Dialog } from '../components/Dialog'
import { problemText } from '../lib/errors'
import { SearchField } from '../vendor/nexui'
import { CONNECTION_CARD, contactsApi, type FoundCard } from './api'
import { ContactFace } from './ContactDetails'
import { insertCard, insertName } from './editing'
import { wantContacts } from './store'

/** How long the dialog waits after the last key before it asks nexfolk. */
const PAUSE_MS = 250

export function ContactDialog({ noteId, editor, onClose }: { noteId: string; editor: Editor; onClose: () => void }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [connected, setConnected] = useState<boolean | null>(null)
  const [words, setWords] = useState('')
  const [found, setFound] = useState<{ words: string; cards: FoundCard[]; more: boolean } | null>(null)
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState<string | null>(null)
  const asked = useRef(0)

  useEffect(() => {
    contactsApi.status().then(
      (answer) => setConnected(answer.connected),
      () => setConnected(false),
    )
  }, [])

  useEffect(() => {
    const typed = words.trim()
    if (!connected || !typed) return
    const number = ++asked.current
    const timer = setTimeout(() => {
      contactsApi.search(typed).then(
        (answer) => {
          if (number !== asked.current) return
          setProblem('')
          setFound({ words: typed, ...answer })
        },
        (error) => {
          if (number !== asked.current) return
          if (error instanceof ApiError && error.code === 'nexfolk_not_connected') setConnected(false)
          setProblem(error instanceof ApiError && error.code === 'nexfolk_unreachable' ? t('contacts.dialog.unreachable') : problemText(error))
        },
      )
    }, PAUSE_MS)
    return () => clearTimeout(timer)
  }, [words, connected, t])

  const take = async (card: FoundCard, asCard: boolean) => {
    setBusy(card.id)
    setProblem('')
    try {
      const done = await contactsApi.insert(noteId, card.id, asCard)
      if (editor.isDestroyed) return
      if (asCard) insertCard(editor, done)
      else insertName(editor, done)
      wantContacts(noteId, [done.ref])
      onClose()
    } catch (error) {
      setProblem(error instanceof ApiError && error.code === 'nexfolk_unreachable' ? t('contacts.dialog.unreachable') : problemText(error))
    } finally {
      setBusy(null)
    }
  }

  const shown = words.trim() && found?.words === words.trim() ? found : null
  return (
    <Dialog title={t('contacts.dialog.title')} onClose={onClose} medium>
      {connected === false ? (
        <div className="flex flex-col gap-3" data-testid="contact-not-connected">
          <p className="text-sm text-mist-300">{t('contacts.dialog.notConnected')}</p>
          <div className="flex justify-end gap-2">
            <button type="button" className="nn-btn nn-btn-ghost" onClick={onClose}>
              {t('common.cancel')}
            </button>
            <button
              type="button"
              className="nn-btn nn-btn-accent"
              data-testid="contact-to-connections"
              onClick={() => {
                onClose()
                navigate(CONNECTION_CARD)
              }}
            >
              {t('contacts.dialog.toConnections')}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3" data-testid="contact-dialog">
          <SearchField value={words} onValue={setWords} label={t('contacts.dialog.search')} placeholder={t('contacts.dialog.placeholder')} autoFocus maxLength={200} testId="contact-search" disabled={connected === null} />
          {problem && (
            <p className="text-sm text-bad-500" role="alert" data-testid="contact-problem">
              {problem}
            </p>
          )}
          {shown && shown.cards.length === 0 && !problem && (
            <p className="text-sm text-mist-400" data-testid="contact-none">
              {t('contacts.dialog.none')}
            </p>
          )}
          {shown && shown.cards.length > 0 && (
            <ul className="flex max-h-[360px] flex-col gap-1 overflow-y-auto" data-testid="contact-results">
              {shown.cards.map((card) => {
                const line = card.emails[0]?.value || card.phones[0]?.value || ''
                return (
                  <li key={card.id} className="flex items-center gap-3 rounded-[10px] px-2 py-2 hover:bg-ink-800" data-testid="contact-result">
                    <ContactFace name={card.name} picture={null} size={36} />
                    <span className="flex min-w-0 flex-1 flex-col text-[13.5px] leading-snug">
                      <span className="truncate font-semibold text-mist-100">{card.name}</span>
                      {(card.company || line) && <span className="truncate text-mist-400">{[card.company, line].filter(Boolean).join(' · ')}</span>}
                    </span>
                    <button type="button" className="nn-btn nn-btn-ghost h-8 shrink-0 px-2.5 text-[12.5px]" disabled={busy !== null} onClick={() => void take(card, false)} data-testid="contact-as-name">
                      {t('contacts.dialog.asName')}
                    </button>
                    <button type="button" className="nn-btn nn-btn-accent h-8 shrink-0 px-2.5 text-[12.5px]" disabled={busy !== null} onClick={() => void take(card, true)} data-testid="contact-as-card">
                      {t('contacts.dialog.asCard')}
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
          {shown?.more && <p className="text-[12.5px] text-mist-500">{t('contacts.dialog.more')}</p>}
        </div>
      )}
    </Dialog>
  )
}
