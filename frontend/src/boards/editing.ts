/** What a board from nexcanvas does in the editor (verbinden 0.4.0): the card at the caret, and what a refusal of
 * nexcanvas means in the page. */
import type { Editor } from '@tiptap/core'

import { ApiError } from '../api/client'
import { problemText } from '../lib/errors'
import type { BoardCardAttrs } from './api'

/** What a refusal of nexcanvas means in the page. */
export function boardProblem(error: unknown, t: (key: string) => string): string {
  if (error instanceof ApiError) {
    if (error.code === 'nexcanvas_unreachable') return t('boards.unreachable')
    if (error.code === 'board_gone') return t('boards.gone')
    if (error.code === 'board_elsewhere') return t('boards.elsewhere')
    if (error.code === 'nexcanvas_not_connected') return t('boards.notConnected')
  }
  return problemText(error)
}

/** The board card at the caret: a link card to the board, its picture an attachment of the note. */
export function insertBoard(editor: Editor, attrs: BoardCardAttrs): void {
  editor.chain().focus().insertContent({ type: 'linkPreview', attrs }).run()
}
