import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { focusWhenThere } from './focusWhenThere'

describe('focusWhenThere', () => {
  let frames: FrameRequestCallback[] = []
  const frame = () => {
    const now = frames
    frames = []
    for (const run of now) run(0)
  }

  beforeEach(() => {
    frames = []
    vi.stubGlobal('requestAnimationFrame', (run: FrameRequestCallback) => frames.push(run))
    vi.stubGlobal('cancelAnimationFrame', () => {
      frames = []
    })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    document.body.innerHTML = ''
  })

  it('NOTES-8 AC-9 focuses a part drawn only some frames later (the column\'s "«" after a list that loads first)', () => {
    focusWhenThere(() => document.querySelector<HTMLElement>('[data-testid="list-collapse"]'))
    frame()
    frame()
    const later = document.createElement('button')
    later.dataset.testid = 'list-collapse'
    document.body.append(later)
    frame()
    expect(document.activeElement).toBe(later)
    expect(frames).toHaveLength(0)
  })

  it('gives up when the focus went somewhere of its own meanwhile, and after its frames', () => {
    const other = document.createElement('input')
    document.body.append(other)
    focusWhenThere(() => document.querySelector<HTMLElement>('#late'))
    other.focus()
    const late = document.createElement('button')
    late.id = 'late'
    document.body.append(late)
    frame()
    expect(document.activeElement).toBe(other)
    expect(frames).toHaveLength(0)

    other.blur()
    late.remove()
    focusWhenThere(() => document.querySelector<HTMLElement>('#late'), 3)
    frame()
    frame()
    frame()
    expect(frames).toHaveLength(0)
  })
})
