import { beforeAll, describe, expect, it } from 'vitest'

import type { Mosaic }                        from '../../../../docs/.vitepress/lib/front/mosaic.ts'
import { SPRITE_TUNING, glyphsOf, spritesOf } from '../../../../docs/.vitepress/lib/front/sprites.ts'
import { DRAWINGS, type Piece }               from '../../../../docs/.vitepress/lib/site/pieces.ts'

const INK    = { glyph: 0.5, page: 'white', stored: 'blue', strength: 0.25, submitted: 'red' }
const WHOLE  = { angle: 0, at: 0, black: 'q', cut: false, drift: 0, left: 0, light: true, top: 0, white: 'K' }
const CUT    = { ...WHOLE, cut: true, light: false, outside: [8, 8], within: [2, 2] }
const BOX    = { height: 10, width: 10, x: 0, y: 0 }
const MOSAIC = { box: BOX, cells: [WHOLE, CUT], path: 'M0 0H10V10Z', rings: [], size: 10 }
const PAD    = 3
const RATIO  = 2
const SCALE  = 3
const SIDE   = 10 * SCALE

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
 * Counts the pixels across a box of a sprite, in the cell's own pixels, that
 * differ from the plain tint of the cell around it.
 */
function drawnOver(canvas: HTMLCanvasElement, tint: number[], box: [number, number, number, number]): number {
  const [left, top, width, height] = box
  const { data } = canvas.getContext('2d')!
    .getImageData((PAD + left) * RATIO, (PAD + top) * RATIO, width * RATIO, height * RATIO)
  let found = 0
  for (let at = 0; at < data.length; at += 4) {
    if (data.slice(at, at + 4).some((channel, offset) => Math.abs(channel - tint[offset]!) > 2)) found++
  }
  return found
}

/**
 * Draws the mosaic's sprites.
 */
function drawn(): ReturnType<typeof spritesOf> {
  return spritesOf(glyphs, INK, MOSAIC as unknown as Mosaic, RATIO, SCALE)
}

beforeAll(async () => {
  glyphs = await glyphsOf()
})

describe('spritesOf', () => {
  it('sizes each sprite to its cell at the drawing scale, beside a margin for its corners', () => {
    const made = drawn()
    expect(made.map(({ pad, side }) => [pad, side])).toEqual([[PAD, SIDE], [PAD, SIDE]])
    expect(made[0]!.canvas.width).toBe(72)
  })

  it('fills a whole cell in the game its shade names, rounded within its margin, and sets its piece in the middle', () => {
    const { canvas } = drawn()[0]!
    const size       = SIDE * SPRITE_TUNING.whole
    expect(canvas.getContext('2d')!.getImageData(0, 0, 1, 1).data[3]).toBe(0)
    expect(pixelAt(canvas, 1, 1)[3]).toBe(0)
    expect(pixelAt(canvas, SIDE / 2, 3)).toEqual(TINTED.red)
    expect(drawnOver(canvas, TINTED.red, [(SIDE - size) / 2, (SIDE - size) / 2, size, size])).toBeGreaterThan(0)
  })

  it("clips a cut cell along the mark's outline, its white piece within and its black outside", () => {
    const { canvas } = drawn()[1]!
    const size       = SIDE * SPRITE_TUNING.cut
    expect(pixelAt(canvas, 24, 6)).toEqual(TINTED.blue)
    expect(pixelAt(canvas, 6, 24)).toEqual(TINTED.red)
    expect(drawnOver(canvas, TINTED.blue, [16, 8, 10, 6])).toBe(0)
    expect(drawnOver(canvas, TINTED.blue, [2 * SCALE - size / 2 + 8, 2 * SCALE - size / 2, size - 8, size - 8])).toBeGreaterThan(0)
    expect(drawnOver(canvas, TINTED.red, [8 * SCALE - size / 2, 8 * SCALE - size / 2 + 6, size - 6, size - 6])).toBeGreaterThan(0)
  })
})

describe('glyphsOf', () => {
  it("decodes each piece's drawing as an image a canvas draws", () => {
    expect(Object.keys(glyphs).toSorted()).toEqual(Object.keys(DRAWINGS).toSorted())
    expect(glyphs.K.src).toMatch(/^data:image\/svg\+xml,/u)
    expect(Object.values(glyphs).map(({ complete, naturalWidth }) => [complete, naturalWidth > 0])).toAllEqual([true, true])
  })
})
