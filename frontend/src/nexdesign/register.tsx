/**
 * Designs from nexdesign in notes (verbinden 0.5.0, "Einfügen › Design", DESIGN-23) dock onto the editor: the tool
 * "Design" beside "Board" in the toolbar of a note one may write (never locked, never in the trash), and the design
 * cards (`attachments/NodeView.tsx`). The connection is the module verbinden's card "nexdesign" under Settings ›
 * Connections.
 */
import { Frame } from 'lucide-react'

import { INSERT_TOOLS, type InsertTool } from '../editor/noteParts'
import { DesignDialog } from './DesignDialog'

export const DESIGN_TOOL: InsertTool = {
  key: 'design',
  label: (t) => t('designs.insert'),
  icon: Frame,
  offered: ({ head, sealed }) => Boolean(head?.can_write) && !sealed && !head?.locked && !head?.deleted_at,
  Dialog: DesignDialog,
}

if (!INSERT_TOOLS.includes(DESIGN_TOOL)) INSERT_TOOLS.push(DESIGN_TOOL)
