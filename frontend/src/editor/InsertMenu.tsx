/**
 * "Einfügen" in the head of an open note: a menu of what features put into the text at the caret (`INSERT_ITEMS`,
 * NOTES-30 "Kontakt …"), each opening its own dialog. The button is there only where an entry is offered: never in a
 * note one may only read or one open locked.
 */
import { Plus } from 'lucide-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { Menu } from '../components/Menu'
import { INSERT_ITEMS, type InsertContext, type InsertItem } from './noteParts'

export function InsertMenu(context: InsertContext) {
  const { t } = useTranslation()
  const button = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  const [chosen, setChosen] = useState<InsertItem | null>(null)
  const offered = INSERT_ITEMS.filter((item) => item.offered(context))
  if (!offered.length && !chosen) return null
  const Dialog = chosen?.Dialog
  return (
    <>
      <button
        type="button"
        ref={button}
        className="nn-btn nn-btn-ghost h-[34px] w-[34px] border-transparent px-0"
        aria-label={t('editor.insert.button')}
        title={t('editor.insert.button')}
        aria-haspopup="menu"
        aria-expanded={open}
        data-testid="note-insert"
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setOpen(!open)}
      >
        <Plus className="h-4 w-4" aria-hidden />
      </button>
      {open && button.current && (
        <Menu anchor={button.current} onClose={() => setOpen(false)} label={t('editor.insert.button')} testId="note-insert-menu">
          {offered.map((item) => (
            <button
              key={item.key}
              type="button"
              role="menuitem"
              className="nn-menu-item"
              data-testid={`note-insert-${item.key}`}
              onClick={() => {
                setOpen(false)
                setChosen(item)
              }}
            >
              <item.icon className="h-4 w-4" aria-hidden />
              {item.label(t)}
            </button>
          ))}
        </Menu>
      )}
      {Dialog && <Dialog {...context} onClose={() => setChosen(null)} />}
    </>
  )
}
