/**
 * The focus for a part that is drawn only later: "«" of the list's column after the strip unfolded it, the strip after
 * "«" folded the column. A single frame was not always enough (a list that loads first, a busy machine), and the focus
 * fell to the page. Tried each frame until the part is there, for at most `frames` frames (about two seconds at 60 Hz);
 * given up as soon as the focus went somewhere of its own (a click, a key) meanwhile. Gives a stop.
 */
export function focusWhenThere(find: () => HTMLElement | null | undefined, frames = 120): () => void {
  const before = document.activeElement
  let left = frames
  let handle = 0
  const step = () => {
    const now = document.activeElement
    if (now && now !== before && now !== document.body) return
    const found = find()
    if (found) {
      found.focus()
      return
    }
    left -= 1
    if (left > 0) handle = requestAnimationFrame(step)
  }
  handle = requestAnimationFrame(step)
  return () => cancelAnimationFrame(handle)
}
