import { describe, expect, it } from 'vitest'

import { EXAMPLES }    from '../../../../docs/.vitepress/lib/viewer/examples.ts'
import { Loaded }      from '../../../../docs/.vitepress/lib/viewer/loaded.ts'
import * as track      from '../../../../docs/.vitepress/lib/viewer/track.ts'
import type { Facing } from '../../../../docs/.vitepress/lib/viewer/trail.ts'

/**
 * Each of the track's colors, a pure one apart from the others so the role a
 * pixel was drawn in reads back from its color.
 */
const COLORS = {
  glyphDark  : '#800000',
  glyphLight : '#008000',
  ink        : '#000080',
  page       : '#ffffff',
  quiet      : '#808000',
  rule       : '#800080',
  run        : '#008080',
  stored     : '#ff0000',
  submitted  : '#00ff00',
  tint       : '#0000ff'
} as const satisfies track.TrackColors

const RGB = Object.entries(COLORS).map(([role, hex]) => [role, [1, 3, 5].map(at => Number.parseInt(hex.slice(at, at + 2), 16))] as const)

type Role = keyof typeof COLORS | 'clear'

/**
 * A box of the drawn canvas in pixels.
 */
interface Box {
  height : number
  left   : number
  top    : number
  width  : number
}

/**
 * The pixels a drawing left on a canvas, each read as the role whose color it
 * is nearest, or as clear where nothing was drawn.
 */
class Drawing {
  readonly #data: ImageData

  constructor(canvas: HTMLCanvasElement) {
    this.#data = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height)
  }

  /**
   * Counts the pixels of a box that read as one of `roles`.
   */
  count(box: Box, ...roles: Role[]): number {
    let found = 0
    for (let y = box.top; y < box.top + box.height; y++) {
      for (let x = box.left; x < box.left + box.width; x++) if (roles.includes(this.role(x, y))) found++
    }
    return found
  }

  /**
   * Reads the raw channels of a box's pixels.
   */
  pixels(box: Box): number[] {
    const out = [] as number[]
    for (let y = box.top; y < box.top + box.height; y++) {
      for (let x = box.left; x < box.left + box.width; x++) {
        const at = (y * this.#data.width + x) * 4
        out.push(...this.#data.data.slice(at, at + 4))
      }
    }
    return out
  }

  /**
   * Reads the role a pixel was drawn in.
   */
  role(x: number, y: number): Role {
    const at           = (y * this.#data.width + x) * 4
    const [r, g, b, a] = this.#data.data.slice(at, at + 4) as unknown as number[]
    if (a === 0) return 'clear'
    return RGB.map(([role, [rr, gg, bb]]) => [role, (r! - rr!) ** 2 + (g! - gg!) ** 2 + (b! - bb!) ** 2] as const)
      .toSorted(([, near], [, far]) => near - far)[0]![0] as Role
  }
}

/**
 * Reads where a column's glyph starts across the track.
 */
function columnAt(loaded: Loaded, cursor: number): number {
  return (cursor - loaded.first) * track.TRACK.column + (track.TRACK.column - track.GLYPH) / 2
}

/**
 * Lists the cursors of a loaded match.
 */
function cursorsOf(loaded: Loaded): number[] {
  return Array.from({ length: loaded.last - loaded.first + 1 }, (_, at) => loaded.first + at)
}

/**
 * Draws a match's track into a canvas from a side, the stored game covered past
 * cursor `covered` where one is given, over a canvas that starts filled so the
 * track's clearing shows.
 */
function drawn(loaded: Loaded, facing: Facing = 'white', covered?: number): Drawing {
  const canvas  = document.createElement('canvas')
  canvas.height = track.TRACK_HEIGHT
  canvas.width  = track.trackWidth(loaded)
  const context = canvas.getContext('2d', { willReadFrequently: true })!
  context.fillStyle = COLORS.stored
  context.fillRect(0, 0, canvas.width, canvas.height)
  track.drawTrack(context, COLORS, facing, loaded, covered)
  return new Drawing(canvas)
}

/**
 * Reads the box of the words under the glyphs.
 */
function footOf(loaded: Loaded): Box {
  return { height: track.TRACK.foot, left: 0, top: track.TRACK_HEIGHT - track.TRACK.foot, width: track.trackWidth(loaded) }
}

/**
 * Reads the box of a row of glyphs across one cursor's column.
 */
function glyphBox(loaded: Loaded, cursor: number, row: keyof typeof track.ROWS): Box {
  return { height: track.GLYPH, left: columnAt(loaded, cursor), top: track.ROWS[row], width: track.GLYPH }
}

/**
 * Counts the pixels of a row of one column that are squares of a board.
 */
function glyphPixels(drawing: Drawing, loaded: Loaded, cursor: number, row: keyof typeof track.ROWS): number {
  return drawing.count(glyphBox(loaded, cursor, row), 'glyphDark', 'glyphLight')
}

describe('drawTrack', () => {
  const loaded = new Loaded(EXAMPLES.match)
  const shared = loaded.shared!
  const match  = drawn(loaded)

  it('clears the whole track before drawing', () => {
    expect([match.role(0, 0), match.role(track.trackWidth(loaded) - 1, track.TRACK_HEIGHT - 1)])
      .toEqual(['clear', 'clear'])
  })

  it('numbers every tenth ply above its column', () => {
    const above    = (cursor: number): Box => ({ height: 12, left: columnAt(loaded, cursor) - 2, top: 2, width: track.TRACK.column - 4 })
    const numbered = cursorsOf(loaded).filter(cursor => match.count(above(cursor), 'quiet') > 0)
    expect(numbered).toEqual(Array.from({ length: Math.floor(loaded.last / 10) + 1 }, (_, at) => at * 10))
  })

  it('names where the two meet and part under their columns in the run’s color', () => {
    const foot  = footOf(loaded)
    const words = (cursor: number): number => match.count({ ...foot, left: columnAt(loaded, cursor), width: 24 }, 'run')
    expect([words(shared.meet) > 0, words(loaded.partAt!) > 0]).toEqual([true, true])
    expect(match.count({ ...foot, width: columnAt(loaded, shared.meet) - 1 }, 'run')).toBe(0)
    expect(match.count({ ...foot, height: foot.top, top: 0 }, 'run')).toBe(0)
  })

})

describe('drawTrack marks', () => {
  const loaded = new Loaded(EXAMPLES.match)
  const shared = loaded.shared!
  const match  = drawn(loaded)

  it('marks each ply a game holds no position at with a dot, and each differing pair with a rule', () => {
    const dots   = loaded.last - EXAMPLES.match.stored!.moves.length
    const pairs  = loaded.last - loaded.first + 1 - dots - shared.length
    const dotted = (cursor: number): boolean => (['submitted', 'stored'] as const).some(row => match.count({
      height : 2,
      left   : columnAt(loaded, cursor) + track.GLYPH / 2 - 1,
      top    : track.ROWS[row] + track.GLYPH / 2 - 1,
      width  : 2
    }, 'rule') === 4)
    const ruled  = (cursor: number): boolean => match.count({
      height : track.TRACK.gap - 12,
      left   : columnAt(loaded, cursor) + track.GLYPH / 2 - 1,
      top    : track.ROWS.submitted + track.GLYPH + 6,
      width  : 2
    }, 'rule') > 0
    expect([cursorsOf(loaded).filter(cursor => dotted(cursor)).length, cursorsOf(loaded).filter(cursor => ruled(cursor)).length])
      .toEqual([dots, pairs])
  })

  it('underlines each differing glyph in its game’s color', () => {
    const lines = loaded.last - loaded.first + 1 - shared.length
    const under = cursorsOf(loaded)
      .filter(cursor => match.role(columnAt(loaded, cursor) + 10, track.ROWS.submitted - 3) === 'submitted')
    expect(under).toHaveLength(lines)
  })

  it('draws each glyph from Black’s side turned about its middle', () => {
    const box    = glyphBox(loaded, 0, 'submitted')
    const white  = match.pixels(box)
    const turned = drawn(loaded, 'black').pixels(box)
    const count  = box.width * box.height
    const flip   = Array.from({ length: count }, (_, at) => turned.slice((count - 1 - at) * 4, (count - at) * 4)).flat()
    expect(flip).toEqual(white)
  })
})

describe('drawTrack across the run the two share', () => {
  const loaded = new Loaded(EXAMPLES.match)
  const shared = loaded.shared!
  const match  = drawn(loaded)

  it('tints every column the two share and draws its position once, midway between the two rows', () => {
    const tinted = cursorsOf(loaded)
      .filter(cursor => match.role(columnAt(loaded, cursor) - 2, track.TRACK.top - 2) === 'tint')
    expect(tinted).toEqual(Array.from({ length: shared.length }, (_, at) => shared.meet + at))
    for (const cursor of tinted) {
      const above = { ...glyphBox(loaded, cursor, 'submitted'), height: track.ROWS.shared - track.ROWS.submitted }
      const below = { ...glyphBox(loaded, cursor, 'shared'), height: track.GLYPH, top: track.ROWS.shared + track.GLYPH }
      expect(match.count(above, 'glyphDark', 'glyphLight')).toBe(0)
      expect(match.count({ ...below, height: track.ROWS.stored + track.GLYPH - below.top }, 'glyphDark', 'glyphLight')).toBe(0)
      expect(glyphPixels(match, loaded, cursor, 'shared')).toBeGreaterThan(0)
    }
  })

  it('draws a glyph in each row of a column the two do not share, and one glyph in a column they do', () => {
    const dots   = loaded.last - EXAMPLES.match.stored!.moves.length
    const apart  = loaded.last - loaded.first + 1 - shared.length
    const run    = new Set(Array.from({ length: shared.length }, (_, at) => shared.meet + at))
    const glyphs = cursorsOf(loaded)
      .filter(cursor => !run.has(cursor))
      .flatMap(cursor => (['submitted', 'stored'] as const).filter(row => glyphPixels(match, loaded, cursor, row) > 0))
    expect(glyphs).toHaveLength(apart * 2 - dots)
  })
})

describe('drawTrack while the stored game is covered', () => {
  const loaded  = new Loaded(EXAMPLES.match)
  const shared  = loaded.shared!
  const stored  = EXAMPLES.match.stored!.moves.length
  const covered = drawn(loaded, 'white', shared.meet)
  const hidden  = Array.from({ length: stored - shared.meet }, (_, at) => shared.meet + 1 + at)

  it('draws no stored position past the cursor, the submitted game’s still drawn in its own row', () => {
    for (const cursor of hidden) {
      expect(glyphPixels(covered, loaded, cursor, 'stored'), `stored ply ${cursor}`).toBe(0)
      expect(glyphPixels(covered, loaded, cursor, 'submitted'), `submitted ply ${cursor}`).toBeGreaterThan(0)
    }
  })

  it('tints only the shared columns up to the cursor', () => {
    const tinted = cursorsOf(loaded)
      .filter(cursor => covered.role(columnAt(loaded, cursor) - 2, track.TRACK.top - 2) === 'tint')
    expect(tinted).toEqual([shared.meet])
  })

  it('outlines and hatches the stored row of each covered column in the rule’s color', () => {
    const outlined = (drawing: Drawing, cursor: number): boolean =>
      drawing.role(columnAt(loaded, cursor), track.ROWS.stored + track.GLYPH / 2) === 'rule'
    const open     = drawn(loaded)
    expect(hidden.map(cursor => [outlined(covered, cursor), outlined(open, cursor)])).toAllEqual([true, false])
    expect(outlined(covered, shared.meet)).toBe(false)
  })

  it('hatches a covered position along rising diagonals, as a covered move on the score sheets is', () => {
    const left = columnAt(loaded, shared.meet + 1)
    const inner = Array.from({ length: track.GLYPH - 2 }, (_, at) => at + 1)
    const sums  = inner.flatMap(y => inner.map(x => [x, y] as const))
      .filter(([x, y]) => covered.role(left + x, track.ROWS.stored + y) === 'rule')
      .map(([x, y]) => (x + y) % track.TRACK.hatch)
    expect(new Set(sums)).toEqual(new Set([0]))
  })
})

describe('drawTrack in its faces', () => {
  it.each([['match', /^500 10px /u], ['alone', /^italic 14px /u]] as const)('leaves the %s track in the face it last wrote in', (name, face) => {
    const context = document.createElement('canvas').getContext('2d')!
    track.drawTrack(context, COLORS, 'white', new Loaded(EXAMPLES[name]))
    expect(context.font).toMatch(face)
  })
})

describe('drawTrack with nothing matched', () => {
  it('says in the stored row that nothing matched, and names no meeting', () => {
    const alone = new Loaded(EXAMPLES.alone)
    const found = drawn(alone)
    const where = { height: track.GLYPH, left: 0, top: track.ROWS.stored, width: track.trackWidth(alone) }
    expect(found.count({ ...where, width: 11 }, 'quiet')).toBe(0)
    expect(found.count(where, 'quiet')).toBeGreaterThan(0)
    expect(found.count(footOf(alone), 'run')).toBe(0)
  })
})

describe('headOf', () => {
  it('stands the head over both rows, a column wide and 6 past the glyphs', () => {
    expect(track.headOf(new Loaded(EXAMPLES.match))).toEqual({ height: 114, top: 14, width: 50 })
  })

  it('stands the head over the submitted row alone where no stored game matched', () => {
    expect(track.headOf(new Loaded(EXAMPLES.alone))).toEqual({ height: 52, top: 14, width: 50 })
  })
})

describe('plyUnder', () => {
  const loaded = new Loaded(EXAMPLES.match)

  it.each([
    [-20, loaded.first],
    [0, loaded.first],
    [track.TRACK.column * 3 + 1, loaded.first + 3],
    [1e6, loaded.last]
  ])('reads the ply under %d pixels from the left, held to the cursor’s range', (x, ply) => {
    expect(track.plyUnder(loaded, x)).toBe(ply)
  })
})

describe('trackWidth', () => {
  it('reads one column for each ply of the cursor’s range', () => {
    const loaded = new Loaded(EXAMPLES.match)
    expect(track.trackWidth(loaded)).toBe((loaded.last - loaded.first + 1) * track.TRACK.column)
  })
})
