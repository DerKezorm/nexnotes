/** A block of an attachment in the editor (NOTES-10): the React view of the schema's `image`, `attachment` and
 * `linkPreview`, with what one who writes may do (size, remove, back to a plain link). */
import { NodeViewWrapper, useEditorState, type ReactNodeViewProps } from '@tiptap/react'

import type { LinkCard } from './api'
import { boardOf } from '../boards/api'
import { BoardCardBlock } from '../boards/BoardCard'
import { contactRef } from '../contacts/api'
import { ContactCardBlock } from '../contacts/ContactCard'
import { designOf } from '../nexdesign/api'
import { DesignCardBlock } from '../nexdesign/DesignCard'
import { DrawingBlock } from '../sketches/DrawingBlock'
import { RecordingBlock } from '../sketches/RecordingBlock'
import { AttachmentBlock, LinkCardBlock, SealedOr } from './blocks'
import type { ImageSize } from './open'
import { cancelUpload } from './uploads'

export function BlockView({ node, editor, getPos, updateAttributes, deleteNode, extension, selected }: ReactNodeViewProps) {
  const editable = useEditorState({ editor, selector: ({ editor: current }) => current.isEditable }) ?? editor.isEditable
  const noteId = String((extension.options as { noteId?: string }).noteId ?? '')
  const attrs = node.attrs as Record<string, string | null>
  const remove = () => {
    if (attrs.id) cancelUpload(attrs.id)
    deleteNode()
  }
  const plain = () => {
    const pos = typeof getPos === 'function' ? getPos() : undefined
    const href = attrs.href
    if (pos === undefined || !href) return
    editor
      .chain()
      .focus()
      .insertContentAt({ from: pos, to: pos + node.nodeSize }, { type: 'paragraph', content: [{ type: 'text', text: href, marks: [{ type: 'link', attrs: { href } }] }] })
      .run()
  }
  return (
    <NodeViewWrapper className={'nn-attachment-node' + (selected ? ' nn-attachment-selected' : '')} data-drag-handle="" contentEditable={false}>
      {node.type.name === 'linkPreview' && contactRef(attrs.href) ? (
        // A contact from nexfolk (NOTES-30): a link card to its contact address, drawn as the contact.
        <ContactCardBlock noteId={noteId} attrs={attrs as unknown as LinkCard} editable={editable} onRemove={remove} />
      ) : node.type.name === 'linkPreview' && boardOf(attrs.href) ? (
        // A board from nexcanvas (verbinden 0.4.0): a link card to its board address, its picture a snapshot.
        <BoardCardBlock noteId={noteId} attrs={attrs as unknown as LinkCard} editable={editable} onRemove={remove} onRefreshed={(fresh) => updateAttributes(fresh)} />
      ) : node.type.name === 'linkPreview' && designOf(attrs.href) ? (
        // A design from nexdesign (verbinden 0.5.0): a link card to its design address, its picture a snapshot.
        <DesignCardBlock noteId={noteId} attrs={attrs as unknown as LinkCard} editable={editable} onRemove={remove} onRefreshed={(fresh) => updateAttributes(fresh)} />
      ) : node.type.name === 'linkPreview' ? (
        <LinkCardBlock attrs={attrs as unknown as LinkCard} actions={{ editable, onRemove: remove, onPlain: plain }} />
      ) : node.type.name === 'drawing' ? (
        <SealedOr noteId={noteId} id={attrs.id} name={attrs.name} actions={{ editable, onRemove: remove }}>
          <DrawingBlock noteId={noteId} id={attrs.id} name={attrs.name} actions={{ editable, onRemove: remove }} />
        </SealedOr>
      ) : node.type.name === 'recording' ? (
        <SealedOr noteId={noteId} id={attrs.id} name={attrs.name} actions={{ editable, onRemove: remove }}>
          <RecordingBlock
            noteId={noteId}
            id={attrs.id}
            name={attrs.name}
            duration={typeof node.attrs.duration === 'number' ? node.attrs.duration : null}
            transcript={attrs.transcript}
            actions={{ editable, onRemove: remove }}
          />
        </SealedOr>
      ) : (
        <AttachmentBlock
          noteId={noteId}
          id={attrs.id}
          name={attrs.name}
          size={(attrs.size as ImageSize | null) ?? undefined}
          nodeType={node.type.name === 'image' ? 'image' : 'attachment'}
          actions={{ editable, onRemove: remove, onSize: node.type.name === 'image' ? (size) => updateAttributes({ size }) : undefined }}
        />
      )}
    </NodeViewWrapper>
  )
}
