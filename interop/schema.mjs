// The Tiptap extensions of a nexnotes note, format "nexnotes-doc 1".
//
// One list for the browser editor and for the interop check against the server (backend/app/notedoc). The frontend
// takes this file over as it is and adds what only the editor needs (collaboration, caret, placeholder, input rules);
// nothing added there may change the schema, or the server and the iOS app no longer read the same document.
//
// Node and mark names, attributes and their defaults must match backend/app/notedoc/schema.py; the interop fixtures
// (make-fixtures.mjs) write the schema out and a backend test compares both.

import { getSchema, mergeAttributes, Node } from '@tiptap/core'
import StarterKit from '@tiptap/starter-kit'
import Heading from '@tiptap/extension-heading'
import Highlight from '@tiptap/extension-highlight'
import { TaskItem, TaskList } from '@tiptap/extension-list'
import { Table, TableCell, TableHeader, TableRow } from '@tiptap/extension-table'

/** The fixed row of highlight colours; the editor maps each name to a colour of the theme. */
export const HIGHLIGHT_COLORS = ['honey', 'green', 'blue', 'rose', 'violet']

/** Links only to these schemes (NOTES-3 EC-8); everything else is not a link. */
export const LINK_PROTOCOLS = ['http', 'https', 'mailto']

/**
 * Jump links (NOTES-32): a link whose target is `#<anchor>` leads to a heading of the same note, never to a page. The
 * anchor of a heading is its text as GitHub makes it (lower case; letters, marks, digits, connector punctuation, `-`
 * and spaces kept; every space a `-`), the same anchor again gets `-1`, `-2` … in text order; a heading with nothing
 * kept has none. The server (`backend/app/notedoc/anchors.py`) and the iPhone app reckon the same, checked against
 * `interop/anchor-cases.json`. Nothing of it is in the document: format 1 stays as it was.
 */
export const MAX_ANCHOR = 200
const JUMP = new RegExp(`^#([^\\s#]{1,${MAX_ANCHOR}})$`, 'u')

/** The anchor a jump link names (`#einführung` → `einführung`), or null for any other target. */
export function jumpAnchor(href) {
  if (typeof href !== 'string') return null
  const found = JUMP.exec(href.trim())
  if (!found || /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Zs}]/u.test(found[1])) return null
  return found[1]
}

/** A link to another note (NOTES-33): the address of the note in the web with the mark `#nexnotes-note`, and the
 * anchor of a heading in it after `=`. Known by the mark and the note's id, never by the server's address. */
export const NOTE_MARK = 'nexnotes-note'
/** The id of a note: a UUID as the server and the browser make it, or 16 to 32 characters of base64url as the iPhone
 * app makes it (its notes keep that id on the server too). */
export const NOTE_ID_PATTERN = '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[A-Za-z0-9_-]{16,32}'
const NOTE_ID = NOTE_ID_PATTERN
const NOTE_LINK = new RegExp(
  `^https?://[^/\\s]+/notes/(${NOTE_ID})#${NOTE_MARK}(?:=([^\\s#]{1,${MAX_ANCHOR}}))?$`,
  'u',
)

/** The note and the anchor a link to a note names, or null for any other target. */
export function noteLink(href) {
  if (typeof href !== 'string') return null
  const found = NOTE_LINK.exec(href.trim())
  if (!found) return null
  const anchor = found[2] ?? null
  if (anchor !== null && /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Zs}]/u.test(anchor)) return null
  return { note: found[1], anchor }
}

/** The target of a link to a note, at the address `origin` (`https://notes.example.com`). */
export function noteHref(origin, note, anchor = null) {
  return `${String(origin).replace(/\/+$/, '')}/notes/${note}#${NOTE_MARK}${anchor ? `=${anchor}` : ''}`
}

/** The anchor a heading of this text gets before counting ('' when nothing of it is kept). */
export function headingAnchor(text) {
  return [...String(text).trim().toLowerCase()]
    .filter((ch) => ch === '-' || ch === ' ' || /[\p{L}\p{M}\p{N}\p{Pc}]/u.test(ch))
    .join('')
    .replace(/ /g, '-')
}

/** The anchors of headings with these texts, in text order, counted as GitHub counts them (null = none). */
export function countAnchors(texts) {
  const seen = new Map()
  return texts.map((text) => {
    const base = headingAnchor(text)
    if (!base) return null
    let anchor = base
    while (seen.has(anchor)) {
      seen.set(base, seen.get(base) + 1)
      anchor = `${base}-${seen.get(base)}`
    }
    seen.set(anchor, 0)
    return anchor
  })
}

/** Every heading of a document (a ProseMirror node) that has an anchor: `{pos, node, anchor}` in text order. */
export function headingAnchors(doc) {
  const headings = []
  doc.descendants((node, pos) => {
    if (node.type.name !== 'heading') return true
    headings.push({ pos, node })
    return false
  })
  const anchors = countAnchors(headings.map((heading) => heading.node.textContent))
  return headings.map((heading, index) => ({ ...heading, anchor: anchors[index] })).filter((heading) => heading.anchor)
}

/** The id of an attachment (NOTES-10): 22 characters of base64url the browser makes; never a path. */
export const ATTACHMENT_ID = /^[A-Za-z0-9_-]{16,32}$/

/** How wide a picture stands in the note (NOTES-10 AC-2); the first is the default. */
export const IMAGE_SIZES = ['medium', 'small', 'full']

const attachmentId = (value) => (typeof value === 'string' && ATTACHMENT_ID.test(value) ? value : null)
const text = (value) => (typeof value === 'string' && value.trim() ? value : null)
const dataAttribute = (name, read = text) => ({
  default: null,
  parseHTML: (element) => read(element.getAttribute(`data-${name}`)),
  renderHTML: (attributes) => (attributes[name] ? { [`data-${name}`]: attributes[name] } : {}),
})

/**
 * Attachments (NOTES-10) are blocks without content that name the attachment by its id; the file is never in the
 * document. A picture with its size, a file of any other kind (PDF, video ...), and the card of a link with its title,
 * description, site and the id of the stored picture of the page.
 */
export const NoteImage = Node.create({
  name: 'image',
  group: 'block',
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes() {
    return {
      id: dataAttribute('id', attachmentId),
      size: {
        default: IMAGE_SIZES[0],
        parseHTML: (element) => (IMAGE_SIZES.includes(element.getAttribute('data-size')) ? element.getAttribute('data-size') : IMAGE_SIZES[0]),
        renderHTML: (attributes) => ({ 'data-size': attributes.size }),
      },
      name: dataAttribute('name'),
    }
  },
  parseHTML() {
    return [{ tag: 'figure[data-type="image"]' }]
  },
  renderHTML({ HTMLAttributes }) {
    return ['figure', mergeAttributes({ 'data-type': 'image' }, HTMLAttributes)]
  },
})

export const NoteAttachment = Node.create({
  name: 'attachment',
  group: 'block',
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes() {
    return { id: dataAttribute('id', attachmentId), name: dataAttribute('name') }
  },
  parseHTML() {
    return [{ tag: 'div[data-type="attachment"]' }]
  },
  renderHTML({ HTMLAttributes }) {
    return ['div', mergeAttributes({ 'data-type': 'attachment' }, HTMLAttributes)]
  },
})

export const NoteLinkPreview = Node.create({
  name: 'linkPreview',
  group: 'block',
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes() {
    return {
      href: dataAttribute('href', (value) => (typeof value === 'string' && /^https?:\/\//i.test(value.trim()) ? value.trim() : null)),
      title: dataAttribute('title'),
      description: dataAttribute('description'),
      site: dataAttribute('site'),
      image: dataAttribute('image', attachmentId),
    }
  },
  parseHTML() {
    return [{ tag: 'div[data-type="link-preview"]' }]
  },
  renderHTML({ HTMLAttributes }) {
    return ['div', mergeAttributes({ 'data-type': 'link-preview' }, HTMLAttributes)]
  },
})

/** The longest recording whose length a document carries, in milliseconds (NOTES-18). */
export const MAX_DURATION = 48 * 3600 * 1000

const duration = (value) => {
  const found = typeof value === 'number' ? value : Number.parseInt(String(value ?? ''), 10)
  return Number.isInteger(found) && found >= 0 && found <= MAX_DURATION ? found : null
}

/**
 * Sketches and recordings (NOTES-18) come from the iOS app; the browser only shows and plays them. Blocks without
 * content like the attachments: a sketch names the picture the app drew of it and, in `data`, the sketch itself
 * (PencilKit's data, only the app reads it); a recording names its sound, its length in milliseconds as a hint and, in
 * `transcript`, the attachment with its words and their times.
 */
export const NoteDrawing = Node.create({
  name: 'drawing',
  group: 'block',
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes() {
    return { id: dataAttribute('id', attachmentId), data: dataAttribute('data', attachmentId), name: dataAttribute('name') }
  },
  parseHTML() {
    return [{ tag: 'figure[data-type="drawing"]' }]
  },
  renderHTML({ HTMLAttributes }) {
    return ['figure', mergeAttributes({ 'data-type': 'drawing' }, HTMLAttributes)]
  },
})

export const NoteRecording = Node.create({
  name: 'recording',
  group: 'block',
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes() {
    return {
      id: dataAttribute('id', attachmentId),
      name: dataAttribute('name'),
      duration: {
        default: null,
        parseHTML: (element) => duration(element.getAttribute('data-duration')),
        renderHTML: (attributes) => (attributes.duration !== null && attributes.duration !== undefined ? { 'data-duration': String(attributes.duration) } : {}),
      },
      transcript: dataAttribute('transcript', attachmentId),
    }
  },
  parseHTML() {
    return [{ tag: 'div[data-type="recording"]' }]
  },
  renderHTML({ HTMLAttributes }) {
    return ['div', mergeAttributes({ 'data-type': 'recording' }, HTMLAttributes)]
  },
})

/** Headings 1 to 3, each one can be folded (NOTES-3 AC-12); the state is part of the document. */
export const CollapsibleHeading = Heading.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      collapsed: {
        default: false,
        parseHTML: (element) => element.getAttribute('data-collapsed') === 'true',
        renderHTML: (attributes) => (attributes.collapsed ? { 'data-collapsed': 'true' } : {}),
      },
    }
  },
}).configure({ levels: [1, 2, 3] })

/** A checklist that can move done items to its end (NOTES-3 AC-4); the choice is part of the document. */
export const SortableTaskList = TaskList.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      doneToBottom: {
        default: false,
        parseHTML: (element) => element.getAttribute('data-done-to-bottom') === 'true',
        renderHTML: (attributes) => (attributes.doneToBottom ? { 'data-done-to-bottom': 'true' } : {}),
      },
    }
  },
})

/** Highlight colours only from the fixed row; an unknown one falls back to the default colour. */
export const NoteHighlight = Highlight.extend({
  addAttributes() {
    return {
      color: {
        default: null,
        parseHTML: (element) => {
          const color = element.getAttribute('data-color')
          return HIGHLIGHT_COLORS.includes(color) ? color : null
        },
        renderHTML: (attributes) => (attributes.color ? { 'data-color': attributes.color } : {}),
      },
    }
  },
}).configure({ multicolor: true })

/** The extensions that make up the schema of a note. */
export function noteExtensions() {
  return [
    StarterKit.configure({
      heading: false,
      // History comes from the collaboration extension (only one's own changes, NOTES-3 AC-13).
      undoRedo: false,
      link: {
        openOnClick: false,
        autolink: true,
        protocols: [],
        defaultProtocol: 'https',
        isAllowedUri: (url) => /^(https?:|mailto:)/i.test(String(url).trim()) || jumpAnchor(url) !== null,
      },
    }),
    CollapsibleHeading,
    NoteHighlight,
    SortableTaskList,
    TaskItem.configure({ nested: true }),
    Table.configure({ resizable: false }),
    TableRow,
    TableHeader,
    TableCell,
    NoteImage,
    NoteAttachment,
    NoteLinkPreview,
    NoteDrawing,
    NoteRecording,
  ]
}

/** The ProseMirror schema of a note. */
export function noteSchema() {
  return getSchema(noteExtensions())
}
