/** The two shipped languages have the same keys, the same placeholders, and no dashes as pauses. */

import { NEXUI_TEXTS } from '../vendor/nexui'
import de from './de.json'
import en from './en.json'
import es from './es.json'
import fr from './fr.json'
import oidcFr from './oidc.fr.json'
import oidcEn from '../vendor/nexoidc/oidc.en.json'
import oidcEs from '../vendor/nexoidc/oidc.es.json'

function flat(tree: Record<string, unknown>, prefix = ''): Map<string, string> {
  const out = new Map<string, string>()
  for (const [key, value] of Object.entries(tree)) {
    if (value && typeof value === 'object') for (const [k, v] of flat(value as Record<string, unknown>, `${prefix}${key}.`)) out.set(k, v)
    else out.set(prefix + key, String(value))
  }
  return out
}

const german = flat(de)
const english = flat(en)

describe('shipped languages', () => {
  it('have exactly the same keys', () => {
    expect([...german.keys()].filter((key) => !english.has(key))).toEqual([])
    expect([...english.keys()].filter((key) => !german.has(key))).toEqual([])
  })

  it('use the same placeholders for each key', () => {
    const holes = (text: string) => [...text.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort()
    const different = [...german].filter(([key, text]) => JSON.stringify(holes(text)) !== JSON.stringify(holes(english.get(key) ?? '')))
    expect(different.map(([key]) => key)).toEqual([])
  })

  it('never pause with a dash', () => {
    const dashed = [...german, ...english].filter(([, text]) => /[–—]/.test(text))
    expect(dashed.map(([key]) => key)).toEqual([])
  })

  it('say trash in English, never bin', () => {
    expect([...english].filter(([, text]) => /\bbins?\b/i.test(text)).map(([key, text]) => `${key}: ${text}`)).toEqual([])
    // Floor: the trash is still spoken of, so the check above has something to look at.
    expect([...english].filter(([, text]) => /\btrash\b/i.test(text)).length).toBeGreaterThan(0)
  })

  it('count with figures throughout the backup line, never a figure next to a word', () => {
    for (const key of ['server.countNotes_one', 'server.countFiles_one']) {
      expect(german.get(key), key).toContain('{{count}}')
      expect(english.get(key), key).toContain('{{count}}')
    }
  })

  it('call the program version Version in German', () => {
    // The page "Über nexnotes" speaks with the ui kit's words (AboutPage); nexnotes' own say the same.
    expect(NEXUI_TEXTS.de.aboutVersion).toBe('Version')
    expect(NEXUI_TEXTS.de.updatesCurrent).toBe('Das ist die neueste Version.')
  })

  it('never speak of boards, spaces or another app', () => {
    // nexnotes has no areas of its own; nextasks' areas ("Bereiche und Listen" in its card) and nexlore's spaces (a note
    // into nexlore, module verbinden) are their word, and so are nexcanvas' boards and spaces ("Einfügen › Board", verbinden 0.4.0).
    const foreign = [...german, ...english].filter(([key, text]) => (/\bboards?\b|Whiteboard|nexcanvas/i.test(text) && !key.startsWith('boards.')) || (/\bBereich/i.test(text) && !key.startsWith('nextasks.') && !key.startsWith('nexlore.') && !key.startsWith('boards.')))
    expect(foreign.map(([key, text]) => `${key}: ${text}`)).toEqual([])
  })
})

/**
 * French and Spanish (#4) ship too, brought by people who use nexnotes. Each holds every key of the English file, so
 * nothing falls back to English unseen; the French words of the sign-in module come in `oidc.fr.json` beside it, in the
 * shape of the module's own files.
 */
describe.each([
  ['French', fr, oidcFr],
  ['Spanish', es, oidcEs],
])('%s', (_language, own, signIn) => {
  const texts = flat(own)
  const holes = (text: string) => [...text.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort()
  const tags = (text: string) => [...text.matchAll(/<\/?(\w+)>/g)].map((m) => m[0]).sort()

  it('has exactly the keys of English', () => {
    expect([...english.keys()].filter((key) => !texts.has(key))).toEqual([])
    expect([...texts.keys()].filter((key) => !english.has(key))).toEqual([])
  })

  it('uses the placeholders and the markup of English for each key', () => {
    const differ = (pick: (text: string) => string[]) =>
      [...texts].filter(([key, text]) => JSON.stringify(pick(text)) !== JSON.stringify(pick(english.get(key) ?? ''))).map(([key]) => key)
    expect(differ(holes)).toEqual([])
    expect(differ(tags)).toEqual([])
  })

  it('never pauses with a dash', () => {
    expect([...texts].filter(([, text]) => /[–—]/.test(text)).map(([key]) => key)).toEqual([])
  })

  it('has every word of the sign-in module, with its placeholders', () => {
    const module = flat(oidcEn)
    const words = flat(signIn)
    expect([...module.keys()].filter((key) => !words.has(key))).toEqual([])
    expect([...words.keys()].filter((key) => !module.has(key))).toEqual([])
    expect([...words].filter(([key, text]) => JSON.stringify(holes(text)) !== JSON.stringify(holes(module.get(key) ?? ''))).map(([key]) => key)).toEqual([])
  })
})
