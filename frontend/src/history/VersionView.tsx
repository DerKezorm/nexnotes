/**
 * An old version as it was, read only (NOTES-15 AC-3): the note's ProseMirror JSON drawn as React elements, with the
 * editor's look (`nn-editor`). Nothing is put into the page as HTML; links keep only http, https and mailto and open
 * in a new tab without a way back to this page. A block this version of nexnotes does not know shows its words.
 * Attachments (NOTES-10) stand as they stood then, also when the note let them go since (NOTES-15 AC-3): they stay
 * as long as the version. A jump link (NOTES-32 AC-3) leads to its heading in the same view and lights it up; one whose
 * heading is gone is dashed (AC-7).
 */
import type { MouseEvent, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

import { AttachmentBlock, LinkCardBlock } from '../attachments/blocks'
import { DrawingBlock } from '../sketches/DrawingBlock'
import { RecordingBlock } from '../sketches/RecordingBlock'
import type { LinkCard } from '../attachments/api'
import type { ImageSize } from '../attachments/open'
import { CodeBlock } from '../editor/CodeCopy'
import { safeHref } from '../editor/extensions'
import { FLASH_MS } from '../editor/jumps'
import { countAnchors, jumpAnchor } from '../editor/schema.mjs'
import '../editor/editor.css'
import type { ProseNode } from './api'

/** The anchors of the version being drawn, by heading, and the words for a lost target. */
type Drawing = { anchors: Map<ProseNode, string>; gone: string }

function textOf(node: ProseNode): string {
  return node.type === 'text' ? (node.text ?? '') : (node.content ?? []).map(textOf).join('')
}

/** The headings of a version with their anchors, counted as the editor counts them. */
function versionAnchors(doc: ProseNode): Map<ProseNode, string> {
  const headings: ProseNode[] = []
  const walk = (node: ProseNode) => {
    for (const child of node.content ?? []) {
      if (child.type === 'heading') headings.push(child)
      else walk(child)
    }
  }
  walk(doc)
  const anchors = countAnchors(headings.map(textOf))
  return new Map(headings.flatMap((heading, index) => (anchors[index] ? [[heading, anchors[index]] as [ProseNode, string]] : [])))
}

function jumpInVersion(event: MouseEvent<HTMLAnchorElement>, anchor: string): void {
  event.preventDefault()
  const root = event.currentTarget.closest('[data-testid="version-body"]')
  const target = Array.from(root?.querySelectorAll<HTMLElement>('[data-anchor]') ?? []).find((element) => element.dataset.anchor === anchor)
  if (!target) return
  target.scrollIntoView?.({ block: 'start', behavior: 'smooth' })
  target.classList.add('nn-jump-flash')
  setTimeout(() => target.classList.remove('nn-jump-flash'), FLASH_MS)
}

function withMarks(text: ReactNode, marks: ProseNode['marks'], key: string, drawing: Drawing): ReactNode {
  let out = text
  for (const [index, mark] of (marks ?? []).entries()) {
    const k = `${key}-${index}`
    switch (mark.type) {
      case 'bold':
        out = <strong key={k}>{out}</strong>
        break
      case 'italic':
        out = <em key={k}>{out}</em>
        break
      case 'underline':
        out = <u key={k}>{out}</u>
        break
      case 'strike':
        out = <s key={k}>{out}</s>
        break
      case 'code':
        out = <code key={k}>{out}</code>
        break
      case 'highlight': {
        const color = typeof mark.attrs?.color === 'string' ? mark.attrs.color : undefined
        out = (
          <mark key={k} data-color={color}>
            {out}
          </mark>
        )
        break
      }
      case 'link': {
        const anchor = jumpAnchor(mark.attrs?.href)
        if (anchor !== null) {
          const known = [...drawing.anchors.values()].includes(anchor)
          out = known ? (
            <a key={k} href={`#${anchor}`} className="nn-jump" onClick={(event) => jumpInVersion(event, anchor)}>
              {out}
            </a>
          ) : (
            <span key={k} className="nn-jump nn-jump-gone" title={drawing.gone}>
              <a>{out}</a>
            </span>
          )
          break
        }
        const href = safeHref(mark.attrs?.href)
        if (href)
          out = (
            <a key={k} href={href} target="_blank" rel="noopener noreferrer">
              {out}
            </a>
          )
        break
      }
    }
  }
  return out
}

function children(node: ProseNode, key: string, noteId: string, drawing: Drawing): ReactNode[] {
  return (node.content ?? []).map((child, index) => draw(child, `${key}.${index}`, noteId, drawing))
}

const READ_ONLY = { editable: false }

function draw(node: ProseNode, key: string, noteId: string, drawing: Drawing): ReactNode {
  const inner = () => children(node, key, noteId, drawing)
  switch (node.type) {
    case 'text':
      return <span key={key}>{withMarks(node.text ?? '', node.marks, key, drawing)}</span>
    case 'hardBreak':
      return <br key={key} />
    case 'paragraph':
      return <p key={key}>{inner()}</p>
    case 'heading': {
      const level = Number(node.attrs?.level) || 1
      const anchor = drawing.anchors.get(node)
      if (level === 2) return <h2 key={key} data-anchor={anchor}>{inner()}</h2>
      if (level === 3) return <h3 key={key} data-anchor={anchor}>{inner()}</h3>
      return <h1 key={key} data-anchor={anchor}>{inner()}</h1>
    }
    case 'bulletList':
      return <ul key={key}>{inner()}</ul>
    case 'orderedList':
      return <ol key={key}>{inner()}</ol>
    case 'listItem':
      return <li key={key}>{inner()}</li>
    case 'taskList':
      return (
        <ul key={key} data-type="taskList">
          {inner()}
        </ul>
      )
    case 'taskItem': {
      const checked = node.attrs?.checked === true
      return (
        <li key={key} data-type="taskItem" data-checked={checked ? 'true' : 'false'}>
          <label>
            <input type="checkbox" checked={checked} disabled readOnly />
          </label>
          <div>{inner()}</div>
        </li>
      )
    }
    case 'blockquote':
      return <blockquote key={key}>{inner()}</blockquote>
    case 'codeBlock':
      return <CodeBlock key={key} text={(node.content ?? []).map((child) => child.text ?? '').join('')} />
    case 'horizontalRule':
      return <hr key={key} />
    case 'table':
      return (
        <div key={key} className="tableWrapper">
          <table>
            <tbody>{inner()}</tbody>
          </table>
        </div>
      )
    case 'tableRow':
      return <tr key={key}>{inner()}</tr>
    case 'tableHeader':
      return <th key={key}>{inner()}</th>
    case 'tableCell':
      return <td key={key}>{inner()}</td>
    case 'image':
    case 'attachment': {
      const attrs = (node.attrs ?? {}) as Record<string, string | null>
      return (
        <div key={key} className="nn-attachment-node">
          <AttachmentBlock noteId={noteId} id={attrs.id ?? null} name={attrs.name ?? null} size={(attrs.size as ImageSize | null) ?? undefined} nodeType={node.type} actions={READ_ONLY} />
        </div>
      )
    }
    case 'drawing': {
      const attrs = (node.attrs ?? {}) as Record<string, string | null>
      return (
        <div key={key} className="nn-attachment-node">
          <DrawingBlock noteId={noteId} id={attrs.id ?? null} name={attrs.name ?? null} actions={READ_ONLY} />
        </div>
      )
    }
    case 'recording': {
      const attrs = (node.attrs ?? {}) as Record<string, string | number | null>
      return (
        <div key={key} className="nn-attachment-node">
          <RecordingBlock
            noteId={noteId}
            id={typeof attrs.id === 'string' ? attrs.id : null}
            name={typeof attrs.name === 'string' ? attrs.name : null}
            duration={typeof attrs.duration === 'number' ? attrs.duration : null}
            transcript={typeof attrs.transcript === 'string' ? attrs.transcript : null}
            actions={READ_ONLY}
          />
        </div>
      )
    }
    case 'linkPreview':
      return typeof node.attrs?.href === 'string' && /^https?:\/\//i.test(node.attrs.href) ? (
        <div key={key} className="nn-attachment-node">
          <LinkCardBlock attrs={node.attrs as unknown as LinkCard} actions={READ_ONLY} />
        </div>
      ) : null
    default:
      return (
        <div key={key} data-unknown={node.type}>
          {inner()}
        </div>
      )
  }
}

export function VersionView({ doc, noteId = '' }: { doc: ProseNode; noteId?: string }) {
  const { t } = useTranslation()
  const body = children(doc, 'v', noteId, { anchors: versionAnchors(doc), gone: t('editor.jump.gone') })
  return (
    <div className="nn-editor" data-testid="version-body">
      <div className="ProseMirror nn-prose">{body}</div>
    </div>
  )
}
