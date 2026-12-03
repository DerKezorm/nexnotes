/**
 * Boards from nexcanvas in notes (verbinden 0.4.0, "Einfügen › Board") dock onto the editor: the tool "Board" beside
 * "Kontakt" and "Link" in the toolbar of a note one may write (never locked, never in the trash), and the board cards
 * (`attachments/NodeView.tsx`). The connection is the module verbinden's card "nexcanvas" under Settings › Connections.
 */
import { LayoutDashboard } from 'lucide-react'

import { INSERT_TOOLS, type InsertTool } from '../editor/noteParts'
import { BoardDialog } from './BoardDialog'

export const BOARD_TOOL: InsertTool = {
  key: 'board',
  label: (t) => t('boards.insert'),
  icon: LayoutDashboard,
  offered: ({ head, sealed }) => Boolean(head?.can_write) && !sealed && !head?.locked && !head?.deleted_at,
  Dialog: BoardDialog,
}

if (!INSERT_TOOLS.includes(BOARD_TOOL)) INSERT_TOOLS.push(BOARD_TOOL)
