import * as pieces from '../site/pieces.ts'
import type { Cell, Mosaic, Tone } from './mosaic.ts'

/**
 * The colors the mosaic is drawn in: the page's and the mark's two inks (`run`
 * and `accent`), the share of each ink laid over the page in a cell, and the
 * opacity of each piece.
 */
export interface Ink {
  accent: string
  glyph: number
  page: string
  run: string
  strength: number
}

/**
 * One cell drawn once at the drawing's scale, the canvas holding it, the
 * margin around the cell that leaves room for its corners as it turns, and the
 * cell's side in pixels.
 */
export interface Sprite {
  canvas: HTMLCanvasElement
  pad: number
  side: number
}

/**
 * How a cell is drawn, as shares of its side: the gap between two cells, the
 * rounding of a cell's corners, the margin around it, and the sizes of pieces
 * in whole and cut cells. A cell spanning both inks holds two pieces, one per
 * ink. A single-ink cell holds one piece, even when the outline cuts it.
 */
export interface SpriteTuning {
  cut: number
  gap: number
  margin: number
  round: number
  whole: number
}

/**
 * The cells every reader meets.
 */
export const SPRITE_TUNING: Readonly<SpriteTuning> = { cut: 0.62, gap: 0.06, margin: 0.1, round: 0.16, whole: 0.84 }

/**
 * Fills a cell's square in one of the mark's inks laid over the page's.
 */
function fill(context: CanvasRenderingContext2D, color: string, ink: Ink, side: number): void {
  context.fillStyle = ink.page
  context.fillRect(0, 0, side, side)
  context.globalAlpha = ink.strength
  context.fillStyle = color
  context.fillRect(0, 0, side, side)
  context.globalAlpha = 1
}

/**
 * Sets a piece centered on a point of the cell at a share of its side.
 */
function place(context: CanvasRenderingContext2D, glyph: HTMLImageElement, ink: Ink, share: number, x: number, y: number): void {
  context.globalAlpha = ink.glyph
  context.drawImage(glyph, x - share / 2, y - share / 2, share, share)
  context.globalAlpha = 1
}

/**
 * Draws one cell: clipped to its rounded square and to each inked part's own
 * outline in the mark, filled with that part's ink (`run` or `accent`) over the
 * page and holding its piece, leaving everything outside the mark clear.
 */
function spriteOf(
  cell: Cell,
  glyphs: Readonly<Record<pieces.Piece, HTMLImageElement>>,
  ink: Ink,
  mosaic: Mosaic,
  outlines: Readonly<Record<Tone, Path2D>>,
  ratio: number,
  scale: number,
  tuning: SpriteTuning
): Sprite {
  const side = mosaic.size * scale
  const pad = Math.ceil(side * tuning.margin)
  const canvas = document.createElement('canvas')
  canvas.width = Math.ceil((side + pad * 2) * ratio)
  canvas.height = canvas.width
  const context = canvas.getContext('2d')!
  const gap = side * tuning.gap
  const size = side * (cell.cut ? tuning.cut : tuning.whole)

  context.setTransform(ratio, 0, 0, ratio, pad * ratio, pad * ratio)
  context.beginPath()
  context.roundRect(gap, gap, side - gap * 2, side - gap * 2, side * tuning.round)
  context.clip()
  for (const part of cell.parts) {
    const [px, py] = part.at
    context.save()
    context.setTransform(ratio * scale, 0, 0, ratio * scale, (pad - cell.left * scale) * ratio, (pad - cell.top * scale) * ratio)
    context.clip(outlines[part.tone], 'nonzero')
    context.setTransform(ratio, 0, 0, ratio, pad * ratio, pad * ratio)
    fill(context, ink[part.tone], ink, side)
    place(context, glyphs[part.piece], ink, size, px * scale, py * scale)
    context.restore()
  }
  return { canvas, pad, side }
}

/**
 * Loads each piece's drawing as an image a canvas can draw, resolving once
 * every one has decoded.
 */
export async function glyphsOf(): Promise<Record<pieces.Piece, HTMLImageElement>> {
  const loaded = Object.entries(pieces.DRAWINGS).map(async ([name, drawing]) => {
    const image = new Image()
    image.src = `data:image/svg+xml,${encodeURIComponent(pieces.svgOf(drawing))}`
    await image.decode()
    return [name, image] as const
  })
  return Object.fromEntries(await Promise.all(loaded)) as Record<pieces.Piece, HTMLImageElement>
}

/**
 * Draws every cell of the mosaic once at the scale the drawing shows it at, so
 * a frame only places each cell's canvas.
 *
 * Args:
 *   glyphs : Each piece's drawing, decoded.
 *   ink    : The colors the cells are drawn in.
 *   mosaic : The mark laid out as cells.
 *   ratio  : The device pixel ratio the canvas draws at.
 *   scale  : The pixels one of the mark's units takes.
 *   tuning : How a cell is drawn.
 */
export function spritesOf(
  glyphs: Readonly<Record<pieces.Piece, HTMLImageElement>>,
  ink: Ink,
  mosaic: Mosaic,
  ratio: number,
  scale: number,
  tuning: SpriteTuning = SPRITE_TUNING
): Sprite[] {
  const outlines: Record<Tone, Path2D> = { accent: new Path2D(mosaic.paths.accent), run: new Path2D(mosaic.paths.run) }
  return mosaic.cells.map((cell) => spriteOf(cell, glyphs, ink, mosaic, outlines, ratio, scale, tuning))
}
