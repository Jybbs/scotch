import mark from '../../../assets/mark.svg?raw'

import { DRAWINGS, type Piece } from '../site/pieces.ts'
import { seeded } from './random.ts'

type Box = { height: number; width: number; x: number; y: number }

type Filled = (x: number, y: number) => boolean
type Point = readonly [number, number]
type Tone = 'accent' | 'run'

/**
 * One square tile in the mark's units, with its corner, center, ink, and piece.
 * The piece pours in at the scroll fraction `at`, and its drift varies the
 * start and angle of the pour.
 */
export interface Cell {
  angle: number
  at: number
  drift: number
  left: number
  piece: Piece
  tone: Tone
  top: number
  x: number
  y: number
}

/**
 * The mark's view box, the tiles it contains, and the side of each tile.
 */
export interface Mosaic {
  box: Box
  cells: readonly Cell[]
  size: number
}

/**
 * Each cell spans `cell` units and holds a grid of `samples` points per side.
 * The minimum fraction of samples inside the mark is `least`.
 * The seed sets the pieces and their drift. The pour starts at `first` and
 * spans `spread` of the scroll, with `jitter` in mark units and `turn` in radians.
 */
export interface MosaicTuning {
  cell: number
  first: number
  jitter: number
  least: number
  samples: number
  seed: number
  spread: number
  turn: number
}

const ACCENT_PATH = /\bdata-role="mark_accent"|\bfill="var\(--sc-mark-accent\)"/u
const PIECES = Object.keys(DRAWINGS) as Piece[]
/**
 * The number of straight segments per quadratic (`Q`) or cubic (`C`) curve.
 */
const STEPS = 8
/**
 * The layout every reader meets, a cell 25 units on a side.
 */
export const MOSAIC_TUNING: Readonly<MosaicTuning> = {
  cell: 25,
  first: 0.02,
  jitter: 30,
  least: 0.5,
  samples: 6,
  seed: 21,
  spread: 0.9,
  turn: 1.4
}

function boxOf(svg: string): Box {
  const [x, y, width, height] = /viewBox="([^"]+)"/u.exec(svg)![1]!.split(' ').map(Number) as number[]
  return { height: height!, width: width!, x: x!, y: y! }
}

function pathsOf(svg: string): Record<Tone, string> {
  const accent: string[] = []
  const run: string[] = []
  for (const [, attrs] of svg.matchAll(/<path\b([^>]*)>/gu)) {
    const d = /\bd="([^"]+)"/u.exec(attrs!)?.[1]
    if (!d) continue
    if (ACCENT_PATH.test(attrs!)) accent.push(d)
    else run.push(d)
  }
  return { accent: accent.join(' '), run: run.join(' ') }
}

/**
 * Counts both inks toward the coverage of a cell, then assigns the whole
 * square to the ink with more samples, with the lead ink winning a tie.
 */
function toneOf(inside: Readonly<Record<Tone, Filled>>, left: number, top: number, tuning: MosaicTuning): Tone | undefined {
  const step = tuning.cell / tuning.samples
  let accent = 0
  let run = 0
  for (let row = 0; row < tuning.samples; row++) {
    const y = top + (row + 0.5) * step
    for (let column = 0; column < tuning.samples; column++) {
      const x = left + (column + 0.5) * step
      if (inside.accent(x, y)) accent++
      else if (inside.run(x, y)) run++
    }
  }
  const hits = run + accent
  if (!hits || hits < tuning.least * tuning.samples ** 2) return undefined
  return accent > run ? 'accent' : 'run'
}

/**
 * Reads each row once, recording where the edges of the rings cross it and
 * in which direction. A point lies inside when the crossings to its right
 * give a nonzero winding number.
 */
export function insideOf(rings: readonly (readonly Point[])[]): Filled {
  const rows = new Map<number, (readonly [number, number])[]>()
  const row = (y: number): (readonly [number, number])[] => {
    const crossings = [] as (readonly [number, number])[]
    for (const ring of rings) {
      for (const [index, [ax, ay]] of ring.entries()) {
        const [bx, by] = ring[(index + 1) % ring.length]!
        const way = ay <= y && by > y ? 1 : ay > y && by <= y ? -1 : 0
        if (way) crossings.push([ax + ((y - ay) / (by - ay)) * (bx - ax), way])
      }
    }
    rows.set(y, crossings)
    return crossings
  }
  return (x, y) => {
    let winding = 0
    for (const [at, way] of rows.get(y) ?? row(y)) if (at > x) winding += way
    return winding !== 0
  }
}

/**
 * Lays out one piece per square, leaving out cells the outline only grazes.
 *
 * The pours are ordered from the foot of the mark to its top, each piece's
 * place moved by its drift, and each piece pours in along the line out of the
 * mark's middle through its cell, turned by its drift.
 *
 * Args:
 *   svg    : The mark's drawing, with one or more paths in a single `viewBox`.
 *   tuning : How the mosaic is laid out.
 */
export function mosaicOf(svg = mark, tuning = MOSAIC_TUNING): Mosaic {
  const box = boxOf(svg)
  const paths = pathsOf(svg)
  const inside = { accent: insideOf(ringsOf(paths.accent)), run: insideOf(ringsOf(paths.run)) }
  const random = seeded(tuning.seed)
  const middle = [box.x + box.width / 2, box.y + box.height / 2] as const
  const cells: Cell[] = []

  for (let top = box.y; top < box.y + box.height; top += tuning.cell) {
    for (let left = box.x; left < box.x + box.width; left += tuning.cell) {
      const tone = toneOf(inside, left, top, tuning)
      if (!tone) continue
      const piece = PIECES[Math.floor(random() * PIECES.length)]!
      const drift = random()
      const x = left + tuning.cell / 2
      const y = top + tuning.cell / 2
      const angle = Math.atan2(y - middle[1], x - middle[0]) + (drift - 0.5) * tuning.turn
      cells.push({ angle, at: 0, drift, left, piece, tone, top, x, y })
    }
  }

  const place = (cell: Cell): number => cell.drift * tuning.jitter - cell.y
  for (const [rank, cell] of cells.toSorted((a, b) => place(a) - place(b)).entries()) {
    cell.at = tuning.first + (rank / cells.length) * tuning.spread
  }
  return { box, cells, size: tuning.cell }
}

/**
 * Reads a path written in absolute `M`, `L`, `H`, `V`, `Q`, `C`, and `Z`
 * commands as the rings it closes, each a list of points, every curve drawn as
 * straight steps along it.
 */
export function ringsOf(path: string): Point[][] {
  const rings: Point[][] = []
  let ring: Point[] = []
  let at: Point = [0, 0]

  for (const [, command, values] of path.matchAll(/([MLHVQCZ])([^MLHVQCZ]*)/gu)) {
    const numbers = values!
      .trim()
      .split(/[\s,]+/u)
      .filter(Boolean)
      .map(Number)
    if (command === 'M') ring = [(at = [numbers[0]!, numbers[1]!])]
    if (command === 'L') ring.push((at = [numbers[0]!, numbers[1]!]))
    if (command === 'H') ring.push((at = [numbers[0]!, at[1]]))
    if (command === 'V') ring.push((at = [at[0], numbers[0]!]))
    if (command === 'Q') {
      const [cx, cy, x, y] = numbers as [number, number, number, number]
      const [sx, sy] = at
      for (let step = 1; step <= STEPS; step++) {
        const t = step / STEPS
        const u = 1 - t
        ring.push([u * u * sx + 2 * u * t * cx + t * t * x, u * u * sy + 2 * u * t * cy + t * t * y])
      }
      at = [x, y]
    }
    if (command === 'C') {
      const [c1x, c1y, c2x, c2y, x, y] = numbers as [number, number, number, number, number, number]
      const [sx, sy] = at
      for (let step = 1; step <= STEPS; step++) {
        const t = step / STEPS
        const u = 1 - t
        ring.push([
          u ** 3 * sx + 3 * u * u * t * c1x + 3 * u * t * t * c2x + t ** 3 * x,
          u ** 3 * sy + 3 * u * u * t * c1y + 3 * u * t * t * c2y + t ** 3 * y
        ])
      }
      at = [x, y]
    }
    if (command === 'Z') rings.push(ring)
  }
  return rings
}
