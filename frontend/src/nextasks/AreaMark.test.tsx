import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, describe, expect, it } from 'vitest'

import { AreaMark } from './AreaMark'

let host: HTMLDivElement | null = null

function draw(area: { icon?: string; color?: string }): SVGElement {
  host = document.createElement('div')
  document.body.append(host)
  const root = createRoot(host)
  act(() => root.render(<AreaMark area={area} />))
  return host.querySelector('svg')!
}

afterEach(() => host?.remove())

describe('the marks of nextasks (ui 1.6.0)', () => {
  it("nextasks' own short names are drawn through the kit's catalogue", () => {
    // nextasks' "book" is the closed book, its "open" the open one, "idea" the bulb (nexnotes said otherwise).
    expect(draw({ icon: 'book' }).classList).toContain('lucide-book')
    expect(draw({ icon: 'open' }).classList).toContain('lucide-book-open')
    expect(draw({ icon: 'idea' }).classList).toContain('lucide-lightbulb')
    expect(draw({ icon: 'checklist' }).classList).toContain('lucide-list-checks')
    expect(draw({ icon: 'unicorn' }).classList).toContain('lucide-list')
    expect(draw({}).classList).toContain('lucide-list-checks')
  })
})
