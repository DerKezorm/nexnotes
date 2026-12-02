/**
 * Tools of the toolbar that put something at the caret through a dialog of their own (`INSERT_TOOLS`, NOTES-30
 * "Kontakt" beside "Link"). A note works out which of them it offers now (never in a note one may only read, one open
 * locked or one in the trash) and draws the dialog of the one chosen; the toolbar shows them in their group, the
 * phone's bar too, and their keys work in the text.
 */
import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { INSERT_TOOLS, type InsertContext, type InsertTool } from './noteParts'

/** A tool as the toolbar draws it. */
export type InsertButton = { key: string; label: string; icon: InsertTool['icon']; keys?: string; run: () => void }

export type InsertTools = {
  /** The tools this note offers now, in the order they were registered. */
  buttons: InsertButton[]
  /** Opens the dialog of a tool by its key; false when the note does not offer it now. */
  open: (key: string) => boolean
  /** The dialog of the tool chosen, or nothing. */
  dialog: ReactNode
}

export function useInsertTools(context: Partial<InsertContext> & { noteId: string; sealed: boolean }): InsertTools {
  const { t } = useTranslation()
  const [chosen, setChosen] = useState<InsertTool | null>(null)
  const { editor, head, noteId, sealed } = context
  const offered = editor ? INSERT_TOOLS.filter((tool) => tool.offered({ noteId, editor, head: head ?? null, sealed })) : []
  const offeredKeys = offered.map((tool) => tool.key).join(' ')
  const buttons = useMemo(
    () => offered.map((tool) => ({ key: tool.key, label: tool.label(t), icon: tool.icon, keys: tool.keys, run: () => setChosen(tool) })),
    // The list changes only when other tools are offered or the language changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [offeredKeys, t],
  )
  const open = useCallback(
    (key: string) => {
      const tool = offered.find((candidate) => candidate.key === key)
      if (!tool) return false
      setChosen(tool)
      return true
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [offeredKeys],
  )
  const Dialog = chosen?.Dialog
  const dialog = Dialog && editor ? <Dialog noteId={noteId} editor={editor} head={head ?? null} sealed={sealed} onClose={() => setChosen(null)} /> : null
  return { buttons, open, dialog }
}
