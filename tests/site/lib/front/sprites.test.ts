import { beforeAll, describe, expect, it } from 'vitest'

import type { Mosaic } from '../../../../docs/.vitepress/lib/front/mosaic.ts'
import { SPRITE_TUNING, glyphsOf, spritesOf } from '../../../../docs/.vitepress/lib/front/sprites.ts'
import { DRAWINGS, type Piece } from '../../../../docs/.vitepress/lib/site/pieces.ts'

const INK = { accent: 'blue', glyph: 0.5, page: 'white', run: 'red', strength: 0.25 }
const BASE = { angle: 0, at: 0, cut: false, drift: 0, piece: 'K', top: 0, x: 5, y: 5 }
const WHOLE_RUN = { ...BASE, left: 0, parts: [{ at: [5, 5], piece: 'K', tone: 'run' }], tone: 'run' }
const WHOLE_ACCENT = { ...BASE, left: 10, parts: [{ at: [5, 5], piece: 'q', tone: 'accent' }], piece: 'q', tone: 'accent' }
const CUT_SINGLE = { ...BASE, cut: true, left: 20, parts: [{ at: [7, 3], piece: 'K', tone: 'run' }], tone: 'run' }
const CUT_SEAM = {
  ...BASE,
  cut: true,
  left: 30,
  parts: [
    { at: [7, 3], piece: 'K', tone: 'run' },
    { at: [3, 7], piece: 'q', tone: 'accent' }
  ],
  tone: 'run'
}
const BOX = { height: 10, width: 40, x: 0, y: 0 }
const PATHS = { accent: 'M10 0H20V10H10Z M30 0L40 10H30Z', run: 'M0 0H10V10H0Z M20 0H30V10Z M30 0H40V10Z' }
const MOSAIC = {
  box: BOX,
  cells: [WHOLE_RUN, WHOLE_ACCENT, CUT_SINGLE, CUT_SEAM],
  path: `${PATHS.run} ${PATHS.accent}`,
  paths: PATHS,
  rings: [],
  size: 10
}
const PAD = 3
const RATIO = 2
const SCALE = 3
const SIDE = 10 * SCALE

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
  const { data } = canvas.getContext('2d')!.getImageData((PAD + left) * RATIO, (PAD + top) * RATIO, width * RATIO, height * RATIO)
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
    expect(made.map(({ pad, side }) => [pad, side])).toEqual([
      [PAD, SIDE],
      [PAD, SIDE],
      [PAD, SIDE],
      [PAD, SIDE]
    ])
    expect(made[0]!.canvas.width).toBe(72)
  })

  it('fills each whole cell in its landing ink, rounded within its margin, and sets its piece in the middle', () => {
    const made = drawn()
    const size = SIDE * SPRITE_TUNING.whole
    for (const [index, tint] of [
      [0, TINTED.red],
      [1, TINTED.blue]
    ] as const) {
      const { canvas } = made[index]!
      expect(canvas.getContext('2d')!.getImageData(0, 0, 1, 1).data[3]).toBe(0)
      expect(pixelAt(canvas, 1, 1)[3]).toBe(0)
      expect(pixelAt(canvas, SIDE / 2, 3)).toEqual(tint)
      expect(drawnOver(canvas, tint, [(SIDE - size) / 2, (SIDE - size) / 2, size, size])).toBeGreaterThan(0)
    }
  })

  it('clips a single-tone cut cell strictly to its subpath, leaving outside the mark clear', () => {
    const { canvas } = drawn()[2]!
    const size = SIDE * SPRITE_TUNING.cut
    expect(pixelAt(canvas, 24, 3)).toEqual(TINTED.red)
    expect(pixelAt(canvas, 6, 24)[3]).toBe(0)
    expect(drawnOver(canvas, TINTED.red, [7 * SCALE - size / 2, 3 * SCALE - size / 2, size, size])).toBeGreaterThan(0)
  })

  it('clips a seam cut cell cleanly between both mark inks, each side holding its own piece', () => {
    const { canvas } = drawn()[3]!
    const size = SIDE * SPRITE_TUNING.cut
    expect(pixelAt(canvas, 24, 3)).toEqual(TINTED.red)
    expect(pixelAt(canvas, 22, 27)).toEqual(TINTED.blue)
    expect(drawnOver(canvas, TINTED.red, [7 * SCALE - size / 2, 3 * SCALE - size / 2, size, size])).toBeGreaterThan(0)
    expect(drawnOver(canvas, TINTED.blue, [3 * SCALE - size / 2, 7 * SCALE - size / 2, size, size])).toBeGreaterThan(0)
  })
})

describe('glyphsOf', () => {
  it("decodes each piece's drawing as an image a canvas draws", () => {
    expect(Object.keys(glyphs).toSorted()).toEqual(Object.keys(DRAWINGS).toSorted())
    expect(glyphs.K.src).toMatch(/^data:image\/svg\+xml,/u)
    expect(Object.values(glyphs).map(({ complete, naturalWidth }) => [complete, naturalWidth > 0])).toAllEqual([true, true])
  })
})
