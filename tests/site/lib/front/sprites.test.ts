import { beforeAll, describe, expect, it, vi } from 'vitest'

import { MOSAIC_TUNING, mosaicOf } from '../../../../docs/.vitepress/lib/front/mosaic.ts'
import { SPRITE_TUNING, glyphsOf, spritesOf } from '../../../../docs/.vitepress/lib/front/sprites.ts'
import { DRAWINGS, type Piece } from '../../../../docs/.vitepress/lib/site/pieces.ts'

const INK = { accent: 'blue', glyph: 0.5, page: 'white', run: 'red', strength: 0.25 }
const MOSAIC = mosaicOf(
  '<svg viewBox="0 0 20 10"><path d="M0 0H8V10H0Z M10 0H13V10H10Z"/><path data-role="mark_accent" d="M13 0H20V10H13Z"/></svg>',
  { ...MOSAIC_TUNING, cell: 10 }
)
const PAD = 3
const RATIO = 2
const SCALE = 3
const SIDE = MOSAIC.size * SCALE

const TINTED = { blue: [191, 191, 255, 255], red: [255, 191, 191, 255] }

let glyphs: Record<Piece, HTMLImageElement>

/**
 * Reads a pixel of a sprite from a point in its cell, in the cell's own pixels
 * before the device ratio.
 */
function pixelAt(canvas: HTMLCanvasElement, x: number, y: number): number[] {
  return [...canvas.getContext('2d')!.getImageData((PAD + x) * RATIO, (PAD + y) * RATIO, 1, 1).data]
}

/**
 * Reads the pixels of a tile, including the margin around it.
 */
function pixelsOf(canvas: HTMLCanvasElement): Uint8ClampedArray {
  return canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data
}

/**
 * Draws the mosaic's sprites.
 */
function drawn(glyph = INK.glyph): ReturnType<typeof spritesOf> {
  return spritesOf(glyphs, { ...INK, glyph }, MOSAIC, RATIO, SCALE)
}

beforeAll(async () => {
  glyphs = await glyphsOf()
})

describe('spritesOf', () => {
  it('sizes each sprite to its cell at the drawing scale, beside a margin for its corners', () => {
    const made = drawn()
    expect(made.map(({ pad, side }) => [pad, side])).toEqual([
      [PAD, SIDE],
      [PAD, SIDE]
    ])
    expect(made[0]!.canvas.width).toBe(72)
  })

  it('draws one centered piece per tile without a clip path at either the outline or the seam', () => {
    const clip = vi.spyOn(CanvasRenderingContext2D.prototype, 'clip')
    const draw = vi.spyOn(CanvasRenderingContext2D.prototype, 'drawImage')
    const size = SIDE * SPRITE_TUNING.piece
    const inset = (SIDE - size) / 2
    drawn()
    expect(clip).not.toHaveBeenCalled()
    expect(draw.mock.calls).toEqual(MOSAIC.cells.map(({ piece }) => [glyphs[piece], inset, inset, size, size]))
  })

  it('fills all four corners in one ink, leaves the gap clear, and draws a visible piece', () => {
    const made = drawn()
    const plain = drawn(0)
    for (const [index, tint] of [TINTED.red, TINTED.blue].entries()) {
      const { canvas } = plain[index]!
      expect(pixelAt(canvas, 0, SIDE / 2)[3]).toBe(0)
      for (const x of [3, SIDE - 3]) {
        for (const y of [3, SIDE - 3]) expect(pixelAt(canvas, x, y)).toEqual(tint)
      }
      const base = pixelsOf(canvas)
      expect(pixelsOf(made[index]!.canvas).some((channel, at) => channel !== base[at])).toBe(true)
    }
  })
})

describe('glyphsOf', () => {
  it("decodes each piece's drawing as an image a canvas draws", () => {
    expect(Object.keys(glyphs).toSorted()).toEqual(Object.keys(DRAWINGS).toSorted())
    expect(glyphs.K.src).toMatch(/^data:image\/svg\+xml,/u)
    expect(Object.values(glyphs).map(({ complete, naturalWidth }) => [complete, naturalWidth > 0])).toAllEqual([true, true])
  })
})
