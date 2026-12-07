/** What a design from nexdesign does in the editor (verbinden 0.5.0): the card at the caret, and what a refusal of
 * nexdesign means in the page. */
import type { Editor } from '@tiptap/core'

import { ApiError } from '../api/client'
import { problemText } from '../lib/errors'
import type { DesignCardAttrs } from './api'

/** What a refusal of nexdesign means in the page. */
export function designProblem(error: unknown, t: (key: string) => string): string {
  if (error instanceof ApiError) {
    if (error.code === 'nexdesign_unreachable' || error.code === 'render_failed') return t('designs.unreachable')
    if (error.code === 'design_gone') return t('designs.gone')
    if (error.code === 'design_elsewhere') return t('designs.elsewhere')
    if (error.code === 'nexdesign_not_connected') return t('designs.notConnected')
  }
  return problemText(error)
}

/** The design card at the caret: a link card to the design, its picture an attachment of the note. */
export function insertDesign(editor: Editor, attrs: DesignCardAttrs): void {
  editor.chain().focus().insertContent({ type: 'linkPreview', attrs }).run()
}
