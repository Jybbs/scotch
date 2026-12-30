import * as pieces from '../site/pieces.ts'
import type { Cell, Mosaic } from './mosaic.ts'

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
 * The inset on each edge, the margin around the tile, and the size of its
 * piece, each as a share of the cell's side.
 */
export interface SpriteTuning {
  gap: number
  margin: number
  piece: number
}

/**
 * The proportions of each tile on the front page.
 */
export const SPRITE_TUNING: Readonly<SpriteTuning> = { gap: 0.06, margin: 0.1, piece: 0.84 }

/**
 * Fills the square with the cell's ink over the page color and centers one
 * piece on it.
 */
function spriteOf(
  cell: Cell,
  glyphs: Readonly<Record<pieces.Piece, HTMLImageElement>>,
  ink: Ink,
  side: number,
  ratio: number,
  tuning: SpriteTuning
): Sprite {
  const pad = Math.ceil(side * tuning.margin)
  const canvas = document.createElement('canvas')
  canvas.width = Math.ceil((side + pad * 2) * ratio)
  canvas.height = canvas.width
  const context = canvas.getContext('2d')!
  const gap = side * tuning.gap
  const tile = side - 2 * gap
  const size = side * tuning.piece
  const inset = (side - size) / 2

  context.setTransform(ratio, 0, 0, ratio, pad * ratio, pad * ratio)
  context.fillStyle = ink.page
  context.fillRect(gap, gap, tile, tile)
  context.globalAlpha = ink.strength
  context.fillStyle = ink[cell.tone]
  context.fillRect(gap, gap, tile, tile)
  context.globalAlpha = ink.glyph
  context.drawImage(glyphs[cell.piece], inset, inset, size, size)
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
  const side = mosaic.size * scale
  return mosaic.cells.map((cell) => spriteOf(cell, glyphs, ink, side, ratio, tuning))
}
