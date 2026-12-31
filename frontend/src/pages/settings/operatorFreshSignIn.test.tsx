/**
 * An operator without a password at the two operator pages that ask for a fresh sign-in: deleting a backup (Server ›
 * Storage and backups) and turning the second factor for everybody off (Server › Sign-in). Where the server refuses
 * for want of one, the dialog says so and leads to the provider and back to this page (ui 1.10.0, konten 1.7.0,
 * sicherung 1.2.0); a refusal about something else shows no button.
 */
import { act, type ReactNode } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../../state/auth', async (original) => ({
  ...(await original<typeof import('../../state/auth')>()),
  useAuth: () => ({
    status: 'signedIn',
    me: { id: 1, name: 'robin', display_name: 'Robin', role: 'operator', sign_in: 'oidc', email: 'robin@example.com', language: 'en', timezone: 'UTC' },
    setMe: () => undefined,
    refresh: async () => undefined,
  }),
}))

import i18n, { changeLanguage } from '../../i18n'
import { SignInArea } from './SignInArea'
import { StorageArea } from './StorageArea'

const NAME = 'nexnotes-2026-12-01-030000.zip'
const BACKUPS = {
  schedule: { every: 'daily', time: '03:00', keep: 7 }, zone: 'UTC', running: false, last: null, failure: null, restore_failure: null,
  restore: 'restart', download_password: false, max_upload: 0,
  backups: [{ name: NAME, size: 2048, created: '2026-12-01T03:00:00+00:00', kind: 'scheduled', note: '', version: '1', uploaded: false, locked: false, readable: true, facts: {} }],
}
const OVERVIEW = { app: 'nexnotes', used: 1, parts: [], complete: true, total: 10, disk_used: 1, free: 9, nearly_full: false, where: {}, network: [] }
const VIEW = {
  password_login: true, factor_required: true, passkeys_allowed: true, password_may_go_off: true, factor_may_go_on: true, second_factor_off: false,
  public_url: '', public_url_effective: '', operator_has_password: false,
}

let root: Root
let host: HTMLDivElement
let code: string
const assign = vi.fn()

async function settle() {
  for (let i = 0; i < 6; i++) await act(async () => await new Promise((done) => setTimeout(done, 0)))
}

function answer(method: string, path: string): Response {
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  if (method !== 'GET') return json({ detail: { code, message: '', minutes: 5, providers: [{ slug: 'entra', label: 'Microsoft' }] } }, 403)
  if (path.endsWith('/server/storage')) return json(OVERVIEW)
  if (path.endsWith('/server/storage/backups')) return json(BACKUPS)
  if (path.endsWith('/server/sign-in')) return json(VIEW)
  if (path.endsWith('/oidc/admin/providers')) return json([])
  return json({ detail: { code: 'not_found', message: '' } }, 404)
}

async function show(page: ReactNode, pathname: string) {
  vi.stubGlobal('location', { assign, origin: 'http://localhost', href: `http://localhost${pathname}`, pathname, search: '' })
  await act(async () => root.render(<MemoryRouter initialEntries={[pathname]}>{page}</MemoryRouter>))
  await settle()
}

async function click(target: Element | null | undefined) {
  expect(target).toBeTruthy()
  await act(async () => void (target as HTMLElement).click())
  await settle()
}

const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')
const again = () => dialog()?.querySelector<HTMLElement>('[data-testid="sign-in-again"]')

beforeEach(async () => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => answer(init?.method ?? 'GET', new URL(String(input), 'http://localhost').pathname)))
  await changeLanguage('en')
  code = 'fresh_sign_in_required'
  assign.mockReset()
  host = document.createElement('div')
  document.body.append(host)
  root = createRoot(host)
})
afterEach(() => {
  act(() => root.unmount())
  host.remove()
  vi.unstubAllGlobals()
})

/** Confirms the open dialog: refused about something else first, then for want of a fresh sign-in. */
async function leadsToTheProvider(pathname: string) {
  const confirm = () => click(dialog()!.querySelector('button[type="submit"]'))
  code = 'something_else'
  await confirm()
  expect(dialog()!.querySelectorAll('[role="alert"]').length).toBe(1)
  expect(again()).toBeFalsy()
  code = 'fresh_sign_in_required'
  await confirm()
  expect(dialog()!.querySelectorAll('[role="alert"]').length).toBe(1)
  const ways = [...again()!.querySelectorAll('button')]
  expect(ways.map((way) => way.textContent)).toEqual([i18n.t('oidc.login.button', { name: 'Microsoft' })])
  await click(ways[0])
  expect(assign.mock.calls).toEqual([[`/api/oidc/entra/start?next=${encodeURIComponent(pathname)}&fresh=1`]])
}

describe('an operator without a password', () => {
  it('is led to the provider where deleting a backup needs a fresh sign-in', async () => {
    await show(<StorageArea />, '/settings/storage')
    const row = document.querySelector(`[data-testid="backup-${NAME}"]`)
    await click(row?.querySelector('button[data-icon="Trash2"]'))
    await leadsToTheProvider('/settings/storage')
  })

  it('is led to the provider where the second factor for everybody goes off', async () => {
    await show(<SignInArea />, '/settings/sign-in')
    await click(document.querySelectorAll('[data-card="sign-in"] input[type="checkbox"]')[1])
    await leadsToTheProvider('/settings/sign-in')
  })
})
