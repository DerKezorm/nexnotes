/** Types of `schema.mjs`, the note schema taken over unchanged from `interop/schema.mjs`. */
import type { AnyExtension } from '@tiptap/core'
import type { Schema } from '@tiptap/pm/model'

export declare const HIGHLIGHT_COLORS: readonly ['honey', 'green', 'blue', 'rose', 'violet']
export declare const LINK_PROTOCOLS: readonly string[]
export declare function noteExtensions(): AnyExtension[]
export declare function noteSchema(): Schema
export declare const MAX_ANCHOR: number
export declare function jumpAnchor(href: unknown): string | null
export declare function headingAnchor(text: string): string
export declare function countAnchors(texts: string[]): Array<string | null>
export declare function headingAnchors(doc: import('@tiptap/pm/model').Node): Array<{ pos: number; node: import('@tiptap/pm/model').Node; anchor: string }>
export declare const NOTE_MARK: string
export declare const NOTE_ID_PATTERN: string
export declare function noteLink(href: unknown): { note: string; anchor: string | null } | null
export declare function noteHref(origin: string, note: string, anchor?: string | null): string
