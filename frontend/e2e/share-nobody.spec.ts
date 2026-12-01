/**
 * The search of the share dialog (module teilen, 1.3.0), note and folder alike: a name nobody on the server goes by is
 * said right below the field; under it, for everybody, the hint that the operator invites new people, and only the
 * operator gets the link "Open accounts" to Settings › Server › Accounts. Nobody is invited from the dialog itself
 * (decision 6). Runs with `npm run e2e`.
 */
import { expect, test, type Browser, type BrowserContext, type Page } from '@playwright/test'

const TAB = { 'X-Nexnotes-Client': 'tab-e2e-nobody000' }
const NOBODY = 'Nobody on this server goes by that name.'
const HINT = 'The operator invites new people under Settings › Server › Accounts.'

async function member(page: Page, browser: Browser, name: string): Promise<BrowserContext> {
  const invite = await page.request.post('/api/invites', { data: {}, headers: TAB })
  const token = String((await invite.json()).link).split('/invite/')[1]
  const context = await browser.newContext({ storageState: { cookies: [], origins: [] } })
  const email = `${name.toLowerCase().replaceAll(' ', '-')}-${Date.now()}@example.com`
  const made = await context.request.post(`/api/invite/${token}`, { data: { display_name: name, email, password: 'a long e2e member password' }, headers: TAB })
  expect(made.ok()).toBe(true)
  return context
}

async function shareNote(page: Page, title: string): Promise<void> {
  const note = await (await page.request.post('/api/notes', { data: { title, markdown: 'Text' }, headers: TAB })).json()
  await page.goto(`/notes/${note.id}`)
  await page.getByTestId('note-menu').click()
  await page.getByTestId('note-share').click()
  await expect(page.getByTestId('share-dialog')).toBeVisible()
}

test('NOTES-13 AC-1 a name nobody goes by is said under the field; the operator is led to the accounts', async ({ page, browser }) => {
  // Somebody else on the server: alone, the dialog says there is nobody yet instead (share-alone), whatever is typed.
  await (await member(page, browser, `Nobody other ${Date.now().toString(36)}`)).close()
  await shareNote(page, `Nobody ${Date.now().toString(36)}`)
  await page.getByTestId('share-search').fill(`zz-nobody-${Date.now().toString(36)}`)
  await expect(page.getByTestId('share-nobody')).toHaveText(NOBODY)
  await expect(page.getByTestId('share-person')).toHaveCount(0)
  await expect(page.getByTestId('share-invite')).toContainText(HINT)
  await page.getByTestId('share-invite-link').click()
  await expect(page).toHaveURL(/\/settings\/accounts$/)
})

test('NOTES-13 AC-1 a folder\'s dialog says the same; a member gets the hint without the link', async ({ page, browser }) => {
  const context = await member(page, browser, `Nobody member ${Date.now().toString(36)}`)
  const folder = await (await page.request.post('/api/folders', { data: { name: `Share field ${Date.now().toString(36)}` }, headers: TAB })).json()
  await page.goto(`/folder/${folder.id}`)
  await page.getByTestId('folder-more').click()
  await page.getByRole('menuitem', { name: 'Share …' }).click()
  await page.getByTestId('share-search').fill(`zz-nobody-${Date.now().toString(36)}`)
  await expect(page.getByTestId('share-nobody')).toHaveText(NOBODY)
  // A folder has no link for guests.
  await expect(page.getByTestId('share-guest')).toHaveCount(0)
  await page.keyboard.press('Escape')

  const theirs = await context.newPage()
  await shareNote(theirs, 'Member note')
  await theirs.getByTestId('share-search').fill(`zz-nobody-${Date.now().toString(36)}`)
  await expect(theirs.getByTestId('share-nobody')).toHaveText(NOBODY)
  await expect(theirs.getByTestId('share-invite')).toContainText(HINT)
  await expect(theirs.getByTestId('share-invite-link')).toHaveCount(0)
  await context.close()
})
