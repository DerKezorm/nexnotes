// NOTES-30 AC-10, NOTES-32 EC-1: what the published iPhone app makes of a note with contacts or jump links. Runs the app's own bundle of the note
// format (nexnotes-ios, NotesCore/Resources/notedoc.js, built from the same schema.mjs) the way the app runs it, in a
// bare context with nothing but the language, `console` and `crypto.getRandomValues`, on a fixture of this folder:
//
// * the app reads the note as editable (nothing unknown, so not "read only"),
// * an edit in the app (a word changed in the paragraph with the name, a paragraph added) keeps the name's link to
//   its contact address and the contact card with its address, title and photo,
// * the browser reads the result (y-prosemirror with the schema) with both contacts in it.
//
//   node check-ios.mjs <bundle> <fixture.bin> [contact|jump]    prints a JSON line with what it found, exits 1 on a
//   failed check; `jump` looks at the links to `#<anchor>` instead of the contacts

import assert from 'node:assert/strict'
import { randomFillSync } from 'node:crypto'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import * as Y from 'yjs'
import * as yProsemirror from 'y-prosemirror'
import { noteSchema } from './schema.mjs'

const [bundlePath, fixturePath, kind = 'contact'] = process.argv.slice(2)
const sandbox = vm.createContext({
  console: { log() {}, warn() {}, error() {}, info() {}, debug() {} },
  crypto: { getRandomValues: (array) => randomFillSync(array) },
})
vm.runInContext(readFileSync(bundlePath, 'utf8'), sandbox, { filename: 'notedoc.js' })
const D = sandbox.NoteDocJS
assert.ok(D, 'the bundle defines NoteDocJS')

const b64 = (bytes) => Buffer.from(bytes).toString('base64')
const bytes = (text) => new Uint8Array(Buffer.from(text, 'base64'))
const plain = (value) => JSON.parse(JSON.stringify(value))
const jumpLinks = (doc) => {
  const found = []
  const walk = (node) => {
    for (const mark of node.marks ?? []) {
      if (mark.type === 'link' && /^#/.test(mark.attrs?.href ?? '')) found.push({ name: node.text, href: mark.attrs.href })
    }
    for (const child of node.content ?? []) walk(child)
  }
  walk(doc)
  return found
}
const noteLinks = (doc) => {
  const found = []
  const walk = (node) => {
    for (const mark of node.marks ?? []) {
      if (mark.type === 'link' && /#nexnotes-note(=|$)/.test(mark.attrs?.href ?? '')) found.push({ name: node.text, href: mark.attrs.href })
    }
    for (const child of node.content ?? []) walk(child)
  }
  walk(doc)
  return found
}
const contactLinks = (doc) => {
  const found = []
  const walk = (node) => {
    if (node.type === 'linkPreview' && /#nexnotes-contact=/.test(node.attrs?.href ?? '')) found.push({ card: node.attrs })
    for (const mark of node.marks ?? []) {
      if (mark.type === 'link' && /#nexnotes-contact=/.test(mark.attrs?.href ?? '')) found.push({ name: node.text, href: mark.attrs.href })
    }
    for (const child of node.content ?? []) walk(child)
  }
  walk(doc)
  return found
}

const update = readFileSync(fixturePath)
const handle = D.open(b64(update))
const read = JSON.parse(D.read(handle))
assert.equal(read.readOnly, false, `the app would open the note read only: ${read.unknown.join(', ')}`)
assert.deepEqual(read.unknown, [])
const links = kind === 'jump' ? jumpLinks : kind === 'notelink' ? noteLinks : contactLinks
const word = { jump: 'jumps', notelink: 'notelinks' }[kind] ?? 'contacts'
const before = links(read.doc)
// The case of links to notes holds three (one to a note made in the iPhone app), the others two.
assert.equal(before.length, kind === 'notelink' ? 3 : 2, `the app sees every one of the ${word}`)

// The app changes the word before the name and adds a paragraph, as a member typing on the phone.
const doc = plain(read.doc)
const paragraph = doc.content.find((block) => block.type === 'paragraph')
paragraph.content[0].text = 'Bitte ruf '
doc.content.push({ type: 'paragraph', content: [{ type: 'text', text: 'vom iPhone' }] })
const made = D.edit(handle, null, JSON.stringify(doc))
assert.ok(made, 'the app wrote its edit')

const ydoc = new Y.Doc()
Y.applyUpdate(ydoc, update)
Y.applyUpdate(ydoc, bytes(made))
const node = yProsemirror.yXmlFragmentToProseMirrorRootNode(ydoc.getXmlFragment('body'), noteSchema())
node.check()
const after = links(node.toJSON())
assert.deepEqual(plain(after), plain(before), `the ${word} are as they were`)
assert.equal(node.toJSON().content[0].content[0].text, 'Bitte ruf ')
D.close(handle)
console.log(JSON.stringify({ readOnly: read.readOnly, unknown: read.unknown, [word]: after.length }))
