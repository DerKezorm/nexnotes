// Vorlage nexteilen 0.2.0
// @vitest-environment jsdom
/**
 * Since 0.2.0 (plan "Teilen – Modul", decisions of nexmark D14 and D17): in the dialog "Share" the password of the
 * link for guests (set, change, take away, never shown again, an empty one refused before asking the server) and the
 * switches of the link itself, both only where the kind offers them; and the question of the handover for the dialog
 * that deletes an account. Copied once by bauplaene/teilen/tools/sync.py to `frontend/src/nexteilen-guest.test.tsx`;
 * then the app's file. Nothing to fill in: it runs on its own made-up server, also in an app without these parts.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { NexuiLanguage } from './vendor/nexui'
import { HandoverQuestion } from './vendor/nexteilen/HandoverQuestion'
import { ShareDialog } from './vendor/nexteilen/ShareDialog'
import { handoverKey, makeShareApi, readHandover } from './vendor/nexteilen/teilen'
import type { HandoverChoices, HandoverThing, SharePerson, ShareRequest, Sharing } from './vendor/nexteilen/teilen'

const BASE = '/api/sharing'
const KIND = 'list'

;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true

const person = (id: number, name: string): SharePerson => ({ id, name, picture: null, letter: name.slice(0, 1), hue: id * 40, color: null })
const OLGA = person(1, 'Olga Owner')
const FINN = person(2, 'Finn Friend')
const ANA = person(3, 'Ana Other')

let root: Root
let box: HTMLDivElement
let calls: { path: string; method: string; body?: unknown }[]
let state: Sharing
let refuse: string | null

function fresh(password = true): Sharing {
  return {
    thing: { kind: KIND, id: 7, name: 'Wünsche' },
    levels: ['read', 'edit'],
    default_level: 'read',
    owner: OLGA,
    people: [],
    me: { id: 1, level: 'owner', operator: false, may_leave: false, leave_refused: 'share_owner' },
    guest: {
      offered: true,
      allowed: true,
      password,
      options: password ? [{ key: 'show_notes', words: { de: 'Notizen zeigen', en: 'Show notes' }, default: false }] : [],
      link: null,
    },
  }
}

const request: ShareRequest = async <T,>(path: string, init?: { method?: string; body?: unknown }) => {
  const method = init?.method ?? 'GET'
  calls.push({ path, method, body: init?.body })
  if (path === `${BASE}/people`) return { people: [FINN, ANA] } as T
  if (refuse && method !== 'GET') throw { detail: { code: refuse } }
  if (method === 'PUT' && path === `${BASE}/${KIND}/7/guest-link`) {
    const body = init?.body as { expires_on: string | null; password?: string | null; options?: Record<string, boolean> }
    const held = state.guest.link
    const hasPassword = body.password === undefined ? held?.has_password === true : body.password !== null
    const options = { show_notes: false, ...held?.options, ...body.options }
    state = {
      ...state,
      guest: {
        ...state.guest,
        link: { url: 'https://lists.example.com/l/abc', feed: null, since: null, expires_on: body.expires_on, readable: true, holds: true, has_password: hasPassword, options },
      },
    }
  }
  return state as T
}

async function settle(): Promise<void> {
  for (let turn = 0; turn < 5; turn += 1) {
    await act(async () => {
      await Promise.resolve()
    })
  }
}

async function open(): Promise<void> {
  await act(async () => {
    root.render(
      <NexuiLanguage language="de">
        <ShareDialog kind={KIND} id={7} name="Wünsche" request={request} base={BASE} onClose={() => undefined} />
      </NexuiLanguage>,
    )
  })
  await settle()
}

const byTest = (id: string) => box.ownerDocument.querySelector<HTMLElement>(`[data-testid="${id}"]`)
const checkbox = (id: string) => byTest(id) as HTMLInputElement | null
const field = () => byTest('share-guest-password-field') as HTMLInputElement | null
const puts = () => calls.filter((call) => call.method === 'PUT' && call.path.endsWith('/guest-link')).map((call) => call.body)

async function click(element: HTMLElement | null | undefined): Promise<void> {
  expect(element).toBeTruthy()
  await act(async () => {
    element!.click()
  })
  await settle()
}

async function type(input: HTMLInputElement | HTMLSelectElement | null, value: string): Promise<void> {
  expect(input).toBeTruthy()
  await act(async () => {
    const proto = input instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype
    Object.getOwnPropertyDescriptor(proto, 'value')!.set!.call(input, value)
    input!.dispatchEvent(new Event(input instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }))
  })
}

beforeEach(() => {
  calls = []
  state = fresh()
  refuse = null
  box = document.createElement('div')
  document.body.appendChild(box)
  root = createRoot(box)
})

afterEach(() => {
  act(() => root.unmount())
  box.remove()
})

describe('nexteilen link for guests (since 0.2.0)', () => {
  it('shows neither password nor switches where the kind offers none, and before the link exists', async () => {
    state = fresh(false)
    await open()
    expect(byTest('share-guest-password')).toBeNull()
    await click(byTest('share-guest-make'))
    expect(puts()).toEqual([{ expires_on: null }])
    expect(byTest('share-guest-password')).toBeNull()
    expect(byTest('share-guest-options')).toBeNull()
  })

  it('sets a password, keeps it unseen, changes and takes it away; an empty one never reaches the server', async () => {
    await open()
    await click(byTest('share-guest-make'))
    expect(checkbox('share-guest-password-on')?.checked).toBe(false)
    expect(field()).toBeNull()
    await click(byTest('share-guest-password-on'))
    await click(byTest('share-guest-password-save'))
    expect(puts()).toHaveLength(1)
    expect(byTest('share-guest-password')?.textContent).toContain('Gib ein Passwort ein.')
    await type(field(), 'Pflaumenbaum 7')
    await click(byTest('share-guest-password-save'))
    expect(puts()[1]).toEqual({ expires_on: null, password: 'Pflaumenbaum 7' })
    expect(field()?.value).toBe('')
    expect(checkbox('share-guest-password-on')?.checked).toBe(true)
    expect(byTest('share-guest-password')?.textContent).toContain('Ein Passwort ist festgelegt.')
    expect(box.textContent).not.toContain('Pflaumenbaum 7')
    await type(field(), 'Kirschbaum 8')
    await click(byTest('share-guest-password-save'))
    expect(puts()[2]).toEqual({ expires_on: null, password: 'Kirschbaum 8' })
    await click(byTest('share-guest-password-on'))
    expect(puts()[3]).toEqual({ expires_on: null, password: null })
    expect(checkbox('share-guest-password-on')?.checked).toBe(false)
  })

  it('keeps what was typed and says why when the server refuses the password', async () => {
    await open()
    await click(byTest('share-guest-make'))
    await click(byTest('share-guest-password-on'))
    await type(field(), 'zu kurz')
    refuse = 'share_password_invalid'
    await click(byTest('share-guest-password-save'))
    expect(field()?.value).toBe('zu kurz')
    expect(box.textContent).toContain('Gib ein Passwort ein.')
  })

  it("sends a switch of the link alone with its last day, and shows it as the server holds it", async () => {
    await open()
    await click(byTest('share-guest-make'))
    const notes = () => checkbox('share-guest-option-show_notes')
    expect(byTest('share-guest-options')?.textContent).toContain('Notizen zeigen')
    expect(notes()?.checked).toBe(false)
    await click(notes())
    expect(puts()[1]).toEqual({ expires_on: null, options: { show_notes: true } })
    expect(notes()?.checked).toBe(true)
  })
})

describe('nexteilen HandoverQuestion (since 0.2.0)', () => {
  const things: HandoverThing[] = [
    { kind: KIND, id: 7, name: 'Wünsche', people: [ANA, FINN], guest: true },
    { kind: KIND, id: 9, name: 'Urlaub', people: [FINN], guest: false },
  ]

  async function show(value: HandoverChoices, onChange: (next: HandoverChoices) => void, given = things): Promise<void> {
    await act(async () => {
      root.render(
        <NexuiLanguage language="de">
          <HandoverQuestion name="Olga" things={given} value={value} onChange={onChange} />
        </NexuiLanguage>,
      )
    })
  }

  it('asks per thing who takes it, nobody meaning the trash, and says what happens to the guest link', async () => {
    let chosen: HandoverChoices = {}
    await show(chosen, (next) => (chosen = next))
    const selects = [...box.querySelectorAll<HTMLSelectElement>('[data-testid="share-handover-choice"]')]
    expect(selects).toHaveLength(2)
    expect([...selects[0]!.options].map((option) => option.textContent)).toEqual(['Niemandem: in den Papierkorb', 'Ana Other', 'Finn Friend'])
    expect(box.textContent).toContain('„Wünsche“ übergeben an')
    expect(box.textContent).toContain('Ohne Übergabe erlischt sein Link für Gäste.')
    await type(selects[0]!, '2')
    expect(chosen).toEqual({ [handoverKey(things[0]!)]: '2' })
    await show(chosen, (next) => (chosen = next))
    expect(box.textContent).not.toContain('Ohne Übergabe erlischt sein Link für Gäste.')
  })

  it('says that nothing is shared where nothing is, and reads only the answer it knows', async () => {
    await show({}, () => undefined, [])
    expect(byTest('share-handover-none')?.textContent).toContain('Olga teilt nichts mit anderen.')
    expect(readHandover({ things: [{ kind: KIND, id: 7, name: 'Wünsche', people: [FINN], guest: true }, { kind: 3 }] })).toHaveLength(1)
    expect(readHandover('nonsense')).toEqual([])
    calls = []
    const answer = await makeShareApi(request, BASE).handover(1)
    expect(calls[0]?.path).toBe(`${BASE}/accounts/1/handover`)
    expect(answer).toEqual([])
  })
})
