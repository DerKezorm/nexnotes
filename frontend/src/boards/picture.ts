/**
 * The picture of a board for a note: nexcanvas draws it as an SVG (the cards on it as their words, rule N5), the page
 * draws that into pixels and the server keeps only the pixels (drawn anew there). The SVG goes into an `<img>` from a
 * blob, so nothing in it runs and nothing outside it loads; it is never put into the page itself.
 */
import { boardsApi } from './api'

/** The width the picture is drawn in (the card shows at most 800 pixels). */
export const PICTURE_WIDTH = 800

/** How an SVG becomes PNG pixels as base64; replaceable for the tests (jsdom draws no pictures). */
export const drawing = {
  toPng: async (svg: string, width: number = PICTURE_WIDTH): Promise<string | null> => {
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
    try {
      const image = new Image()
      image.decoding = 'async'
      image.src = url
      await image.decode()
      const height = Math.max(1, Math.round((width * (image.naturalHeight || 10)) / (image.naturalWidth || 16)))
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const context = canvas.getContext('2d')
      if (!context) return null
      context.drawImage(image, 0, 0, width, height)
      const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/png'))
      if (!blob) return null
      const bytes = new Uint8Array(await blob.arrayBuffer())
      let text = ''
      for (let at = 0; at < bytes.length; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000))
      return btoa(text)
    } catch {
      // A picture the browser cannot draw (or may not read back): the card goes in with name and space only.
      return null
    } finally {
      URL.revokeObjectURL(url)
    }
  },
}

/** The look the page shows now (`lib/theme.ts` marks light on the root, dark is the page without the mark). */
export function pageLook(): 'dark' | 'light' {
  return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark'
}

/** The board's picture as PNG pixels (base64) in the page's look at this moment, or null when there is none to have. */
export async function boardPicture(board: string): Promise<string | null> {
  const { svg } = await boardsApi.picture(board, pageLook())
  return drawing.toPng(svg)
}
