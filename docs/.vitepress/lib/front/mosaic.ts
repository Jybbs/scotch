import mark from '../../../assets/mark.svg?raw'

import type { Piece } from '../site/pieces.ts'
import { seeded } from './random.ts'

type Box = { height: number; width: number; x: number; y: number }

/**
 * Which of the mark's two inks fills a region: `run` for the lead paths in
 * `currentColor`, and `accent` for the cobalt paths marked `mark_accent`.
 */
export type Tone = 'accent' | 'run'

/**
 * One inked region of the mark inside a cell: which of the mark's two inks
 * fills it, which piece it holds, and where that piece stands inside the cell
 * in the cell's own units.
 */
interface Part {
  at: Point
  piece: Piece
  tone: Tone
}

/**
 * One cell of the mosaic, in the mark's own units: its corner and its middle,
 * the dominant ink (`run` or `accent`) where it lands in the mark, the piece a
 * whole cell shows, whether the mark's outline or the seam between its two inks
 * cuts it, the share of the scroll at which its piece pours in and the angle it
 * pours in along, its drift (a share between 0 and 1 its course reads), and the
 * inked parts inside it.
 */
export interface Cell {
  angle: number
  at: number
  cut: boolean
  drift: number
  left: number
  parts: readonly Part[]
  piece: Piece
  tone: Tone
  top: number
  x: number
  y: number
}

/**
 * Reads whether a point in the mark's own units lies inside a path.
 */
export type Filled = (x: number, y: number) => boolean

/**
 * The mark laid out as cells, in its own units: the box its drawing fills, each
 * cell, the combined path and the two ink paths as the drawing writes them, the
 * rings those paths close, and the side of one cell.
 */
export interface Mosaic {
  box: Box
  cells: readonly Cell[]
  path: string
  paths: Readonly<Record<Tone, string>>
  rings: readonly (readonly Point[])[]
  size: number
}

/**
 * How the mosaic is laid out: the side of a cell and the samples taken along
 * each of its edges, the least share of a cell the mark must fill for it to
 * hold a piece and the least share for a cell with only one ink to hold a whole
 * piece, how far each cut piece moves from its cell's middle toward the middle
 * of its part, the seed the pieces are drawn from, twice the widest turn a
 * piece's course takes from the line out of the mark's middle, the share of the
 * scroll at which the first piece pours and the share the pours spread across
 * from it, and how many units of height a cell's drift moves its place in the
 * order by. The seam cuts a cell that holds both inks even when the mark fills
 * it.
 */
export interface MosaicTuning {
  cell: number
  first: number
  jitter: number
  least: number
  samples: number
  seed: number
  spread: number
  toward: number
  turn: number
  whole: number
}

/**
 * A point in the mark's own units.
 */
export type Point = readonly [number, number]

const ACCENT_PATH = /\bdata-role="mark_accent"|\bfill="var\(--sc-mark-accent\)"/u
/**
 * The pieces a cell draws from, each a white piece by its symbol.
 */
const KINDS = ['K', 'Q', 'R', 'B', 'N', 'P'] as const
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
  least: 0.2,
  samples: 6,
  seed: 21,
  spread: 0.9,
  toward: 1,
  turn: 1.4,
  whole: 0.8
}

type ToneAt = (x: number, y: number) => Tone | undefined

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

function toneOf(inside: Readonly<Record<Tone, Filled>>): ToneAt {
  return (x, y) => (inside.accent(x, y) ? 'accent' : inside.run(x, y) ? 'run' : undefined)
}

/**
 * Reads where a part's piece stands inside a cut cell, in the middle of the
 * region of that ink, moved from the cell's middle by `toward` of the way, in
 * the cell's own units. When the region is concave or split across a gap so
 * the mean lies outside it, snaps to the nearest sample inside the region.
 * If this grid misses the region, the first sample that identified it stands in.
 */
function centerOf(toneAt: ToneAt, tone: Tone, left: number, top: number, tuning: MosaicTuning, fallback: Point): Point {
  const hits: Point[] = []
  let sx = 0
  let sy = 0
  for (let a = 0; a < STEPS; a++) {
    for (let b = 0; b < STEPS; b++) {
      const x = ((a + 0.5) * tuning.cell) / STEPS
      const y = ((b + 0.5) * tuning.cell) / STEPS
      if (toneAt(left + x, top + y) !== tone) continue
      hits.push([x, y])
      sx += x
      sy += y
    }
  }
  if (hits.length === 0) return fallback
  const middle = tuning.cell / 2
  const cx = middle + (sx / hits.length - middle) * tuning.toward
  const cy = middle + (sy / hits.length - middle) * tuning.toward
  if (toneAt(left + cx, top + cy) === tone) return [cx, cy]
  let best = hits[0]!
  let bestDist = Infinity
  for (const hit of hits) {
    const dist = (hit[0] - cx) ** 2 + (hit[1] - cy) ** 2
    if (dist < bestDist) {
      bestDist = dist
      best = hit
    }
  }
  return best
}

function sharesOf(toneAt: ToneAt, left: number, top: number, tuning: MosaicTuning) {
  const step = tuning.cell / tuning.samples
  const counts = { accent: 0, run: 0 }
  const samples: Partial<Record<Tone, Point>> = {}
  for (let a = 0; a < tuning.samples; a++) {
    for (let b = 0; b < tuning.samples; b++) {
      const x = (a + 0.5) * step
      const y = (b + 0.5) * step
      const hit = toneAt(left + x, top + y)
      if (!hit) continue
      counts[hit]++
      samples[hit] ??= [x, y]
    }
  }
  const total = tuning.samples ** 2
  return { accent: counts.accent / total, run: counts.run / total, samples }
}

/**
 * Builds a reading of whether a point lies inside the region traced by the
 * rings of the whole mark or of one ink alone. A point lies inside when the
 * winding number of the rings about it is nonzero. Each row the reading meets
 * is read once, as where every edge crosses it and the way each one crosses, so
 * a point on that row sums only the crossings to its right.
 */
export function insideOf(rings: Mosaic['rings']): Filled {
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
 * Lays the mark out as cells, leaving out those the outline only grazes. Each
 * cell holds one part for each ink it meets, so a cell the seam cuts holds both
 * a `run` part and an `accent` part. Each part is clipped to its ink's region.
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
  const runRings = ringsOf(paths.run)
  const accentRings = ringsOf(paths.accent)
  const rings = [...runRings, ...accentRings]
  const path = [paths.run, paths.accent].filter(Boolean).join(' ')
  const toneAt = toneOf({ accent: insideOf(accentRings), run: insideOf(runRings) })
  const random = seeded(tuning.seed)
  const pick = (): Piece => KINDS[Math.floor(random() * KINDS.length)]!
  const middle = [box.x + box.width / 2, box.y + box.height / 2] as const
  const center: Point = [tuning.cell / 2, tuning.cell / 2]
  const cells: Cell[] = []

  for (let top = box.y; top < box.y + box.height; top += tuning.cell) {
    for (let left = box.x; left < box.x + box.width; left += tuning.cell) {
      const shares = sharesOf(toneAt, left, top, tuning)
      const share = shares.run + shares.accent
      if (!share || share < tuning.least) continue
      const white = pick()
      let black = pick()
      while (black === white) black = pick()
      const light = random() < 0.5
      const drift = random()
      const piece = light ? white : (black.toLowerCase() as Piece)
      const other = light ? (black.toLowerCase() as Piece) : white
      const both = shares.run > 0 && shares.accent > 0
      const tone: Tone = shares.accent > shares.run ? 'accent' : 'run'
      const cut = share < tuning.whole || both
      const x = left + tuning.cell / 2
      const y = top + tuning.cell / 2
      const angle = Math.atan2(y - middle[1], x - middle[0]) + (drift - 0.5) * tuning.turn
      const part = (ink: Tone): Part => ({
        at: cut ? centerOf(toneAt, ink, left, top, tuning, shares.samples[ink]!) : center,
        piece: tone === ink ? piece : other,
        tone: ink
      })
      const parts = both ? [part('run'), part('accent')] : [part(tone)]
      cells.push({ angle, at: 0, cut, drift, left, parts, piece, tone, top, x, y })
    }
  }

  const place = (cell: Cell): number => cell.drift * tuning.jitter - cell.y
  for (const [rank, cell] of cells.toSorted((a, b) => place(a) - place(b)).entries()) {
    cell.at = tuning.first + (rank / cells.length) * tuning.spread
  }
  return { box, cells, path, paths, rings, size: tuning.cell }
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
