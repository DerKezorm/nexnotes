/**
 * NOTES-32 in a real browser: a jump link brings its heading below the note's toolbar, opens the folded section
 * around it and lights it up (AC-3, AC-4); "Zurück" brings the view back (AC-5); the link dialog lists the headings
 * (AC-1). Pictures for the visual check go to NEXNOTES_E2E_SHOTS when it is set.
 */
import { expect, test, type Page } from '@playwright/test'

const TAB = { 'X-Nexnotes-Client': 'tab-e2e-jumps' }
const SHOTS = process.env.NEXNOTES_E2E_SHOTS

const filler = (word: string) => Array.from({ length: 14 }, (_, i) => `${word} ${i + 1}: ein Absatz, damit die Notiz lang genug zum Scrollen ist.`).join('\n\n')

const MARKDOWN = [
  'Inhalt: [Einleitung](#einleitung) · [Tief unten](#tief-unten) · [Weg](#gibt-es-nicht)',
  '# Einleitung',
  filler('Einleitung'),
  '## Mitte',
  filler('Mitte'),
  '### Tief unten',
  'Hier ist das Ziel.',
  filler('Danach'),
].join('\n\n')

async function shot(page: Page, name: string): Promise<void> {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` })
}

async function headingTop(page: Page, text: string): Promise<number> {
  return page.locator('.nn-editor h3, .nn-editor h2, .nn-editor h1', { hasText: text }).first().evaluate((element) => element.getBoundingClientRect().top)
}

test('NOTES-32 AC-1 AC-3 AC-4 AC-5 AC-7 jumping in a real browser', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  const made = await page.request.post('/api/notes', { data: { title: 'Handbuch', markdown: MARKDOWN }, headers: TAB })
  expect(made.ok()).toBeTruthy()
  const { id } = await made.json()
  await page.goto(`/notes/${id}`)
  await expect(page.locator('.nn-editor h3', { hasText: 'Tief unten' })).toBeVisible()

  // Fold "Mitte": "Tief unten" disappears.
  await page.locator('.nn-editor h2', { hasText: 'Mitte' }).locator('.nn-fold').click()
  await expect(page.locator('.nn-editor h3', { hasText: 'Tief unten' })).toBeHidden()

  // A lost target is dashed and says so.
  const lost = page.locator('.nn-editor .nn-jump-gone').first()
  await expect(lost).toHaveAttribute('title', /gibt es nicht mehr|no longer exists/)

  // Ctrl/⌘-click: the section opens, the heading comes below the toolbar and lights up.
  const modifier = process.platform === 'darwin' ? 'Meta' : 'Control'
  await page.locator('.nn-editor a', { hasText: 'Tief unten' }).click({ modifiers: [modifier] })
  const target = page.locator('.nn-editor h3', { hasText: 'Tief unten' })
  await expect(target).toBeVisible()
  await expect(target).toHaveClass(/nn-jump-flash/)
  await page.waitForTimeout(700)
  const top = await headingTop(page, 'Tief unten')
  expect(top).toBeGreaterThan(0)
  expect(top).toBeLessThan(260)
  await shot(page, 'nach-dem-sprung')
  await expect(target).not.toHaveClass(/nn-jump-flash/, { timeout: 3000 })

  // "Zurück": up again to the table of contents.
  await page.getByTestId('jump-back').click()
  await page.waitForTimeout(700)
  await shot(page, 'nach-zurueck')
  await expect(page.locator('.nn-editor a', { hasText: 'Einleitung' }).first()).toBeInViewport()
  // The caret is back in the line of the links, not in the heading after it.
  expect(await page.evaluate(() => window.getSelection()?.anchorNode?.parentElement?.closest('p, h1, h2, h3')?.tagName)).toBe('P')
  await expect(page.getByTestId('jump-back')).toHaveCount(0)

  // The link dialog lists the headings by level.
  await page.locator('.nn-editor p').last().click()
  await page.keyboard.press('End')
  await page.keyboard.press(`${modifier}+Alt+k`)
  await page.getByTestId('link-kind-place').click()
  await expect(page.getByTestId('link-kind-place')).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByTestId('link-place')).toHaveText(['Einleitung', 'Mitte', 'Tief unten'])
  // The colours of the choice fade over.
  if (SHOTS) await page.waitForTimeout(300)
  await shot(page, 'link-dialog')
  await page.getByTestId('link-place').filter({ hasText: 'Einleitung' }).click()
  await expect(page.locator('.nn-editor p').last().locator('a', { hasText: 'Einleitung' })).toHaveCount(1)
})
