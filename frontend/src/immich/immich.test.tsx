/**
 * NOTES-31 "Aus Immich" in the page: the choice beside "Anhängen" only while Immich is connected (the laptop's menu,
 * the phone's sheet), never in a locked note; the chosen photos and videos as blocks at the cursor in the line of
 * uploads, fetched by the server (`POST /api/immich/assets/{id}/take` with the note and the block's id); what is
 * larger than the operator allows refused like a file; the upload card while it comes and when it did not; the cards
 * in Settings › Connections and Server › Connections.
 */
import type { Editor } from '@tiptap/core'
import { EditorContent, useEditor } from '@tiptap/react'
import { act, useEffect, useMemo } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import * as Y from 'yjs'

import '../attachments/register'
import type { Limits } from '../attachments/api'
import { forgetAttachments } from '../attachments/info'
import { AttachButton, RefusalList } from '../attachments/NoteParts'
import { forgetUploads, uploadsNow } from '../attachments/uploads'
import { editorExtensions, editorProps } from '../editor/extensions'
import { presenceUser } from '../editor/presence'
import { NoteProvider } from '../editor/provider'
import { CONNECTION_SECTIONS } from '../extensions'
import i18n from '../i18n'
import { AreaContent } from '../pages/settings/SettingsAreas'
import type { ImmichAsset, ImmichState } from '../vendor/neximmich'
import { forgetImmich } from './api'
import { ImmichAccountCard } from './Cards'
import { attachFromImmich } from './attach'
import './register'

const t = (key: string, values?: Record<string, unknown>) => i18n.t(key, values)
const NOTE = 'note-31'

let limits: Limits
let asked: { method: string; path: string; body: unknown }[]
let answer: (path: string) => Response | null

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

function connected(state: Partial<ImmichState> = {}): ImmichState {
  return {
    state: 'connected',
    reason: null,
    problem: null,
    missing: [],
    address: 'https://photos.example.com',
    keys_page: 'https://photos.example.com/user-settings?isOpen=api-keys',
    needed: ['asset.read'],
    optional: [],
    account: { name: 'Anna', email: '' },
    version: '1.140.1',
    since: null,
    ok_at: null,
    stale_since: null,
    picker: { accepts: ['image', 'video'], limit: 100 * 1024 * 1024, forms: ['original'], albums: true, people: false },
    ...state,
  }
}

const PHOTO: ImmichAsset = { id: '0b7d7c84-4c4e-4f3c-9a0e-8d0f7b1c2a3e', kind: 'image', taken_at: '2026-11-20T10:00:00+00:00', duration_ms: null, size: 2_000_000, name: 'IMG_1.HEIC' }
const CLIP: ImmichAsset = { id: '1c8e8d95-5d5f-4a4d-8b1f-9e1a8c2d3b4f', kind: 'video', taken_at: '2026-11-21T10:00:00+00:00', duration_ms: 4000, size: 3_000_000, name: 'CLIP.MP4' }
const HUGE: ImmichAsset = { id: '2d9f9ea6-6e6a-4b5e-9c2a-af2b9d3e4c5a', kind: 'video', taken_at: '2026-11-19T10:00:00+00:00', duration_ms: 90_000, size: 300 * 1024 * 1024, name: 'LONG.MOV' }

beforeAll(async () => {
  await i18n.changeLanguage('en')
  const noRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList
  Range.prototype.getClientRects = noRects
  Range.prototype.getBoundingClientRect = () => new DOMRect()
  Element.prototype.getClientRects = noRects
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
})

beforeEach(() => {
  limits = { max_mb: 100, used: 1000, limit: null, full: false, link_previews: true }
  asked = []
  answer = () => null
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input)
      asked.push({ method: init?.method ?? 'GET', path, body: init?.body ? JSON.parse(String(init.body)) : undefined })
      const own = answer(path)
      if (own) return own
      if (path.startsWith('/api/attachments/limits')) return json(limits)
      if (path.startsWith(`/api/notes/${NOTE}/attachments`)) return json({ items: [] })
      if (path.startsWith('/api/immich/timeline')) return json({ assets: [PHOTO, CLIP], next: null })
      if (path.startsWith('/api/immich')) return json(connected())
      return json({})
    }),
  )
  forgetAttachments()
  forgetUploads()
  forgetImmich()
})

afterEach(async () => {
  if (root) await act(async () => root!.unmount())
  root = null
  forgetUploads()
  forgetImmich()
  vi.unstubAllGlobals()
  document.body.innerHTML = ''
})

let root: Root | null = null

function Note({ onEditor, immich = true }: { onEditor: (editor: Editor) => void; immich?: boolean }) {
  const doc = useMemo(() => new Y.Doc(), [])
  const provider = useMemo(() => new NoteProvider(NOTE, doc, { socket: () => { throw new Error('offline in tests') } }), [doc])
  const extensions = useMemo(() => editorExtensions({ doc, provider, me: presenceUser(1, 'Anna'), t, placeholder: '', noteId: NOTE }), [doc, provider])
  const editor = useEditor({ extensions, editorProps })
  useEffect(() => {
    if (editor) onEditor(editor)
  }, [editor, onEditor])
  return (
    <div>
      {editor && <AttachButton editor={editor} noteId={NOTE} immich={immich} />}
      <EditorContent editor={editor} />
      <RefusalList noteId={NOTE} />
    </div>
  )
}

async function settle(times = 6) {
  for (let index = 0; index < times; index++) await act(async () => new Promise((resolve) => setTimeout(resolve, 0)))
}

async function mount(immich = true): Promise<Editor> {
  const box = document.createElement('div')
  document.body.appendChild(box)
  let made: Editor | null = null
  await act(async () => {
    root = createRoot(box)
    root.render(
      <MemoryRouter>
        <Note onEditor={(editor) => (made = editor)} immich={immich} />
      </MemoryRouter>,
    )
  })
  await settle()
  return made!
}

const byTest = (id: string) => document.querySelector(`[data-testid="${id}"]`) as HTMLElement | null

async function click(element: Element | null) {
  expect(element).not.toBeNull()
  await act(async () => (element as HTMLElement).click())
  await settle()
}

function blocks(editor: Editor): Array<{ type: string; id: string }> {
  const out: Array<{ type: string; id: string }> = []
  editor.state.doc.descendants((node) => {
    if (['image', 'attachment'].includes(node.type.name)) out.push({ type: node.type.name, id: String(node.attrs.id) })
  })
  return out
}

describe('NOTES-31 AC-3 "Aus Immich" beside "Anhängen"', () => {
  it('NOTES-31 AC-3 without a connection the button chooses files at once and the sheet has three ways', async () => {
    answer = (path) => (path === '/api/immich' ? json(connected({ state: 'none', account: null })) : null)
    await mount()
    expect(byTest('attach')?.getAttribute('aria-haspopup')).toBeNull()
    await click(byTest('attach-phone'))
    expect(byTest('attach-sheet-immich')).toBeNull()
    expect(byTest('attach-sheet')?.querySelectorAll('button')).toHaveLength(3)
  })

  it('NOTES-31 AC-3 connected, the laptop has a menu and the phone a fourth way, both open the dialog', async () => {
    await mount()
    expect(byTest('attach')?.getAttribute('aria-haspopup')).toBe('menu')
    await click(byTest('attach'))
    expect(byTest('attach-menu-files')?.textContent).toContain(t('attachments.menu.files'))
    await click(byTest('attach-menu-immich'))
    expect(byTest('immich-picker')).not.toBeNull()
    expect(byTest(`immich-asset-${CLIP.id}`)?.querySelector('[data-testid="immich-video"]')?.textContent).toContain('0:04')
    await click(byTest('immich-cancel'))
    await click(byTest('attach-phone'))
    expect(byTest('attach-sheet-immich')?.textContent).toBe(t('attachments.sheet.immich'))
    await click(byTest('attach-sheet-immich'))
    expect(byTest('immich-picker')).not.toBeNull()
  })

  it('NOTES-31 AC-12 the dialog keeps its head and foot, only the tiles scroll, and a tile too large says size and limit whole', async () => {
    answer = (path) =>
      path.startsWith('/api/immich/timeline')
        ? json({ assets: [PHOTO, CLIP, { ...PHOTO, id: '3e0a0fb7-7f7b-4c6f-8d3b-b03cae4f5d6b', size: 223 * 1024 * 1024, name: 'BIG.HEIC' }], next: null })
        : null
    await mount()
    await click(byTest('attach'))
    await click(byTest('attach-menu-immich'))
    const scroll = byTest('immich-scroll') as HTMLElement
    const foot = byTest('immich-foot') as HTMLElement
    expect(scroll.className.split(' ')).toEqual(expect.arrayContaining(['min-h-0', 'flex-1', 'overflow-y-auto']))
    expect(scroll.contains(byTest('immich-tiles'))).toBe(true)
    for (const part of ['immich-copies', 'immich-count', 'immich-cancel', 'immich-take']) {
      expect(foot.contains(byTest(part)), part).toBe(true)
      expect(scroll.contains(byTest(part)), part).toBe(false)
    }
    expect(byTest('immich-copies')?.textContent).toContain('nexnotes')
    const big = byTest('immich-asset-3e0a0fb7-7f7b-4c6f-8d3b-b03cae4f5d6b') as HTMLButtonElement
    expect(big.disabled).toBe(true)
    const badge = big.querySelector('[data-testid="immich-too-large"]') as HTMLElement
    expect(badge.querySelector('[data-part="size"]')?.textContent).toBe('223 MB')
    expect(badge.querySelector('[data-part="limit"]')?.textContent).toBe('Limit 100 MB')
    expect(big.getAttribute('aria-label')).toContain('larger than the limit of 100 MB')
  })

  it('NOTES-31 AC-3 EC-4 a locked note and a connection switched off offer no Immich', async () => {
    await mount(false)
    expect(byTest('attach')?.getAttribute('aria-haspopup')).toBeNull()
    await act(async () => root!.unmount())
    root = null
    forgetImmich()
    answer = (path) => (path === '/api/immich' ? json(connected({ state: 'off', reason: 'account' })) : null)
    await mount(true)
    expect(byTest('attach')?.getAttribute('aria-haspopup')).toBeNull()
  })
})

describe('NOTES-31 AC-5 what is chosen becomes blocks that come like uploads', () => {
  it('NOTES-31 AC-5 a photo as a picture, a video as an attachment, each taken into its own block', async () => {
    const editor = await mount()
    await click(byTest('attach'))
    await click(byTest('attach-menu-immich'))
    await click(byTest(`immich-asset-${PHOTO.id}`))
    await click(byTest(`immich-asset-${CLIP.id}`))
    await click(byTest('immich-take'))
    expect(byTest('immich-picker')).toBeNull()
    const made = blocks(editor)
    expect(made.map((block) => block.type)).toEqual(['image', 'attachment'])
    const takes = asked.filter((call) => call.method === 'POST' && call.path.endsWith('/take'))
    expect(takes.map((call) => call.path)).toEqual([`/api/immich/assets/${PHOTO.id}/take`, `/api/immich/assets/${CLIP.id}/take`])
    expect(takes.map((call) => call.body)).toEqual(made.map((block) => ({ form: 'original', target: { note_id: NOTE, id: block.id } })))
  })

  it('NOTES-31 EC-1 larger than the operator allows never becomes a block, the note says why', async () => {
    const editor = await mount()
    const ids = await attachFromImmich(editor, NOTE, [HUGE], 'original')
    expect(ids).toEqual([])
    expect(blocks(editor)).toEqual([])
    await settle()
    expect(byTest('attach-refused')?.getAttribute('data-reason')).toBe('too_large')
  })

  it('NOTES-31 EC-5 while it comes the card says so; when Immich is away it says that and offers another try', async () => {
    let release: (value: Response) => void = () => undefined
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        asked.push({ method: init?.method ?? 'GET', path, body: undefined })
        if (path.endsWith('/take')) return new Promise<Response>((resolve) => (release = resolve))
        if (path.startsWith('/api/attachments/limits')) return json(limits)
        if (path.startsWith('/api/immich')) return json(connected())
        return json({ items: [] })
      }),
    )
    const editor = await mount()
    await act(async () => {
      await attachFromImmich(editor, NOTE, [PHOTO], 'original')
    })
    await settle()
    expect(byTest('attachment-progress')?.textContent).toBe(t('attachments.upload.fromImmich'))
    await act(async () => release(json({ detail: { code: 'immich_unreachable', message: 'x' } }, 502)))
    await settle()
    expect(uploadsNow()[0]?.state).toBe('failed')
    expect(byTest('attachment-upload')?.textContent).toContain(t('attachments.upload.immichFailed'))
    expect(byTest('attachment-retry')).not.toBeNull()
  })
})

describe('NOTES-31 AC-1 AC-2 the cards in the settings', () => {
  it('NOTES-31 AC-2 the card "Immich" stands under My account › Connections right after the other nex apps', () => {
    const keys = CONNECTION_SECTIONS.map((section) => section.key)
    expect(keys.indexOf('immich')).toBe(keys.indexOf('apps') + 1)
  })

  it('NOTES-31 AC-1 the operator finds "Immich" under Server › Connections', async () => {
    answer = (path) =>
      path === '/api/immich/admin'
        ? json({ allowed: false, address: '', connected: 0, keys_page: '', check: null })
        : path === '/api/connect/admin'
          ? json({ connections: true, partners: [], addresses: {}, local: false })
          : null
    const box = document.createElement('div')
    document.body.appendChild(box)
    await act(async () => {
      root = createRoot(box)
      root.render(
        <MemoryRouter>
          <AreaContent area="server-connections" />
        </MemoryRouter>,
      )
    })
    await settle()
    expect(byTest('immich-operator')).not.toBeNull()
    expect(asked.some((call) => call.path === '/api/immich/admin')).toBe(true)
    expect(byTest('immich-operator')?.querySelector('[data-part="immich-mark"]')).not.toBeNull()
  })

  it('NOTES-31 AC-11 both cards show the mark of Immich, not a photo symbol', async () => {
    const box = document.createElement('div')
    document.body.appendChild(box)
    await act(async () => {
      root = createRoot(box)
      root.render(<ImmichAccountCard />)
    })
    await settle()
    const mark = document.querySelector('[data-card="immich"] [data-part="card-mark"] [data-part="immich-mark"]')
    expect(mark).not.toBeNull()
    expect(mark?.querySelectorAll('path')).toHaveLength(5)
  })
})
