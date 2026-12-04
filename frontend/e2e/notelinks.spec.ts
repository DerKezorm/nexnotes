/**
 * NOTES-33 in a real browser: a link to another note has its symbol (AC-4); Ctrl/⌘-click opens the note in the tab at
 * the heading it names, "Zurück" leads back (AC-3); the target lists the note under "Verweise hierher" (AC-5); `[[`
 * links a note (AC-2); renaming the target takes the link's text along (AC-6). Pictures for the visual check go to
 * NEXNOTES_E2E_SHOTS when it is set.
 */
import { expect, test, type Page } from '@playwright/test'

const TAB = { 'X-Nexnotes-Client': 'tab-e2e-notelinks' }
const SHOTS = process.env.NEXNOTES_E2E_SHOTS

const filler = (word: string) => Array.from({ length: 12 }, (_, i) => `${word} ${i + 1}: ein Absatz, damit die Notiz lang genug zum Scrollen ist.`).join('\n\n')

async function shot(page: Page, name: string): Promise<void> {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` })
}

async function make(page: Page, title: string, markdown: string): Promise<string> {
  const made = await page.request.post('/api/notes', { data: { title, markdown }, headers: TAB })
  expect(made.ok()).toBeTruthy()
  return (await made.json()).id as string
}

test('NOTES-33 AC-2 AC-3 AC-4 AC-5 AC-6 links between notes in a real browser', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  const base = test.info().project.use.baseURL!
  const target = await make(page, 'Projektplan', ['Oben.', filler('Vorher'), '## Ablauf', 'Hier geht es los.', filler('Danach'), filler('Weiter')].join('\n\n'))
  const source = await make(page, 'Wochennotiz', [`Siehe [Projektplan › Ablauf](${base}/notes/${target}#nexnotes-note=ablauf) für alles.`, filler('Text')].join('\n\n'))

  await page.goto(`/notes/${source}`)
  const link = page.locator('.nn-editor a', { hasText: 'Projektplan › Ablauf' })
  await expect(link).toBeVisible()
  // AC-4: the symbol before it.
  await expect(page.locator('.nn-editor .nn-notelink-icon')).toHaveCount(1)
  await expect(page.locator('.nn-editor .nn-notelink').first()).toHaveAttribute('title', /Projektplan/)
  await shot(page, 'verweis')

  // AC-3: Ctrl/⌘-click opens the target in this tab at its heading.
  const modifier = process.platform === 'darwin' ? 'Meta' : 'Control'
  await link.click({ modifiers: [modifier] })
  await expect(page).toHaveURL(new RegExp(`/notes/${target}`))
  const heading = page.locator('.nn-editor h2', { hasText: 'Ablauf' })
  await expect(heading).toHaveClass(/nn-jump-flash/)
  // The smooth scroll comes to rest with the heading below the toolbar.
  await expect.poll(() => heading.evaluate((element) => element.getBoundingClientRect().top), { timeout: 4000 }).toBeLessThan(260)
  expect(await heading.evaluate((element) => element.getBoundingClientRect().top)).toBeGreaterThan(0)
  // AC-5: the target names the note that links here.
  await expect(page.getByTestId('backlink')).toHaveText(['Wochennotiz'])
  await shot(page, 'angekommen')

  // "Zurück" leads to the note of the link.
  await page.getByTestId('jump-back').click()
  await expect(page).toHaveURL(new RegExp(`/notes/${source}`))
  await expect(page.locator('.nn-editor a', { hasText: 'Projektplan › Ablauf' })).toBeInViewport()

  // AC-2: `[[` links a note.
  await page.locator('.nn-editor p').last().click()
  await page.keyboard.press('End')
  await page.keyboard.type(' [[Projekt')
  await expect(page.getByTestId('note-suggestion').first()).toContainText('Projektplan')
  await shot(page, 'klammern')
  await page.keyboard.press('Enter')
  await expect(page.locator('.nn-editor p').last().locator('a', { hasText: /^Projektplan$/ })).toHaveCount(1)

  // AC-1: the link dialog shows one kind at a time; "Andere Notiz" finds the target.
  await page.keyboard.press(`${modifier}+Alt+k`)
  await expect(page.getByTestId('link-kind-address')).toHaveAttribute('aria-checked', 'true')
  await page.getByTestId('link-kind-note').click()
  await expect(page.getByTestId('link-input')).toHaveCount(0)
  await expect(page.getByTestId('link-note').filter({ hasText: 'Projektplan' })).toHaveCount(1)
  // The note itself is not offered.
  await expect(page.getByTestId('link-note').filter({ hasText: 'Wochennotiz' })).toHaveCount(0)
  if (SHOTS) await page.waitForTimeout(300)
  await shot(page, 'andere-notiz')
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('link-notes')).toHaveCount(0)

  // AC-6: renaming the target takes the texts of the links along.
  const renamed = await page.request.put(`/api/notes/${target}/title`, { data: { title: 'Projektplan 2027' }, headers: TAB })
  expect(renamed.ok()).toBeTruthy()
  await expect(page.locator('.nn-editor a', { hasText: 'Projektplan 2027 › Ablauf' })).toHaveCount(1, { timeout: 10_000 })
  await expect(page.locator('.nn-editor p').last().locator('a', { hasText: /^Projektplan 2027$/ })).toHaveCount(1)
})
