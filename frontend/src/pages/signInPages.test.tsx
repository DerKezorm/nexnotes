/**
 * The pages a person meets around sign-in providers, as the shared sign-in blueprint lays them out: the
 * sign-in page with a button per provider below "or" (only the buttons and the operator's way when the password is
 * off), the code step after a provider that is not trusted with the second factor, an error from the address only as a
 * fixed sentence, the invitation's "Continue with …", the account page's row per provider, and the address a provider
 * offers.
 */
import { act } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import i18n from '../i18n'
import fr from '../i18n/fr.json'

type Answer = { status: number; body: unknown }
type Handler = (method: string, path: string, body: unknown) => Answer | undefined

let handler: Handler = () => undefined
const calls: { method: string; path: string; body: unknown }[] = []

const scene = vi.hoisted(() => ({
  me: null as Record<string, unknown> | null,
  status: 'signedOut' as string,
  assigned: [] as string[],
}))
const assigned = scene.assigned

vi.mock('../lib/providers', async (original) => ({
  ...(await original<typeof import('../lib/providers')>()),
  go: (url: string) => void scene.assigned.push(url),
}))

vi.mock('../state/auth', async (original) => ({
  ...(await original<typeof import('../state/auth')>()),
  useAuth: () => ({ me: scene.me, status: scene.status, setMe: () => undefined, refresh: async () => undefined, signOut: async () => undefined }),
}))

let root: Root
let box: HTMLDivElement

beforeEach(async () => {
  ;(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true
  calls.length = 0
  assigned.length = 0
  handler = () => undefined
  scene.me = null
  scene.status = 'signedOut'
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input)
      const method = init?.method ?? 'GET'
      const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
      calls.push({ method, path, body })
      const answer = handler(method, path, body) ?? { status: 404, body: { detail: { code: 'not_found' } } }
      return new Response(JSON.stringify(answer.body), { status: answer.status, headers: { 'Content-Type': 'application/json' } })
    }),
  )
  box = document.createElement('div')
  document.body.append(box)
  root = createRoot(box)
  await i18n.changeLanguage('en')
})

afterEach(() => {
  act(() => root.unmount())
  box.remove()
  vi.unstubAllGlobals()
})

async function settle(): Promise<void> {
  for (let i = 0; i < 8; i++) await act(async () => await Promise.resolve())
}

async function render(node: React.ReactNode, at = '/'): Promise<void> {
  await act(async () => {
    root.render(<MemoryRouter initialEntries={[at]}>{node}</MemoryRouter>)
  })
  await settle()
}

const providers = [
  { slug: 'authentik', label: 'authentik' },
  { slug: 'entra', label: 'Microsoft' },
]
const buttons = () => [...box.querySelectorAll('button')].map((button) => button.textContent)
const click = async (text: string) => {
  const found = [...box.querySelectorAll('button')].find((button) => button.textContent === text)
  expect(found, text).toBeDefined()
  await act(async () => found!.click())
  await settle()
}

describe('the sign-in page', () => {
  it('has the password form, the line "or" and a button per provider in the order of the list', async () => {
    const { LoginPage } = await import('./AuthPages')
    handler = (_m, path) => (path === '/api/auth/methods' ? { status: 200, body: { password: true, providers } } : undefined)
    await render(<LoginPage />, '/login?next=%2Fb%2F5')
    expect(box.querySelector('input[type="password"]')).not.toBeNull()
    expect([...box.querySelectorAll('div')].some((node) => node.textContent === i18n.t('oidc.login.or'))).toBe(true)
    expect(buttons().filter((text) => text?.startsWith('Sign in with'))).toEqual(['Sign in with authentik', 'Sign in with Microsoft'])
    await click('Sign in with Microsoft')
    expect(assigned).toEqual(['/api/oidc/entra/start?next=%2Fb%2F5'])
  })

  it("with the password off shows only the buttons, and small the operator's way with the password", async () => {
    const { LoginPage } = await import('./AuthPages')
    handler = (_m, path) => (path === '/api/auth/methods' ? { status: 200, body: { password: false, providers } } : undefined)
    await render(<LoginPage />, '/login')
    expect(box.querySelector('input[type="password"]')).toBeNull()
    expect([...box.querySelectorAll('div')].some((node) => node.textContent === i18n.t('oidc.login.or'))).toBe(false)
    await click(i18n.t('oidc.login.operator'))
    expect(box.querySelector('input[type="password"]')).not.toBeNull()
    expect(buttons()).toContain('Sign in with authentik')
  })

  it('says an error from the address in the fixed words, an unknown one never as it stands', async () => {
    const { LoginPage } = await import('./AuthPages')
    handler = (_m, path) => (path === '/api/auth/methods' ? { status: 200, body: { password: true, providers } } : undefined)
    await render(<LoginPage />, '/login?error=oidc_no_account')
    expect(box.querySelector('[role="alert"]')?.textContent).toBe(i18n.t('oidc.error.oidc_no_account'))
    act(() => root.unmount())
    root = createRoot(box)
    await render(<LoginPage />, '/login?error=%3Cb%3Ewhatever_code')
    const alert = box.querySelector('[role="alert"]')?.textContent ?? ''
    expect(alert).not.toContain('whatever_code')
    expect(alert).toBe(i18n.t('errors.internal_error'))
  })

  it('asks for the code after a provider that does not check the second factor (?step=code)', async () => {
    const { LoginPage } = await import('./AuthPages')
    handler = (_m, path) => (path === '/api/auth/methods' ? { status: 200, body: { password: true, providers } } : undefined)
    await render(<LoginPage />, '/login?step=code')
    expect(box.textContent).toContain(i18n.t('auth.code.title'))
    expect(box.querySelector('input[autocomplete="one-time-code"]')).not.toBeNull()
    expect(buttons()).not.toContain(i18n.t('account.passkeySignIn'))
  })

  it('offers the passkey after a provider as after the password (?step=code&passkey=1, &code=0 without a code)', async () => {
    const { LoginPage } = await import('./AuthPages')
    // A browser that can do passkeys (taken away again below: the other tests run without).
    Object.defineProperty(window, 'PublicKeyCredential', { value: function PublicKeyCredential() {}, configurable: true })
    Object.defineProperty(navigator, 'credentials', { value: { get: vi.fn() }, configurable: true })
    onTestFinished(() => {
      delete (window as { PublicKeyCredential?: unknown }).PublicKeyCredential
      delete (navigator as { credentials?: unknown }).credentials
    })
    handler = (_m, path) => (path === '/api/auth/methods' ? { status: 200, body: { password: true, providers } } : undefined)
    await render(<LoginPage />, '/login?step=code&passkey=1')
    expect(box.querySelector('input[autocomplete="one-time-code"]')).not.toBeNull()
    expect(buttons()).toContain(i18n.t('account.passkeySignIn'))
    act(() => root.unmount())
    root = createRoot(box)
    await render(<LoginPage />, '/login?step=code&passkey=1&code=0')
    expect(box.textContent).toContain(i18n.t('account.passkeysHint'))
    expect(box.querySelector('input[autocomplete="one-time-code"]')).toBeNull()
    expect(buttons()).toContain(i18n.t('account.passkeySignIn'))
  })
})

describe('the invitation page', () => {
  it('offers "Continue with …" per provider below "or", taking the invitation along', async () => {
    const { InvitePage } = await import('./AuthPages')
    handler = (_m, path) => {
      if (path.startsWith('/api/invite/')) return { status: 200, body: { role: null, by: 'Robin', min_password: 12, signed_in_as: null } }
      if (path === '/api/auth/methods') return { status: 200, body: { password: true, providers } }
      return undefined
    }
    await render(
      <Routes>
        <Route path="/invite/:token" element={<InvitePage />} />
      </Routes>,
      '/invite/abc',
    )
    expect([...box.querySelectorAll('div')].some((node) => node.textContent === i18n.t('oidc.login.or'))).toBe(true)
    expect(buttons().filter((text) => text?.startsWith('Continue with'))).toEqual(['Continue with authentik', 'Continue with Microsoft'])
    await click('Continue with authentik')
    expect(assigned).toEqual(['/api/oidc/authentik/start?invite=abc'])
  })
})

describe('the account page', () => {
  const me = { id: 2, name: 'alex', display_name: '', avatar: null, role: 'member', sign_in: 'password', email: '', provider_email: '', two_factor: false }

  /** A row of the server's answer (`linking.overview`), as an account with a password has it. */
  const row = (change: Record<string, unknown>) => ({ managed: '', linked: false, only: false, confirm: 'password', confirm_label: '', ...change })
  const list = () => box.querySelector<HTMLElement>('[data-testid="my-providers"]')!
  const dialog = () => document.querySelector<HTMLElement>('[role="dialog"]')
  const press = async (name: string) => {
    const found = [...list().querySelectorAll('button')].find((button) => button.getAttribute('aria-label') === name)
    expect(found, name).toBeDefined()
    await act(async () => found!.click())
    await settle()
  }
  const send = async () => {
    await act(async () => dialog()!.querySelector('form')!.requestSubmit())
    await settle()
  }
  const typePassword = (words: string) => {
    const field = dialog()!.querySelector<HTMLInputElement>('input[type="password"]')!
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, words)
    act(() => void field.dispatchEvent(new Event('input', { bubbles: true })))
  }

  async function account(at: string, mine: Record<string, unknown>[], change: Record<string, unknown> = {}) {
    const { AccountTab } = await import('./settings/AccountTab')
    scene.me = { ...me, ...change }
    scene.status = 'signedIn'
    handler = (method, path) => {
      if (path === '/api/oidc/me') return { status: 200, body: mine }
      if (path === '/api/locales') return { status: 200, body: [] }
      if (path === '/api/oidc/entra/link' && method === 'POST') return { status: 200, body: { url: 'https://login.example.com/authorize' } }
      if (path === '/api/oidc/me/address') return { status: 200, body: { ...me, ...change, email: 'alex@example.com', provider_email: '' } }
      if (path === '/api/auth/me') return { status: 200, body: { ...me, ...change } }
      return undefined
    }
    await render(<AccountTab />, at)
  }

  it('has a row per provider with its state; "Link" asks for the password first', async () => {
    await account('/account?tab=security', [
      row({ slug: 'authentik', label: 'authentik', linked: true, managed: 'authentik' }),
      row({ slug: 'entra', label: 'Microsoft' }),
    ])
    const rows = [...box.querySelectorAll('[data-testid="my-providers"] li')]
    expect(rows.map((row) => row.textContent)).toEqual([
      `authentik${i18n.t('oidc.account.linked')}${i18n.t('oidc.account.unlink')}`,
      `Microsoft${i18n.t('oidc.account.notLinked')}${i18n.t('oidc.account.link')}`,
    ])
    await press('Link: Microsoft')
    // The password is asked in a dialog of the shared kit (ConfirmDialog), as in nexmail.
    typePassword('secret words')
    await send()
    expect(calls.find((call) => call.path === '/api/oidc/entra/link')?.body).toEqual({ password: 'secret words' })
    expect(assigned).toEqual(['https://login.example.com/authorize'])
  })

  it('back from linking names the provider by its button, not its short name', async () => {
    await account('/account?linked=entra', [row({ slug: 'entra', label: 'Microsoft', linked: true })])
    expect(box.textContent).toContain(i18n.t('oidc.account.linkedTo', { name: 'Microsoft' }))
  })

  it('says that the profile is saved, and that a provider is linked, in one green notice of the shared kit, as nexmail does', async () => {
    await account('/account?linked=entra', [row({ slug: 'entra', label: 'Microsoft', linked: true })])
    const plain = (line: Element | null) => {
      expect(line).not.toBeNull()
      expect(line!.className).toContain('var(--nexui-ok)')
      return line!.textContent
    }
    expect(plain(box.querySelector('[role="status"]'))).toBe(i18n.t('oidc.account.linkedTo', { name: 'Microsoft' }))

    const shown = handler
    handler = (method, path, body) =>
      path === '/api/me/profile' && method === 'PUT' ? { status: 200, body: { ...me, display_name: 'Alex A.' } } : shown(method, path, body)
    const name = box.querySelector<HTMLInputElement>('input[autocomplete="name"]')!
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(name, 'Alex A.')
    act(() => void name.dispatchEvent(new Event('input', { bubbles: true })))
    await act(async () => name.closest('form')!.requestSubmit())
    await settle()
    expect(calls.find((call) => call.path === '/api/me/profile')?.body).toEqual({ display_name: 'Alex A.', email: '' })
    expect(plain(box.querySelector('[role="status"]'))).toBe(i18n.t('me.profile.saved'))
  })

  it('keeps the last link of an account without a password, and says so', async () => {
    await account('/account?tab=security', [row({ slug: 'entra', label: 'Microsoft', linked: true, only: true, confirm: 'provider', confirm_label: 'Microsoft' })], { sign_in: 'oidc' })
    expect(buttons()).not.toContain(i18n.t('oidc.account.unlink'))
    expect(box.textContent).toContain(i18n.t('oidc.account.only', { name: 'Microsoft' }))
  })

  it('links a second provider for an account without a password: no password asked, the dialog names who confirms', async () => {
    await account('/settings/security', [
      row({ slug: 'authentik', label: 'authentik', linked: true, only: true, confirm: 'provider', confirm_label: 'authentik' }),
      row({ slug: 'entra', label: 'Microsoft', confirm: 'provider', confirm_label: 'authentik' }),
    ], { sign_in: 'oidc' })
    expect(list().textContent).toContain(i18n.t('oidc.account.textProvider', { name: 'authentik' }))
    await press('Link: Microsoft')
    expect(dialog()!.textContent).toContain(i18n.t('oidc.account.confirmFirst', { name: 'authentik' }))
    expect(dialog()!.querySelector('input')).toBeNull()
    await send()
    expect(calls.find((call) => call.path === '/api/oidc/entra/link')?.body).toEqual({ password: '' })
    expect(assigned).toEqual(['https://login.example.com/authorize'])
  })

  it('says a wrong password in the dialog and takes the next try; unlinking reads the list again and says so', async () => {
    const { AccountTab } = await import('./settings/AccountTab')
    let linked = true
    await account('/settings/security', [])
    const shown = handler
    handler = (method, path, body) => {
      if (path === '/api/oidc/me') return { status: 200, body: [row({ slug: 'authentik', label: 'authentik', linked }), row({ slug: 'entra', label: 'Microsoft' })] }
      if (path === '/api/oidc/entra/link' && (body as { password: string }).password !== 'secret words') return { status: 401, body: { detail: { code: 'wrong_password' } } }
      if (path === '/api/oidc/authentik/link' && method === 'DELETE') {
        linked = false
        return { status: 200, body: null }
      }
      return shown(method, path, body)
    }
    act(() => root.unmount())
    root = createRoot(box)
    await render(<AccountTab />, '/settings/security')
    await press('Link: Microsoft')
    typePassword('not mine')
    await send()
    expect(dialog()!.textContent).toContain(i18n.t('errors.wrong_password'))
    expect(assigned).toEqual([])
    typePassword('secret words')
    await send()
    expect(assigned).toEqual(['https://login.example.com/authorize'])
    act(() => root.unmount())
    root = createRoot(box)
    await render(<AccountTab />, '/settings/security')
    await press('Unlink: authentik')
    expect(list().textContent).toContain(i18n.t('oidc.account.unlinkedFrom', { name: 'authentik' }))
    expect([...list().querySelectorAll('button')].map((button) => button.getAttribute('aria-label'))).toEqual(['Link: authentik', 'Link: Microsoft'])
  })

  it('says once, in the box, why a linking failed', async () => {
    await account('/settings/security?error=oidc_confirm_mismatch', [row({ slug: 'entra', label: 'Microsoft' })])
    expect(list().textContent).toContain(i18n.t('oidc.error.oidc_confirm_mismatch'))
    expect(box.textContent!.split(i18n.t('oidc.error.oidc_confirm_mismatch'))).toHaveLength(2)
  })

  it('offers the address a provider knows; taking it asks the own password, then the server', async () => {
    await account('/account', [row({ slug: 'entra', label: 'Microsoft', linked: true })], { provider_email: 'alex@example.com' })
    const offer = box.querySelector('[data-testid="mail-offer"]')?.textContent ?? ''
    expect(offer).toContain(i18n.t('account.providerEmailOffer', { provider: 'Microsoft' }))
    expect(offer).toContain('alex@example.com')
    await click(i18n.t('account.providerEmailTake'))
    expect(calls.some((call) => call.path === '/api/oidc/me/address')).toBe(false)
    const field = document.querySelector<HTMLInputElement>('input[autocomplete="current-password"]')!
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, 'secret words')
    act(() => void field.dispatchEvent(new Event('input', { bubbles: true })))
    await act(async () => field.form!.requestSubmit())
    await settle()
    const taken = calls.find((call) => call.method === 'POST' && call.path === '/api/oidc/me/address')
    expect(taken?.body).toEqual({ password: 'secret words' })
  })

  it.each([
    ['en', "The address is your account's now."],
    ['de', 'Adresse übernommen.'],
  ])('says that the offered address counts, or with a mail server that its link comes first (%s)', async (language, counts) => {
    await i18n.changeLanguage(language)
    for (const waiting of ['', 'alex@example.com']) {
      await account('/account', [row({ slug: 'entra', label: 'Microsoft', linked: true })], { sign_in: 'oidc', provider_email: 'alex@example.com' })
      const shown = handler
      handler = (method, path, body) =>
        path === '/api/oidc/me/address' && method === 'POST' ? { status: 200, body: { ...me, email: waiting ? '' : 'alex@example.com', pending_email: waiting } } : shown(method, path, body)
      await click(i18n.t('account.providerEmailTake'))
      expect(box.querySelector('[role="status"]')!.textContent).toBe(waiting ? i18n.t('account.emailConfirmSent', { email: waiting }) : counts)
      act(() => root.unmount())
      root = createRoot(box)
    }
  })

  it('does not say in French that somebody else has the address', () => {
    expect(fr.me.emailTaken).toBe('L’adresse est maintenant celle de votre compte.')
  })

  it('an account without a password that has to sign in again first gets the button to its provider, back to this page', async () => {
    await account('/settings/profile', [row({ slug: 'entra', label: 'Microsoft', linked: true, only: true })], { sign_in: 'oidc', provider_email: 'alex@example.com' })
    const shown = handler
    const refusal = { status: 403, body: { detail: { code: 'fresh_sign_in_required', message: 'x', minutes: 5, providers: [{ slug: 'entra', label: 'Microsoft' }] } } }
    handler = (method, path, body) =>
      (path === '/api/me/profile' && method === 'PUT') || path === '/api/oidc/me/address' ? refusal : shown(method, path, body)
    const again = () => box.querySelector('[data-testid="sign-in-again"] button')
    const field = box.querySelector<HTMLInputElement>('input[autocomplete="email"]')!
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, 'new@example.com')
    act(() => void field.dispatchEvent(new Event('input', { bubbles: true })))
    expect(again()).toBeNull()
    await act(async () => field.form!.requestSubmit())
    await settle()
    expect(box.textContent).toContain(i18n.t('errors.fresh_sign_in_required', { minutes: 5 }))
    await click('Sign in with Microsoft')
    const here = encodeURIComponent(window.location.pathname + window.location.search)
    expect(assigned).toEqual([here === '%2F' ? '/api/oidc/entra/start?fresh=1' : `/api/oidc/entra/start?next=${here}&fresh=1`])
    // Taking the offered address goes the same way.
    act(() => root.unmount())
    root = createRoot(box)
    const { AccountTab } = await import('./settings/AccountTab')
    await render(<AccountTab />, '/settings/profile')
    expect(again()).toBeNull()
    await click(i18n.t('account.providerEmailTake'))
    expect(again()?.textContent).toContain('Sign in with Microsoft')
  })

  it('gets it in the dialogs of Security too: new codes, the app switched off, a passkey', async () => {
    vi.stubGlobal('PublicKeyCredential', class {})
    Object.defineProperty(navigator, 'credentials', { value: {}, configurable: true })
    const refusal = { status: 403, body: { detail: { code: 'fresh_sign_in_required', message: 'x', minutes: 5, providers: [{ slug: 'entra', label: 'Microsoft' }] } } }
    const dialog = () => document.body.querySelector<HTMLElement>('[role="dialog"]')
    const again = () => document.body.querySelector<HTMLElement>('[data-testid="sign-in-again"]')
    const press = async (label: string, within: ParentNode) => {
      const found = [...within.querySelectorAll('button')].filter((button) => button.textContent?.trim() === label).at(-1)
      expect(found, label).toBeDefined()
      await act(async () => found!.click())
      await settle()
    }
    // What an earlier way back left in the address does not come along.
    window.history.replaceState(null, '', '/settings/security?linked=entra')
    for (const [open, name] of [['recovery-codes-new', 'account.recoveryCodesNew'], ['totp-remove', 'account.totpRemove'], ['', 'account.passkeyAdd']]) {
      assigned.length = 0
      await account('/settings/security', [row({ slug: 'entra', label: 'Microsoft', linked: true, only: true })], {
        sign_in: 'oidc', two_factor: true, factor_state: 'active', two_factor_recovery_left: 5, passkeys: 0, passkeys_can_add: true,
      })
      const shown = handler
      handler = (method, path, body) => (method === 'POST' && /recovery|disable|begin/.test(path) ? refusal : shown(method, path, body))
      if (open) await act(async () => box.querySelector<HTMLElement>(`[data-testid="${open}"]`)!.click())
      else await press(i18n.t(name), box)
      await settle()
      expect(again(), name).toBeNull()
      await press(i18n.t(name), dialog()!)
      expect(dialog()!.contains(again()), name).toBe(true)
      expect(dialog()!.textContent).toContain(i18n.t('errors.fresh_sign_in_required', { minutes: 5 }))
      await press('Sign in with Microsoft', again()!)
      expect(assigned).toEqual(['/api/oidc/entra/start?next=%2Fsettings%2Fsecurity&fresh=1'])
      act(() => root.unmount())
      root = createRoot(box)
    }
    window.history.replaceState(null, '', '/')
    delete (navigator as { credentials?: unknown }).credentials
  })
})
