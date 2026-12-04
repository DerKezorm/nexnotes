/**
 * Under the text after a jump (NOTES-32): "Zurück" to where the jump began (AC-5), or for a moment the notice that the
 * target is gone (AC-7). It stands at the bottom of the note's own column, so two notes side by side each have theirs.
 */
import { useEditorState, type Editor } from '@tiptap/react'
import { CornerUpLeft } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { jumpBack, jumpsKey } from './jumps'

const NOTICES = { gone: 'editor.jump.gone', trash: 'editor.noteLink.trash', 'note-gone': 'editor.noteLink.gone', hidden: 'editor.noteLink.hidden' } as const

export function JumpBar({ editor, bottom = 0 }: { editor: Editor; bottom?: number }) {
  const { t } = useTranslation()
  const state = useEditorState({
    editor,
    selector: ({ editor: current }) => {
      const jumps = current ? jumpsKey.getState(current.state) : undefined
      return { back: jumps?.back ?? (jumps?.away ? -1 : null), notice: jumps?.notice ?? null }
    },
  })
  if (!state || (state.back === null && !state.notice)) return null
  return (
    <div className="nn-jumpbar pointer-events-none sticky z-20 flex justify-center pt-3" style={{ bottom: `calc(${bottom}px + var(--nn-jumpbar-gap, 16px))` }}>
      {state.notice ? (
        <p role="status" className="pointer-events-auto rounded-full border border-ink-700 bg-ink-900 px-4 py-2 text-[13px] text-mist-200 shadow-lg shadow-black/25" data-testid="jump-notice">
          {t(NOTICES[state.notice])}
        </p>
      ) : (
        <button
          type="button"
          className="nn-btn pointer-events-auto rounded-full border border-ink-700 bg-ink-900 shadow-lg shadow-black/25"
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => jumpBack(editor.view)}
          data-testid="jump-back"
        >
          <CornerUpLeft aria-hidden className="h-4 w-4" />
          {t('editor.jump.back')}
        </button>
      )}
    </div>
  )
}
