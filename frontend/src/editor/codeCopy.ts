/**
 * The button "Code kopieren" on every code block (NOTES-27): top right in the block, faint until the pointer is over the
 * block (always there on a touch screen, `@media (hover: none)` in `editor.css`), it copies the block's text exactly as
 * it stands (lines, spaces, no formatting) and turns into a tick for a moment. Only whole code blocks: code inside a
 * paragraph has none (AC-5).
 *
 * In the editor it is a node view for the schema's `codeBlock`, given by a plugin of its own (the schema itself stays as
 * it is, `schema.mjs`, where the block is part of the starter kit): the block draws as `<div class="nn-code"><pre><code>…</code></pre><button/></div>`, the text lives in `<code>` as before,
 * the button is no part of the document (EC-2) and takes no caret, no selection, no typing. The same button stands in
 * the read view of a version (`CodeCopy.tsx`); the page of a link for guests draws its own (`share_page.py`).
 */
import { Extension } from '@tiptap/core'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey } from '@tiptap/pm/state'
import type { NodeView, ViewMutationRecord } from '@tiptap/pm/view'

import { copyText } from '../lib/copy'

type T = (key: string, values?: Record<string, unknown>) => string

/** How long the tick stays before the button shows "copy" again. */
export const CONFIRM_MS = 1500

const SVG = 'http://www.w3.org/2000/svg'

/** The two pictures of the button (the copy symbol and the tick), drawn like the app's other icons. */
function icon(kind: 'copy' | 'done'): SVGSVGElement {
  const svg = document.createElementNS(SVG, 'svg')
  for (const [name, value] of Object.entries({ viewBox: '0 0 24 24', width: '15', height: '15', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.9', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) {
    svg.setAttribute(name, value)
  }
  const parts: Array<[string, Record<string, string>]> =
    kind === 'copy'
      ? [
          ['rect', { x: '9', y: '9', width: '12', height: '12', rx: '2' }],
          ['path', { d: 'M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1' }],
        ]
      : [['path', { d: 'M20 6 9 17l-5-5' }]]
  for (const [tag, attrs] of parts) {
    const part = document.createElementNS(SVG, tag)
    for (const [name, value] of Object.entries(attrs)) part.setAttribute(name, value)
    svg.append(part)
  }
  return svg
}

/** The button for one block; `text` gives the block's text at the moment of the click. */
export function codeCopyButton(t: T, text: () => string): HTMLButtonElement {
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'nn-code-copy'
  button.contentEditable = 'false'
  button.dataset.testid = 'code-copy'
  let timer: ReturnType<typeof setTimeout> | null = null
  const show = (state: 'idle' | 'done' | 'failed') => {
    const label = state === 'done' ? t('editor.code.copied') : state === 'failed' ? t('editor.code.copyFailed') : t('editor.code.copy')
    button.setAttribute('aria-label', label)
    button.title = label
    button.dataset.state = state
    button.replaceChildren(icon(state === 'done' ? 'done' : 'copy'))
  }
  show('idle')
  // The editor keeps its caret and selection: a press on the button is no press into the text.
  button.addEventListener('mousedown', (event) => event.preventDefault())
  button.addEventListener('click', (event) => {
    event.preventDefault()
    event.stopPropagation()
    void copyText(text()).then((done) => {
      show(done ? 'done' : 'failed')
      if (timer) clearTimeout(timer)
      timer = setTimeout(() => show('idle'), CONFIRM_MS)
    })
  })
  return button
}

/** The node view of a code block in the editor: the block as before, the button beside its text. */
export function codeBlockView(t: T) {
  return (node: PMNode): NodeView => {
    let current = node
    const dom = document.createElement('div')
    dom.className = 'nn-code'
    const pre = document.createElement('pre')
    const code = document.createElement('code')
    const language = typeof node.attrs.language === 'string' ? node.attrs.language : ''
    if (language) code.className = `language-${language}`
    pre.append(code)
    const button = codeCopyButton(t, () => current.textContent)
    dom.append(pre, button)
    return {
      dom,
      contentDOM: code,
      update(updated: PMNode) {
        if (updated.type !== current.type) return false
        current = updated
        return true
      },
      ignoreMutation(mutation: ViewMutationRecord) {
        return mutation.type !== 'selection' && button.contains(mutation.target as Node)
      },
      stopEvent(event: Event) {
        return event.target instanceof Node && button.contains(event.target)
      },
    }
  }
}

/** The button on every code block of the editor, as a plugin's node view: the schema stays as it is. */
export function codeCopy(t: T) {
  return Extension.create({
    name: 'noteCodeCopy',
    addProseMirrorPlugins() {
      return [new Plugin({ key: new PluginKey('noteCodeCopy'), props: { nodeViews: { codeBlock: codeBlockView(t) } } })]
    },
  })
}
