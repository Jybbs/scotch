import * as pieces                from '../site/pieces.ts'
import type { Example, Position } from './example.ts'

export type Mark = (typeof MARKS)[number]

/**
 * Where a piece stands at a ply and how strongly it shows, a stored piece
 * standing on a square the two games differ on drawn hollow as a ghost.
 */
export interface Placed {
  ghost   : boolean
  opacity : number
  piece   : pieces.Piece
  square  : number
}

/**
 * Each mark a square the two games differ on takes, by which game stands a
 * piece there, which the board washes in that game's color and its key names.
 */
export const MARKS = ['submitted', 'stored', 'both'] as const
/**
 * The name the key gives each mark, the submitted game being the line the page
 * built.
 */
export const MARK_NAMES = {
  both      : 'Both differ',
  stored    : 'Stored alone',
  submitted : 'Line alone'
} as const satisfies Record<Mark, string>
/**
 * The reference to a black piece's drawing drawn under it, which paints every
 * stroke and fill of the drawing as a wide line in the light squares' color,
 * and hidden under a ghost.
 */
export const HALO = '[--rf:color-mix(in_oklab,var(--color-light)_85%,transparent)] '
                  + '[--rs:color-mix(in_oklab,var(--color-light)_85%,transparent)] [--rw:3.4] in-data-ghost:hidden'

function occupancy(position: Position): Map<number, pieces.Piece> {
  return new Map(position.standing.map(({ piece, square }) => [square, piece]))
}

/**
 * Marks each square a ply's two positions differ on with the game standing a
 * piece there, or both where each game stands a different piece.
 */
export function marksAt(example: Example, ply: number): (Mark | undefined)[] {
  const submitted = occupancy(example.submitted[ply]!)
  const stored    = occupancy(example.stored[ply]!)
  const markOf    = (square: number): Mark => {
    if (submitted.has(square) && stored.has(square)) return 'both'
    return submitted.has(square) ? 'submitted' : 'stored'
  }
  return Array.from({ length: 64 }, (_, square) =>
    submitted.get(square) === stored.get(square) ? undefined : markOf(square))
}

/**
 * Writes a piece as a whole SVG of references to its symbol, a black piece
 * drawn over a second reference the `HALO` rings in the light squares' color so
 * it reads on a dark square.
 */
export function pieceMarkup(piece: pieces.Piece): string {
  return pieces.svgOf(pieces.ringed(piece, HALO))
}

/**
 * Reads whether a square is dark or light, a1 being dark.
 */
export function shadeOf(square: number): 'dark' | 'light' {
  return (square + Math.floor(square / 8)) % 2 ? 'light' : 'dark'
}

/**
 * Writes the transform that stands a piece on a square, in shares of the
 * piece's own size, which is one square of the board.
 */
export function squareAt(square: number): string {
  return `translate(${(square % 8) * 100}%, ${(7 - Math.floor(square / 8)) * 100}%)`
}
