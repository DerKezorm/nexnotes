/**
 * Every language nexnotes ships is really shown: not only its file complete (`complete.test.ts`) and offered in the
 * menus, but its texts on the page. French was offered from 1.11.0 to 1.12.0 and showed English.
 */
import type { i18n as I18n } from 'i18next'

import { ownTexts } from '../vendor/nexui'
import de from './de.json'
import en from './en.json'
import es from './es.json'
import fr from './fr.json'

const FILES: Record<string, object> = { de, en, es, fr }

function flat(tree: object, prefix = ''): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]) => (value && typeof value === 'object' ? flat(value as object, `${prefix}${key}.`) : [[prefix + key, String(value)] as [string, string]]))
}

let i18n: I18n
let shipped: typeof import('.')

beforeAll(async () => {
  // Read when the module loads, so before it does: a browser that speaks French and was never here.
  vi.stubGlobal('fetch', vi.fn(async () => new Response('[]', { status: 200, headers: { 'Content-Type': 'application/json' } })))
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: () => undefined, removeItem: () => undefined })
  vi.stubGlobal('navigator', { languages: ['fr-FR', 'fr', 'en'], language: 'fr-FR' })
  shipped = await import('.')
  i18n = shipped.default
})

afterAll(() => vi.unstubAllGlobals())

describe('the languages nexnotes ships', () => {
  it('speak on the first visit: a French browser gets French at once', () => {
    expect(document.documentElement.lang).toBe('fr')
    expect(i18n.t('common.cancel')).toBe(fr.common.cancel)
    expect(fr.common.cancel).not.toBe(en.common.cancel)
  })

  it('are the ones with a file here', () => {
    expect(Object.keys(shipped.SHIPPED).sort()).toEqual(Object.keys(FILES).sort())
  })

  it.each(Object.keys(FILES))('say every text of their own file after the switch (%s)', async (code) => {
    expect(await shipped.changeLanguage(code, false)).toBe(true)
    // A shared module's words take the place of a group of the same name; those are the module's to test.
    const plain = flat(FILES[code]).filter(([key, text]) => !text.includes('{{') && shipped.SHIPPED[code].texts[key.split('.')[0]] === (FILES[code] as Record<string, unknown>)[key.split('.')[0]])
    expect(plain.length).toBeGreaterThan(900)
    expect(plain.filter(([key, text]) => i18n.t(key) !== text).map(([key]) => key)).toEqual([])
  })

  it('Spanish brings the words of every shared module: they carry none of it in their code', async () => {
    // The page switches to it like to any other, and the cards of the modules speak it too.
    const tables = await Promise.resolve(shipped.moduleTables())
    const brought = shipped.SHIPPED.es.texts._module as Record<string, object>
    expect(Object.keys(brought).sort()).toEqual(Object.keys(tables).sort())
    for (const [name, table] of Object.entries(tables)) {
      const there = new Set(flat(brought[name]).map(([key]) => key))
      expect(flat(table as object).map(([key]) => key).filter((key) => !there.has(key)), name).toEqual([])
    }
    expect(await shipped.changeLanguage('es', false)).toBe(true)
    const words = ownTexts('ui', tables.ui as Record<string, unknown>)
    expect(flat(words)).toEqual(expect.arrayContaining(flat(brought.ui)))
    expect(flat(words)).not.toEqual(flat(tables.ui as object))
  })
})
