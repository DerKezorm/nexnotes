/**
 * "Verweise hierher" under a note's text (NOTES-33 AC-5): the notes that link to it, as far as the account may see
 * them, newest first. Not part of the text; nothing shows while there are none.
 */
import { FileText } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { NOTES_CHANGED_EVENT } from '../notes/api'
import { noteLinksApi, type Backlink } from './api'
import { openNote } from './store'

export function Backlinks({ note }: { note: string }) {
  const { t } = useTranslation()
  const [found, setFound] = useState<{ notes: Backlink[]; more: number } | null>(null)
  const load = useCallback(() => {
    noteLinksApi
      .backlinks(note)
      .then(setFound)
      .catch(() => setFound(null))
  }, [note])
  useEffect(() => {
    load()
    const again = () => {
      if (document.visibilityState === 'visible') load()
    }
    window.addEventListener(NOTES_CHANGED_EVENT, load)
    document.addEventListener('visibilitychange', again)
    return () => {
      window.removeEventListener(NOTES_CHANGED_EVENT, load)
      document.removeEventListener('visibilitychange', again)
    }
  }, [load])
  if (!found || found.notes.length === 0) return null
  return (
    <section className="nn-backlinks mt-8 border-t border-ink-800 pt-4" aria-labelledby={`backlinks-${note}`} data-testid="backlinks">
      <h2 id={`backlinks-${note}`} className="mb-2 text-[12.5px] font-semibold uppercase tracking-wide text-mist-500">
        {t('editor.noteLink.backlinks')}
      </h2>
      <ul className="flex flex-col">
        {found.notes.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className="flex w-full items-center gap-2 truncate rounded-md px-2 py-1.5 text-left text-[14px] text-mist-200 hover:bg-ink-800 focus-visible:bg-ink-800"
              onClick={(event) => openNote(item.id, { linkTo: note }, event.ctrlKey || event.metaKey)}
              onAuxClick={(event) => {
                if (event.button === 1) openNote(item.id, { linkTo: note }, true)
              }}
              data-testid="backlink"
            >
              <FileText aria-hidden className="h-4 w-4 shrink-0 text-mist-500" />
              <span className="truncate">{item.title || t('notes.untitled')}</span>
            </button>
          </li>
        ))}
      </ul>
      {found.more > 0 && (
        <p className="px-2 pt-1 text-[13px] text-mist-500" data-testid="backlinks-more">
          {t('editor.noteLink.more', { count: found.more })}
        </p>
      )}
    </section>
  )
}
