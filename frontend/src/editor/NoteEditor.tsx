/**
 * One open note (NOTES-3, NOTES-12): title, the line under it (path, created, changed, by whom, saved), the toolbar,
 * the text, the others in the note, and what the connection says.
 *
 * - Everything is saved as it is typed; "gespeichert" once the room confirmed it, the number of waiting changes while
 *   the connection is away, and an orange bar (NOTES-12 AC-8). Closing the tab with changes waiting asks first (EC-4).
 * - The title is required: leaving inside nexnotes without one asks, with a suggestion from the first words (AC-9),
 *   by a link, an action of the app or the browser's back and forward buttons. A note left with neither title nor
 *   text goes (EC-4); one left otherwise without a title (a closed tab) gets the suggestion with "Titel prüfen"
 *   (AC-10).
 * - Deleting moves the note to the trash and offers "Rückgängig" for ten seconds (AC-6).
 * - Attachments (NOTES-10): "Anhängen" in the head, the area for dropped files, files refused for their size or a full
 *   storage, and the way from the gallery to one of them (`attachments/NoteParts.tsx`).
 * - Beside another note (NOTES-8) only the side used last guards the ways out of the page and names the browser tab;
 *   the other hands its guard to the page (`onGuard`), which asks it before closing that side. The connection comes
 *   from `tabs/live.ts`, which keeps it open while changes still wait and bridges two editors of the same note.
 * - Two notes side by side (NOTES-8, 21.11.2026): the text tools stand once over both sides (`sharedTools.ts`), so
 *   the note hands its editor to the page and keeps only what concerns the whole note, as a small bar at the top right
 *   inside its sheet; no head above the sheet then (fifth review).
 * - A locked note (NOTES-16) has no live room: the room closes with 4423 or the head says `locked`, and the vault's
 *   view (`LOCKED_VIEW`) takes the place, which opens the note in this browser with the same editor (`LiveNote`,
 *   `sealed`).
 */
import { Selection } from '@tiptap/pm/state'
import { useEditor, EditorContent, type Editor } from '@tiptap/react'
import { Ellipsis, WifiOff } from 'lucide-react'
import { useCallback, useContext, useEffect, useId, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useFileDrag, useJumpToAttachment } from '../attachments/hooks'
import { AttachButton, DropHint, RefusalList } from '../attachments/NoteParts'
import { Dialog } from '../components/Dialog'
import { Menu } from '../components/Menu'
import { showNotice } from '../folders/notice'
import { refreshFolders } from '../folders/store'
import { RestoreWatch } from '../history/RestoreWatch'
import { problemText } from '../lib/errors'
import { pageTitle } from '../lib/title'
import { notesApi, notesChanged, type NoteHead } from '../notes/api'
import { addOpenNote, setLeaveGuard, setPopGuard, type LeaveGuard } from '../notes/context'
import { isListPath, keepsNotesOpen, noteOf } from '../notes/workspace'
import { NotePinButton } from '../notes/list/EditorMarks'
import { NotifyBell, useJumpToChange, useViewing } from '../notify'
import { useAuth } from '../state/auth'
import { acquireProvider, othersOpen, releaseProvider } from '../tabs/live'
import { noteInUse, noteLeftEmpty } from '../tabs/open'
import { noteTitle } from '../tabs/meta'
import './editor.css'
import { bodyIsEmpty, editorExtensions, editorProps, safeHref } from './extensions'
import { presenceFromAwareness, presenceUser, type Presence } from './presence'
import { PresenceBar } from './PresenceBar'
import { NoteProvider, type EditorConnection, type LiveStatus } from './provider'
import { LOCKED_VIEW, NOTE_HEAD_PARTS } from './noteParts'
import { useNoteMenu } from './NoteMenu'
import { cleanTitle, suggestTitle } from './title'
import { whenText } from './when'
import { TitleField, type TitleFieldHandle } from './TitleField'
import { Outline } from './Outline'
import { JumpBar } from './JumpBar'
import { headingAnchors, jumpAnchor, noteHref, noteLink } from './schema.mjs'
import { linkText, ownNoteAddress } from './notelinks'
import { useNoteArrival } from './noteArrival'
import { Backlinks } from '../notelinks/Backlinks'
import { noteLinksApi, placeOf, type FoundNote, type Heading } from '../notelinks/api'
import { SelectionBar } from './SelectionBar'
import { TableControls } from './TableControls'
import { TitleIcon } from './TitleIcon'
import { paperOf } from './paper'
import { OutlineToggleContext, outlineFits, useOutlineShown, type OutlineToggle } from './outlineData'
import { TEXT_MAX, useTextWidth } from './textWidth'
import { Toolbar } from './Toolbar'
import { NoteViewTools } from './NoteViewTools'
import { useInsertTools } from './InsertTools'
import { SharedToolsContext } from './sharedTools'
import { Segment } from '../vendor/nexui'

type Props = {
  noteId: string
  /** Just made: the cursor goes into the title (AC-1). */
  fresh?: boolean
  /** After deleting: where to go (the list by default). */
  onDeleted?: () => void
  /** The note on the side used last (the only one, without a second side): it guards leaving the page and names the
   * browser tab. True by default. */
  guarded?: boolean
  /** Hands the editor's guard to the page, to be asked before this side closes (NOTES-8). */
  onGuard?: (guard: LeaveGuard | null) => void
  /** More in the bar of a note that stopped (the way to the trash, closing the tab). */
  stoppedExtra?: (status: LiveStatus) => ReactNode
  /** The sharing of the open note ended (NOTES-13 AC-5): the sentence that names who ended it, for the side that shows
   * "no longer available" in the editor's place a moment later (NOTES-8 EC-6). */
  onEnded?: (said: string) => void
  /** Brings this note's side to the front (beside another note): "New note" takes a quite empty note there too. */
  reveal?: () => void
}

/** Leaving a note runs a moment later: React's strict mode unmounts and mounts again at once, which is no leaving. */
const leaving = new Map<string, ReturnType<typeof setTimeout>>()

/** Below this width of the sheet the line under the title keeps to the folder, "geändert …" and the saving, which then
 * stay on one or two lines instead of three (fifth review: a sheet of 380 px beside a second note). */
export const NARROW_SHEET = 560

export function NoteEditor(props: Props) {
  return <OneNote key={props.noteId} {...props} />
}

/** The live editor, or the locked note's view (NOTES-16) once the room or the head says the note is locked. */
function OneNote(props: Props) {
  const [locked, setLocked] = useState(false)
  const [round, setRound] = useState(0)
  if (locked) {
    const onUnlocked = () => {
      setLocked(false)
      setRound((value) => value + 1)
    }
    if (LOCKED_VIEW.render) return <>{LOCKED_VIEW.render({ ...props, onUnlocked })}</>
    return <LockedPlaceholder />
  }
  return <LiveConnection key={round} {...props} onLocked={() => setLocked(true)} />
}

function LockedPlaceholder() {
  const { t } = useTranslation()
  return (
    <p className="p-6 text-sm text-mist-400" data-testid="note-locked">
      {t('noteList.locked')}
    </p>
  )
}

function LiveConnection(props: Props & { onLocked: () => void }) {
  const { noteId } = props
  const [provider, setProvider] = useState<NoteProvider | null>(null)
  useEffect(() => {
    const made = acquireProvider(noteId)
    setProvider(made)
    return () => {
      releaseProvider(made)
      setProvider(null)
    }
  }, [noteId])
  if (!provider) return null
  return <LiveNote {...props} provider={provider} />
}

/** Room the caret keeps to the edges of the visible text when the editor scrolls it into view: below, the height of the
 * phone's formatting bar above the keyboard and a little more (NOTES-23 EC-2). */
const CARET_ROOM = { top: 16, bottom: 80, left: 0, right: 0 }

function useKeyboardInset(): number {
  const [inset, setInset] = useState(0)
  useEffect(() => {
    const viewport = window.visualViewport
    if (!viewport) return
    const update = () => setInset(Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop))
    update()
    viewport.addEventListener('resize', update)
    viewport.addEventListener('scroll', update)
    return () => {
      viewport.removeEventListener('resize', update)
      viewport.removeEventListener('scroll', update)
    }
  }, [])
  return inset
}

/** One note in the editor. `provider` is the live room's connection, or (`sealed`) a locked note's opened in this
 * browser (NOTES-16); then nothing of it goes to the server but encrypted, and what needs the server to read the text
 * (a copy, the export, the suggested title) is not offered. */
export function LiveNote({ provider, noteId, fresh, onDeleted, guarded = true, onGuard, stoppedExtra, onEnded, reveal, sealed = false, onLocked }: Props & { provider: EditorConnection; sealed?: boolean; onLocked?: () => void }) {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const here = useLocation().pathname
  const { me } = useAuth()
  const myId = me?.id ?? 0
  const myName = me?.display_name || me?.name || ''
  const [head, setHead] = useState<NoteHead | null>(null)
  const [problem, setProblem] = useState('')
  // The title the document has now (the same note on the other side, a parked connection): never "" for a moment,
  // which would ask for a title on leaving and show "Ohne Titel" in the tab (NOTES-8 EC-1).
  const [title, setTitle] = useState(() => provider.doc.getText('title').toString())
  const [askLeave, setAskLeave] = useState<null | (() => void)>(null)
  const [linkOpen, setLinkOpen] = useState(false)
  // A tool that puts something at the caret (a contact, NOTES-30) by its key in the text; set once the editor is there.
  const openInsert = useRef<(key: string) => boolean>(() => false)
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const [textWidth] = useTextWidth()
  const [outlineShown, setOutlineShown] = useOutlineShown()
  // The free width of this note's side: the outline stands beside the text only where there is room (AC-15).
  const [paneWidth, setPaneWidth] = useState(0)
  const paneObserver = useRef<ResizeObserver | null>(null)
  const measurePane = useCallback((element: HTMLDivElement | null) => {
    paneObserver.current?.disconnect()
    paneObserver.current = null
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setPaneWidth(Math.floor(entry.contentRect.width)))
    observer.observe(element)
    paneObserver.current = observer
  }, [])
  // The outline as a column where the side has room for it beside the text at its narrowest, otherwise a panel over
  // the text that the button opens for the moment (third review). Pressed means: on the screen.
  const outlineColumn = outlineFits(paneWidth)
  const [outlinePanel, setOutlinePanel] = useState(false)
  if (outlineColumn && outlinePanel) setOutlinePanel(false)
  const outlineId = useId()
  const outlineToggle: OutlineToggle = {
    id: outlineId,
    shown: outlineColumn ? outlineShown : outlinePanel,
    toggle: () => (outlineColumn ? setOutlineShown(!outlineShown) : setOutlinePanel(!outlinePanel)),
  }
  // The height of the note's head, which stays at the top while the note scrolls: the outline stands below it.
  const [headHeight, setHeadHeight] = useState(0)
  const headObserver = useRef<ResizeObserver | null>(null)
  const measureHead = useCallback((element: HTMLDivElement | null) => {
    headObserver.current?.disconnect()
    headObserver.current = null
    // Beside a second note there is no head above the sheet: nothing stays at the top of the side then.
    if (!element) setHeadHeight(0)
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => setHeadHeight(element.offsetHeight))
    observer.observe(element)
    headObserver.current = observer
  }, [])
  const titleField = useRef<TitleFieldHandle>(null)
  const sheet = useRef<HTMLElement>(null)
  // The sheet's width: a narrow one says less in the line under the title (fifth review).
  const [sheetWidth, setSheetWidth] = useState(0)
  useEffect(() => {
    const element = sheet.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setSheetWidth(Math.floor(entry.borderBoxSize?.[0]?.inlineSize ?? entry.contentRect.width)))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const narrowSheet = sheetWidth > 0 && sheetWidth < NARROW_SHEET
  const titleRef = useRef(title)
  const deleted = useRef(false)
  const titleAtSync = useRef<string | null>(null)
  const inset = useKeyboardInset()

  const live = useSyncExternalStore(
    (listener) => provider.subscribe(listener),
    () => `${provider.status}|${provider.pending}|${provider.synced}`,
  )
  const [status, pendingText] = live.split('|')
  const pending = Number(pendingText)

  const loadHead = useCallback(() => {
    notesApi
      .get(noteId)
      .then((found) => {
        setHead(found)
        setProblem('')
      })
      .catch((error) => setProblem(problemText(error)))
  }, [noteId])
  useEffect(loadHead, [loadHead])

  // Changes of others: the head follows ("geändert … von Anna", AC-9), a moment later.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | null = null
    const later = () => {
      if (timer) clearTimeout(timer)
      timer = setTimeout(loadHead, 1500)
    }
    const onUpdate = (_update: Uint8Array, origin: unknown) => {
      if (origin === provider) later()
    }
    provider.doc.on('update', onUpdate)
    return () => {
      provider.doc.off('update', onUpdate)
      if (timer) clearTimeout(timer)
    }
  }, [provider, loadHead])

  // What is no change of the text (the paper, AC-17) comes with the head: read again every 5 s while the page is seen.
  useEffect(() => {
    const timer = setInterval(() => {
      if (document.visibilityState !== 'hidden') loadHead()
    }, 5000)
    return () => clearInterval(timer)
  }, [loadHead])

  // Own changes confirmed: the head says "geändert gerade eben".
  useEffect(() => {
    if (status !== 'online' || pending > 0) return
    const timer = setTimeout(loadHead, 1000)
    return () => clearTimeout(timer)
  }, [status, pending, loadHead])

  const presenceInfo = useSyncExternalStore(
    (listener) => {
      provider.awareness.on('change', listener)
      return () => provider.awareness.off('change', listener)
    },
    () => JSON.stringify(presenceFromAwareness(provider.awareness, myId)),
  )
  const presence = JSON.parse(presenceInfo) as Presence

  const stopped = ['gone', 'forbidden', 'tooLarge', 'broken', 'locked'].includes(status)

  // Locked in the vault (NOTES-16), here or on another device: the locked note's view takes over.
  const headLocked = Boolean(head?.locked)
  useEffect(() => {
    if (!sealed && onLocked && (status === 'locked' || headLocked)) onLocked()
  }, [sealed, onLocked, status, headLocked])
  const editable = !stopped && (head?.can_write ?? true)
  // A member who only reads gets no toolbar at all (NOTES-13 AC-4).
  const writable = head?.can_write ?? true
  // Writing became reading while the note is open (NOTES-13 AC-5): said once.
  const wrote = useRef<boolean | null>(null)
  useEffect(() => {
    if (!head) return
    if (wrote.current === true && !head.can_write && !head.deleted_at && head.owner && head.owner.id !== myId)
      showNotice({ text: t('shares.nowRead', { name: head.owner.name }) })
    wrote.current = head.can_write
  }, [head, myId, t])

  const extensions = useMemo(
    () =>
      editorExtensions({
        doc: provider.doc,
        provider,
        me: presenceUser(myId, myName, me?.avatar ?? null),
        t,
        placeholder: t('editor.placeholder'),
        hooks: { onLink: () => setLinkOpen(true), onInsert: (key) => openInsert.current(key) },
        noteId,
      }),
    // The editor is made once per note; the language of its few words follows on the next note.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [provider],
  )
  // The caret keeps clear of the phone's bar above the keyboard while typing (NOTES-23 EC-2).
  const editor = useEditor({ extensions, editorProps: { ...editorProps, scrollMargin: CARET_ROOM, scrollThreshold: CARET_ROOM, attributes: { 'aria-label': t('editor.textLabel'), class: 'nn-prose', 'data-testid': 'note-body' } } }, [extensions])

  useEffect(() => {
    if (editor && editor.isEditable !== editable) editor.setEditable(editable)
  }, [editor, editable])

  // The tools beside "Link" that this note offers now (a contact, NOTES-30), with the dialog of the one chosen.
  const inserts = useInsertTools({ noteId, editor: editor ?? undefined, head, sealed })
  openInsert.current = inserts.open

  // Beside a second note the page draws the text tools once over both sides; this note hands it its editor.
  const toolsSlot = useContext(SharedToolsContext)
  const openLink = useCallback(() => setLinkOpen(true), [])
  useEffect(() => {
    if (!toolsSlot || !editor) return
    toolsSlot.register({ editor, onLink: openLink, writable, inserts: inserts.buttons })
    return () => toolsSlot.register(null)
  }, [toolsSlot, editor, openLink, writable, inserts.buttons])

  const canAttach = editable && Boolean(head?.can_write)
  const dragging = useFileDrag(sheet, canAttach)
  useJumpToAttachment(Boolean(editor) && provider.synced)
  // Notifications (NOTES-14): opened at the line a notification named (AC-5); none here while it is in view (AC-9).
  useJumpToChange(editor, Boolean(editor) && provider.synced)
  // Links between notes (NOTES-33 AC-3, AC-5): the place the way here asked for.
  useNoteArrival(editor, noteId, Boolean(editor) && provider.synced)
  useViewing(noteId, guarded)

  useEffect(() => {
    if (provider.synced && titleAtSync.current === null) titleAtSync.current = provider.doc.getText('title').toString()
  }, [live, provider])

  const shownTitle = cleanTitle(title)
  useEffect(() => {
    if (guarded) document.title = pageTitle(shownTitle || t('notes.untitled'))
  }, [guarded, shownTitle, t])
  // The tab shows the title as it is typed.
  useEffect(() => {
    if (provider.synced) noteTitle(noteId, shownTitle)
  }, [noteId, shownTitle, provider.synced])

  const onTitle = useCallback((value: string) => {
    titleRef.current = value
    setTitle(value)
  }, [])

  // --- leaving --------------------------------------------------------------------------------------------------

  const needsTitle = useCallback(() => !deleted.current && !cleanTitle(titleRef.current) && !bodyIsEmpty(editor), [editor])

  const guard = useCallback<LeaveGuard>(
    (proceed) => {
      if (!needsTitle()) return false
      setAskLeave(() => proceed)
      return true
    },
    [needsTitle],
  )

  useEffect(() => {
    if (!onGuard) return
    onGuard(guard)
    return () => onGuard(null)
  }, [onGuard, guard])

  // "New note" asks the open notes whether one is still quite empty and where it lies.
  const headFolder = head?.folder_id ?? ''
  useEffect(() => {
    if (!headFolder) return
    return addOpenNote({
      noteId,
      folderId: headFolder,
      guarded,
      isBlank: () => !cleanTitle(titleRef.current) && Boolean(editor && bodyIsEmpty(editor)),
      focusTitle: () => {
        if (guarded || !reveal) return titleField.current?.focus()
        // The other side (or the one the switcher hides): to the front first, then into its title.
        reveal()
        requestAnimationFrame(() => titleField.current?.focus())
      },
    })
  }, [guarded, headFolder, noteId, editor, reveal])

  // Leaving the note: the editor goes (another note, a tab closed, the page left).
  useEffect(() => {
    const pendingLeave = leaving.get(noteId)
    if (pendingLeave) {
      clearTimeout(pendingLeave)
      leaving.delete(noteId)
    }
    noteInUse(noteId)
    return () => {
      const emptyTitle = !cleanTitle(titleRef.current)
      const emptyBody = bodyIsEmpty(editor)
      // The same note still open on the other side: it is not left. A locked note is never tidied by the server.
      if (sealed || deleted.current || !emptyTitle || !provider.synced) return
      if (provider instanceof NoteProvider && othersOpen(provider) > 0) return
      if (emptyBody) noteLeftEmpty(noteId)
      leaving.set(
        noteId,
        setTimeout(() => {
          leaving.delete(noteId)
          // Neither title nor text: nothing stays (EC-4), not even its tab: the tabs close it once its head says it is
          // gone (`TabbedNotes`, fifth review). Text without a title: the suggestion, to be checked (AC-10).
          const done = emptyBody ? notesApi.discard(noteId) : notesApi.suggestTitle(noteId)
          void done
            .then(() => {
              notesChanged()
              void refreshFolders()
            })
            .catch(() => undefined)
        }, 50),
      )
    }
  }, [noteId, editor, provider, sealed])

  // The ways out of the page ask the note on the side used last.
  useEffect(() => {
    if (!guarded) return
    setLeaveGuard(guard)
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
      const anchor = (event.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null
      if (!anchor || anchor.target === '_blank' || editor?.view.dom.contains(anchor)) return
      const url = new URL(anchor.href, window.location.href)
      if (url.origin !== window.location.origin || url.pathname === here) {
        // The same address, or another note beside the same list: only the latter leaves this note.
        if (url.pathname !== here || !isListPath(url.pathname)) return
      }
      if (noteOf(url.pathname, url.search) === noteId) return
      // Another list on a wider screen: the note stays open in its tab, nothing to ask (NOTES-8 AC-9).
      if (keepsNotesOpen(url.pathname + url.search)) return
      if (!needsTitle()) return
      event.preventDefault()
      event.stopPropagation()
      setAskLeave(() => () => navigate(url.pathname + url.search + url.hash))
    }
    document.addEventListener('click', onClick, true)
    // The browser's back and forward buttons ask too (`setPopGuard`): the step is taken back before the router sees
    // it, and only "Vorschlag übernehmen" makes the step the browser was asked for.
    const entry = window.history.state as { idx?: number } | null
    let returning = false
    setPopGuard((event) => {
      if (!event.isTrusted) return false // goTo() of the app's own actions, which asked before
      if (returning) {
        returning = false
        return true
      }
      // Back to another list: the tabs stay, and with them this note.
      if (keepsNotesOpen(window.location.pathname + window.location.search)) return false
      if (!needsTitle()) return false
      const target = (event.state as { idx?: number } | null)?.idx
      const delta = typeof target === 'number' && typeof entry?.idx === 'number' ? target - entry.idx : -1
      if (delta === 0) return false
      returning = true
      window.history.go(-delta)
      setAskLeave(() => () => window.history.go(delta))
      return true
    })
    return () => {
      setLeaveGuard(null)
      document.removeEventListener('click', onClick, true)
      setPopGuard(null)
    }
  }, [guarded, guard, editor, needsTitle, navigate, here, noteId])

  // Closing the tab while changes wait: the browser asks (NOTES-12 EC-4).
  useEffect(() => {
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (provider.pending > 0) {
        event.preventDefault()
        event.returnValue = ''
      }
    }
    window.addEventListener('beforeunload', beforeUnload)
    return () => window.removeEventListener('beforeunload', beforeUnload)
  }, [provider])

  // The list shows the new title soon after it was typed.
  useEffect(() => {
    const timer = setTimeout(notesChanged, 2500)
    return () => clearTimeout(timer)
  }, [title])

  // --- actions --------------------------------------------------------------------------------------------------

  const noteMenu = useNoteMenu({
    noteId,
    head,
    sealed,
    myId,
    title: shownTitle,
    onHead: setHead,
    onProblem: setProblem,
    onDeleting: (going) => {
      deleted.current = going
    },
    onDeleted: () => {
      if (onDeleted) onDeleted()
      else navigate('/')
    },
    onShared: loadHead,
  })

  const titleOk = async () => {
    setMenuOpen(false)
    try {
      setHead(await notesApi.titleOk(noteId))
      notesChanged()
    } catch (error) {
      setProblem(problemText(error))
    }
  }

  const restore = async () => {
    try {
      await notesApi.restore(noteId)
      notesChanged()
      void refreshFolders()
      loadHead()
      provider.retryNow()
    } catch (error) {
      setProblem(problemText(error))
    }
  }

  // --- what it says ---------------------------------------------------------------------------------------------

  const lang = i18n.language
  const titleCheck = Boolean(head?.title_check) && (titleAtSync.current === null || cleanTitle(title) === cleanTitle(titleAtSync.current))
  const path = head?.path.map((step) => (step.inbox ? t('notes.inbox') : step.name)).join(' › ') ?? ''
  // The path leads to its folder's list; beside the notes only the list changes (NOTES-8 AC-9). Not for a note shared
  // by someone else: their folders are not this account's.
  const shared = Boolean(head?.owner && head.owner.id !== myId)
  const lastStep = head && !shared ? head.path[head.path.length - 1] : undefined
  const pathTarget = lastStep ? (lastStep.inbox ? '/inbox' : `/folder/${encodeURIComponent(lastStep.id)}`) : null
  const changedBy = head?.updated_by && head.updated_by.id !== myId ? head.updated_by.name : ''
  const sharedMark = shared && head?.owner
    ? t(head.level === 'edit' ? 'shares.mark.fromWrite' : 'shares.mark.fromRead', { name: head.owner.name })
    : head?.shared_with?.length
      ? t('shares.mark.with', { names: head.shared_with.join(', ') })
      : ''
  const stoppedText = status === 'forbidden' && shared && head?.owner
    ? t('shares.ended', { title: shownTitle || head.title || t('notes.untitled'), name: head.owner.name })
    : t(`editor.stopped.${status}`)
  const ended = status === 'forbidden' && shared && head?.owner ? stoppedText : ''
  useEffect(() => {
    if (ended) onEnded?.(ended)
  }, [ended, onEnded])
  let saved: { text: string; tone: string }
  if (stopped) saved = { text: '', tone: '' }
  else if (pending > 0 && status !== 'online') saved = { text: t('editor.waiting', { count: pending }), tone: 'text-warn-500' }
  else if (pending > 0) saved = { text: t('editor.saving'), tone: 'text-mist-500' }
  else if (status === 'online') saved = { text: t('editor.saved'), tone: 'text-ok-500' }
  else saved = { text: t('editor.connecting'), tone: 'text-mist-500' }

  // The note's own buttons (the whole note, not its text): at the right of the toolbar in the head of a note alone; beside
  // a second note a small quiet bar at the top right of the sheet, symbols only, breaking into further rows at the
  // right on a narrow sheet instead of being cut off (NOTES-3 EC-11, fifth review).
  const noteTools = (
    <div
      className={'flex items-center ' + (toolsSlot ? 'min-w-0 flex-wrap justify-end gap-0.5' : 'ml-auto shrink-0 gap-3')}
      role={toolsSlot ? 'group' : undefined}
      aria-label={toolsSlot ? t('editor.tools.noteTools') : undefined}
      data-testid="note-tools"
    >
      {toolsSlot && <NoteViewTools />}
      {editor && NOTE_HEAD_PARTS.map((Part, index) => <Part key={index} noteId={noteId} editor={editor} head={head} sealed={sealed} />)}
      {editor && canAttach && <AttachButton editor={editor} noteId={noteId} iconOnly={Boolean(toolsSlot)} immich={!sealed} />}
      <PresenceBar presence={presence} />
      <NotePinButton noteId={noteId} head={head} />
      {head && <NotifyBell noteId={noteId} on={Boolean(head.notify)} shared={Boolean(head.owner && head.owner.id !== myId) || Boolean(head.shared_with?.length)} />}
      <span className="relative">
        <button
          type="button"
          className="nn-btn nn-btn-ghost h-[34px] w-[34px] border-transparent px-0"
          aria-label={t('editor.more')}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
          data-testid="note-menu"
          ref={menuButton}
          onClick={() => setMenuOpen(!menuOpen)}
        >
          <Ellipsis className="h-4 w-4" aria-hidden />
        </button>
        {menuOpen && (
          <Menu anchor={menuButton.current!} onClose={() => setMenuOpen(false)} label={t('editor.more')} testId="note-menu-panel">
            {titleCheck && (
              <button type="button" role="menuitem" className="nn-menu-item" onClick={() => void titleOk()}>
                {t('notes.titleOk')}
              </button>
            )}
            {noteMenu.entries(() => setMenuOpen(false))}
          </Menu>
        )}
      </span>
    </div>
  )

  const suggestion = suggestTitle(editor?.state.doc.textBetween(0, editor.state.doc.content.size, '\n', '\n') ?? '') || t('editor.leave.fallback', { date: new Date().toLocaleDateString(lang) })

  return (
    <OutlineToggleContext.Provider value={outlineToggle}>
    <div className="flex min-h-full flex-col" data-testid="note-editor" data-status={status} style={{ '--nn-head-h': `${headHeight}px` } as CSSProperties}>
      {!sealed && <RestoreWatch noteId={noteId} doc={provider.doc} origin={provider} />}
      {status === 'offline' && (
        <div role="status" data-testid="offline-bar" className="flex items-center gap-2.5 px-5 py-2.5 text-[13.5px] font-medium text-warn-500" style={{ background: 'rgb(251 146 60 / 0.14)' }}>
          <WifiOff className="h-4 w-4 shrink-0" aria-hidden />
          {t('editor.offline')}
        </div>
      )}
      {stopped && (
        <div role="alert" data-testid="stopped-bar" className="flex flex-wrap items-center gap-3 px-5 py-2.5 text-[13.5px] font-medium text-warn-500" style={{ background: 'rgb(251 146 60 / 0.14)' }}>
          <span>{stoppedText}</span>
          {stoppedExtra?.(status as LiveStatus)}
          {status === 'gone' && head?.can_write && (
            <button type="button" className="nn-btn nn-btn-ghost h-8 px-3" onClick={() => void restore()}>
              {t('editor.restore')}
            </button>
          )}
        </div>
      )}
      {/* The toolbar takes what is left, in one row or two (only beyond two rows "More"); the others and the note's
          buttons are never cut off (NOTES-12 AC-5). Not even "More" beside them (a narrow side with someone else in
          the note): they go below the tools. It stays at the top of the side's one scroll area while the text scrolls
          (third review); title, path and info scroll away. On a phone the tools sit above the keyboard instead. */}
      {!toolsSlot && (
      <div
        ref={measureHead}
        className="@container flex flex-wrap items-center gap-3 border-b border-ink-700 px-4 py-2 md:sticky md:top-0 md:z-20 md:bg-ink-950 md:px-5"
        data-testid="editor-head"
      >
        <div className="hidden min-w-[34px] flex-1 basis-0 md:block">{editor && writable && <Toolbar editor={editor} onLink={openLink} inserts={inserts.buttons} />}</div>
        {noteTools}
      </div>
      )}

      {/* The sheet: the note's own surface on the page (white on nex gray in light, a step lighter in dark), as wide as
          the text width says; a paper pattern is its background. The outline's column stands right beside it, 24 px
          away, and the two are centred together in the side (fourth review: no auto margins on the sheet, which would
          push the column to the side's far edge). */}
      <div ref={measurePane} className="relative flex min-h-0 w-full flex-1 items-start justify-center md:gap-6 md:px-6 md:pt-5 md:pb-8" data-testid="note-pane">
      <article
        ref={sheet}
        className="nn-sheet relative flex w-full min-w-0 flex-1 flex-col gap-3 self-stretch bg-ink-850 px-5 pt-6 pb-28 md:rounded-[14px] md:border md:border-ink-700 md:px-10 md:pb-10 md:shadow-[0_1px_3px_rgb(0_0_0/0.08),0_8px_24px_-12px_rgb(0_0_0/0.18)]"
        style={{ maxWidth: TEXT_MAX[textWidth] ?? 'none' }}
        data-testid="note-page"
        data-width={textWidth}
      >
        {/* The head of the sheet: the symbol and the title, which breaks into further lines and is never cut off. Beside a
            second note the sheet's own small bar stands at its right, or above it at the right where the sheet is too
            narrow for both in one row (the row wraps upwards). It moves with the sheet: kept in sight while the text
            scrolls, it would need a strip of its own over the text, the row the fifth review wanted gone; the text
            tools that writing needs stay in sight in the bar over both sides. */}
        {/* `wrap-reverse` turns the cross axis round: `items-end` puts both at the top of their row. */}
        <div className="flex flex-wrap-reverse items-end gap-x-3 gap-y-2" data-testid="sheet-head">
        <div className="group flex min-w-0 flex-[1_1_14rem] items-start gap-1.5">
        {head && (
          <TitleIcon
            icon={head.icon ?? ''}
            color={head.color ?? ''}
            editable={Boolean(head.can_write) && editable}
            onChange={(icon) => {
              setHead({ ...head, icon })
              notesApi.setIcon(noteId, icon).then(setHead, (error) => setProblem(problemText(error)))
              notesChanged()
            }}
          />
        )}
        <TitleField
          ref={titleField}
          doc={provider.doc}
          editable={editable}
          autoFocus={fresh}
          onValue={onTitle}
          invalid={askLeave !== null}
          describedBy={askLeave ? 'nn-title-required' : undefined}
          onEnter={() => focusTextStart(editor)}
        />
        </div>
        {toolsSlot && (
          <div className="ml-auto flex max-w-full min-w-0" data-testid="sheet-tools">
            {noteTools}
          </div>
        )}
        </div>
        {askLeave && (
          <span id="nn-title-required" className="-mt-1 text-[13px] font-medium text-bad-500">
            {t('editor.titleRequired')}
          </span>
        )}
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[12.5px] text-mist-500" data-testid="note-meta">
          {path && (pathTarget ? (
            <Link to={pathTarget} className="hover:text-accent-400 hover:underline" data-testid="note-path">
              {path}
            </Link>
          ) : (
            <span data-testid="note-path">{path}</span>
          ))}
          {head && (
            <>
              {path && <span aria-hidden>·</span>}
              {/* A narrow sheet (below 560 px) says only the folder, "geändert …" and the saving: the date it was made
                  goes into the tooltip of "geändert", in full (fifth review). */}
              {!narrowSheet && (
                <>
                  <span data-testid="note-created">{t('editor.meta.created', { date: new Date(head.created_at).toLocaleDateString(lang) })}</span>
                  <span aria-hidden>·</span>
                </>
              )}
              <span data-testid="note-changed" title={narrowSheet ? t('editor.meta.created', { date: new Date(head.created_at).toLocaleString(lang) }) : undefined}>
                {changedBy
                  ? t('editor.meta.changedBy', { when: whenText(head.updated_at, lang, t), name: changedBy })
                  : t('editor.meta.changed', { when: whenText(head.updated_at, lang, t) })}
              </span>
            </>
          )}
          {sharedMark && (
            <>
              <span aria-hidden>·</span>
              <span className="rounded-md bg-ink-800 px-1.5 py-0.5 text-mist-300" data-testid="note-shared-mark">
                {sharedMark}
              </span>
            </>
          )}
          {saved.text && (
            <>
              <span aria-hidden>·</span>
              <span className={saved.tone} data-testid="note-saved" aria-live="polite">
                {saved.text}
              </span>
            </>
          )}
          {titleCheck && (
            <>
              <span aria-hidden>·</span>
              <span className="rounded-md bg-accent-wash px-1.5 py-0.5 text-accent-400" data-testid="title-check">
                {t('notes.titleCheck')}
              </span>
              <button type="button" className="nn-btn nn-btn-quiet text-[12.5px]" onClick={() => void titleOk()} data-testid="title-ok">
                {t('notes.titleOk')}
              </button>
            </>
          )}
        </div>
        {problem && <p className="text-sm text-bad-500">{problem}</p>}
        <div className="nn-paper mt-1 flex flex-1 flex-col" data-paper={paperOf(head?.paper)} data-testid="note-paper">
          <EditorContent editor={editor} className="nn-editor flex-1" />
              {!sealed && <Backlinks note={noteId} />}
        </div>
            {editor && <JumpBar editor={editor} bottom={writable ? inset : 0} />}
        {editor && writable && <SelectionBar editor={editor} onLink={() => setLinkOpen(true)} headHeight={headHeight} />}
        {editor && dragging && <DropHint editor={editor} noteId={noteId} />}
        <RefusalList noteId={noteId} />
        {editor && <TableControls editor={editor} frame={sheet} />}
      </article>
      {editor && (outlineColumn ? outlineShown : outlinePanel) && (
        <Outline
          editor={editor}
          panel={outlineColumn ? undefined : { onClose: () => setOutlinePanel(false), toggleId: outlineId }}
          info={[
            ...(path ? [{ label: t('editor.outline.folder'), text: path }] : []),
            ...(head
              ? [
                  { label: t('editor.outline.created'), text: new Date(head.created_at).toLocaleString(lang) },
                  { label: t('editor.outline.changed'), text: changedBy ? `${new Date(head.updated_at).toLocaleString(lang)} · ${changedBy}` : new Date(head.updated_at).toLocaleString(lang) },
                ]
              : []),
          ]}
        />
      )}
      </div>

      {editor && writable && (
        <div className="fixed inset-x-0 z-30 md:hidden" style={{ bottom: inset }}>
          <Toolbar editor={editor} onLink={() => setLinkOpen(true)} inserts={inserts.buttons} compact />
        </div>
      )}

      {linkOpen && editor && <LinkDialog editor={editor} onClose={() => setLinkOpen(false)} self={noteId} />}
      {inserts.dialog}
      {noteMenu.dialogs}
      {askLeave && (
        <LeaveDialog
          suggestion={suggestion}
          onTake={async () => {
            const proceed = askLeave
            try {
              // Seen and taken: a title like a typed one, no "Titel prüfen".
              await notesApi.suggestTitle(noteId, suggestion, true)
              titleRef.current = suggestion
              notesChanged()
              setAskLeave(null)
              proceed()
            } catch (error) {
              setProblem(problemText(error))
              setAskLeave(null)
            }
          }}
          onType={() => {
            setAskLeave(null)
            requestAnimationFrame(() => titleField.current?.focus())
          }}
        />
      )}
    </div>
    </OutlineToggleContext.Provider>
  )
}

/** Enter in the title: the cursor at the start of the text, focus and selection in the same tick (AC-1). Tiptap's
 * `focus()` waits for the next frame, and a key typed at once would still land in the title. */
function focusTextStart(editor: Editor | null): void {
  if (!editor || editor.isDestroyed) return
  const { view } = editor
  view.dispatch(view.state.tr.setSelection(Selection.atStart(view.state.doc)).scrollIntoView())
  view.focus()
}

function LeaveDialog({ suggestion, onTake, onType }: { suggestion: string; onTake: () => void; onType: () => void }) {
  const { t } = useTranslation()
  return (
    <Dialog title={t('editor.leave.title')} onClose={onType}>
      <div className="flex flex-col gap-3.5" data-testid="leave-dialog">
        <p className="text-sm leading-relaxed text-mist-400">{t('editor.leave.text')}</p>
        <div className="flex flex-col gap-1 rounded-[10px] border border-ink-700 bg-ink-900 px-3.5 py-3">
          <span className="text-xs text-mist-500">{t('editor.leave.suggestion')}</span>
          <span className="text-[15px] font-semibold text-mist-100" data-testid="leave-suggestion">
            {suggestion}
          </span>
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-ghost" onClick={onTake} data-testid="leave-take">
            {t('editor.leave.take')}
          </button>
          <button type="button" className="nn-btn nn-btn-accent" onClick={onType} data-testid="leave-type">
            {t('editor.leave.type')}
          </button>
        </div>
        <p className="text-[12.5px] text-mist-500">{t('editor.leave.hint')}</p>
      </div>
    </Dialog>
  )
}

type LinkKind = 'place' | 'address' | 'note'

/** A link on the selection, or a new one with the address as its text; only http, https and mailto (EC-8), or a
 * heading of this note (NOTES-32 AC-1): picked under "Stelle in dieser Notiz", or typed as `#anchor`; or another note
 * (NOTES-33 AC-1). One kind at a time, chosen at the top; an existing link opens on its own kind. */
export function LinkDialog({ editor, onClose, self }: { editor: Editor; onClose: () => void; self?: string }) {
  const { t } = useTranslation()
  const [href, setHref] = useState<string>(() => (editor.getAttributes('link').href as string | undefined) ?? '')
  // NOTES-33 AC-1: another note, found by its title; picked, its headings.
  const [query, setQuery] = useState('')
  const [notes, setNotes] = useState<FoundNote[]>([])
  const [picked, setPicked] = useState<{ note: FoundNote; headings: Heading[] } | null>(null)
  useEffect(() => {
    let current = true
    const timer = setTimeout(() => {
      noteLinksApi
        .find(query.trim(), 8)
        .then((answer) => {
          if (current) setNotes(answer.notes.filter((note) => note.id !== self))
        })
        .catch(() => {})
    }, 150)
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [query, self])
  const pick = (note: FoundNote) => {
    noteLinksApi
      .headings(note.id)
      .then((answer) => setPicked({ note, headings: answer.headings }))
      .catch(() => setPicked({ note, headings: [] }))
  }
  const toNote = (note: FoundNote, heading: Heading | null) =>
    apply(noteHref(window.location.origin, note.id, heading?.anchor ?? null), linkText(note.title || t('notes.untitled'), heading?.text))
  const linked = noteLink(href)
  const [invalid, setInvalid] = useState(false)
  const places = useMemo(
    () => headingAnchors(editor.state.doc).map((heading) => ({ anchor: heading.anchor, text: heading.node.textContent.trim(), level: Number(heading.node.attrs.level) || 1 })),
    [editor],
  )
  const current = jumpAnchor(href)
  // Which kind of link the dialog shows: an existing link opens on its own kind, a new one on the address.
  const [kind, setKind] = useState<LinkKind>(() => (current !== null && href.startsWith('#') ? 'place' : linked ? 'note' : 'address'))
  const apply = (target: string, text: string = target) => {
    const { empty } = editor.state.selection
    if (empty && !editor.isActive('link')) editor.chain().focus().insertContent({ type: 'text', text, marks: [{ type: 'link', attrs: { href: target } }] }).run()
    else editor.chain().focus().extendMarkRange('link').setLink({ href: target }).run()
    onClose()
  }
  const save = () => {
    const value = href.trim()
    if (!value) {
      editor.chain().focus().extendMarkRange('link').unsetLink().run()
      onClose()
      return
    }
    if (value.startsWith('#')) {
      const anchor = jumpAnchor(value)
      if (anchor === null) {
        setInvalid(true)
        return
      }
      apply(`#${anchor}`, places.find((place) => place.anchor === anchor)?.text || value)
      return
    }
    const withScheme = /^[a-z][a-z0-9+.-]*:/i.test(value) ? value : `https://${value}`
    const safe = safeHref(withScheme)
    if (!safe) {
      setInvalid(true)
      return
    }
    // EC-7: the address of a note of this server is a link to it.
    apply(ownNoteAddress(safe) ?? safe)
  }
  return (
    <Dialog title={t('editor.link.title')} onClose={onClose}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          // Enter in the search takes the note found first, or the whole of the picked one.
          if (kind === 'note') {
            if (picked) toNote(picked.note, null)
            else if (notes[0]) pick(notes[0])
          } else if (kind === 'address') save()
        }}
      >
        <Segment
          label={t('editor.link.kind')}
          hideLabel
          value={kind}
          onChange={setKind}
          options={[
            { value: 'place', label: t('editor.link.place'), testId: 'link-kind-place' },
            { value: 'address', label: t('editor.link.address'), testId: 'link-kind-address' },
            { value: 'note', label: t('editor.link.other'), testId: 'link-kind-note' },
          ]}
          testId="link-kind"
        />
        {kind === 'address' && (
          <>
            <label className="flex flex-col gap-1.5 text-sm text-mist-300">
              <span className="sr-only">{t('editor.link.address')}</span>
              <input
                autoFocus
                className="nn-field"
                value={href}
                onChange={(event) => {
                  setHref(event.target.value)
                  setInvalid(false)
                }}
                placeholder="https://"
                inputMode="url"
                aria-invalid={invalid || undefined}
                data-testid="link-input"
              />
            </label>
            {invalid && <p className="text-sm text-bad-500">{t('editor.link.invalid')}</p>}
          </>
        )}
        {kind === 'place' && (
          <div className="flex flex-col gap-1.5" data-testid="link-places">
            {places.length ? (
              <ul className="nn-scroll -mx-1 flex max-h-72 flex-col overflow-y-auto" aria-label={t('editor.link.place')}>
                {places.map((place) => (
                  <li key={place.anchor}>
                    <button
                      type="button"
                      className="nn-link-place w-full truncate rounded-md py-1.5 pr-2 text-left text-[13.5px] text-mist-200 hover:bg-ink-800 focus-visible:bg-ink-800"
                      style={{ paddingLeft: `${8 + (place.level - 1) * 14}px` }}
                      aria-current={current === place.anchor || undefined}
                      onClick={() => apply(`#${place.anchor}`, place.text)}
                      data-testid="link-place"
                    >
                      {place.text}
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[13px] text-mist-500" data-testid="link-no-places">
                {t('editor.link.noHeadings')}
              </p>
            )}
          </div>
        )}
        {kind === 'note' && (
          <div className="flex flex-col gap-1.5" data-testid="link-notes">
            <label className="flex flex-col gap-1.5 text-sm text-mist-300">
              <span className="sr-only">{t('editor.link.other')}</span>
              <input
                autoFocus
                className="nn-field"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value)
                  setPicked(null)
                }}
                placeholder={t('editor.link.findNote')}
                data-testid="link-note-search"
              />
            </label>
            {picked ? (
              <ul className="nn-scroll -mx-1 flex max-h-72 flex-col overflow-y-auto" data-testid="link-note-headings">
                <li>
                  <button
                    type="button"
                    className="nn-link-place w-full truncate rounded-md px-2 py-1.5 text-left text-[13.5px] font-medium text-mist-100 hover:bg-ink-800 focus-visible:bg-ink-800"
                    onClick={() => toNote(picked.note, null)}
                    data-testid="link-note-whole"
                  >
                    {t('editor.link.wholeNote', {
                      title: picked.note.title || t('notes.untitled'),
                    })}
                  </button>
                </li>
                {picked.headings.map((heading) => (
                  <li key={heading.anchor}>
                    <button
                      type="button"
                      className="nn-link-place w-full truncate rounded-md py-1.5 pr-2 text-left text-[13.5px] text-mist-200 hover:bg-ink-800 focus-visible:bg-ink-800"
                      style={{ paddingLeft: `${8 + heading.level * 14}px` }}
                      aria-current={(linked?.note === picked.note.id && linked.anchor === heading.anchor) || undefined}
                      onClick={() => toNote(picked.note, heading)}
                      data-testid="link-note-heading"
                    >
                      {heading.text}
                    </button>
                  </li>
                ))}
              </ul>
            ) : notes.length ? (
              <ul className="nn-scroll -mx-1 flex max-h-72 flex-col overflow-y-auto">
                {notes.map((note) => (
                  <li key={note.id}>
                    <button
                      type="button"
                      className="nn-link-place flex w-full items-baseline gap-2 rounded-md px-2 py-1.5 text-left text-[13.5px] text-mist-200 hover:bg-ink-800 focus-visible:bg-ink-800"
                      aria-current={linked?.note === note.id || undefined}
                      onClick={() => pick(note)}
                      data-testid="link-note"
                    >
                      <span className="truncate">{note.title || t('notes.untitled')}</span>
                      {placeOf(note, t('notes.inbox')) && <span className="ml-auto shrink-0 truncate text-[12px] text-mist-500">{placeOf(note, t('notes.inbox'))}</span>}
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-[13px] text-mist-500" data-testid="link-no-notes">
                {t('editor.noteLink.noMatch')}
              </p>
            )}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="nn-btn nn-btn-ghost" onClick={onClose}>
            {t('common.cancel')}
          </button>
          {kind === 'address' && (
            <button type="submit" className="nn-btn nn-btn-accent">
              {t('editor.link.save')}
            </button>
          )}
        </div>
      </form>
    </Dialog>
  )
}
