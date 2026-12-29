import { describe, expect, it } from 'vitest'

import { MOSAIC_TUNING, type Mosaic, insideOf, mosaicOf, ringsOf } from '../../../../docs/.vitepress/lib/front/mosaic.ts'

const SQUARE = '<svg viewBox="0 0 50 50"><path d="M0 0H50V50H0Z"/></svg>'
const TRIANGLE = '<svg viewBox="0 0 50 50"><path d="M0 0L50 50H0Z"/></svg>'
const SPLIT_HALF =
  '<svg viewBox="0 0 50 50"><path fill="currentColor" d="M0 0H25V50H0Z"/><path data-role="mark_accent" fill="var(--sc-mark-accent)" d="M25 0H50V50H25Z"/></svg>'
const SPLIT_SEAM =
  '<svg viewBox="0 0 25 25"><path fill="currentColor" d="M0 0L25 25H0Z"/><path data-role="mark_accent" fill="var(--sc-mark-accent)" d="M0 0H25V25Z"/></svg>'

function toneNear(mosaic: Mosaic, x: number, y: number): string {
  return mosaic.cells.find((cell) => x >= cell.left && x < cell.left + mosaic.size && y >= cell.top && y < cell.top + mosaic.size)!.tone
}

describe('ringsOf', () => {
  it('reads each closed ring of a path in absolute commands', () => {
    expect(ringsOf('M0 0H10V10L0 10Z M20 20H30V30Z')).toEqual([
      [
        [0, 0],
        [10, 0],
        [10, 10],
        [0, 10]
      ],
      [
        [20, 20],
        [30, 20],
        [30, 30]
      ]
    ])
  })

  it('draws a quadratic curve in straight steps ending on its end point', () => {
    const [ring] = ringsOf('M0 0Q10 0 10 10Z')
    expect(ring).toHaveLength(9)
    expect(ring![4]).toEqual([7.5, 2.5])
    expect(ring!.at(-1)).toEqual([10, 10])
  })

  it('draws a cubic curve in straight steps ending on its end point', () => {
    const [ring] = ringsOf('M0 0C0 16 16 16 16 0Z')
    expect(ring).toHaveLength(9)
    expect(ring![4]).toEqual([8, 12])
    expect(ring!.at(-1)).toEqual([16, 0])
  })
})

describe('insideOf', () => {
  const inside = insideOf(ringsOf('M0 0H10V10H0Z M2 2V8H8V2Z'))

  it.each([
    [1, 1, true],
    [5, 5, false],
    [11, 5, false]
  ] as const)('reads the point at %i, %i as inside the mark: %s', (x, y, held) => {
    expect(inside(x, y)).toBe(held)
  })

  it('reads a second point on a row it has already read', () => {
    expect([inside(1, 5), inside(9, 5), inside(5, 5)]).toEqual([true, true, false])
  })

  it('reads a ring wound the same way as the one around it as filled under the nonzero rule', () => {
    expect(insideOf(ringsOf('M0 0H10V10H0Z M2 2H8V8H2Z'))(5, 5)).toBe(true)
  })
})

describe('mosaicOf', () => {
  it('reads the box and separates lead and accent paths the drawing writes', () => {
    const mosaic = mosaicOf(SPLIT_HALF)
    expect(mosaic.box).toEqual({ height: 50, width: 50, x: 0, y: 0 })
    expect(mosaic.paths).toEqual({ accent: 'M25 0H50V50H25Z', run: 'M0 0H25V50H0Z' })
    expect(mosaic.path).toBe('M0 0H25V50H0Z M25 0H50V50H25Z')
    expect(mosaic.size).toBe(MOSAIC_TUNING.cell)
    expect(mosaic.cells).toHaveLength(4)
    expect(mosaic.cells.filter((cell) => cell.left === 0).map((cell) => cell.tone)).toEqual(['run', 'run'])
    expect(mosaic.cells.filter((cell) => cell.left === 25).map((cell) => cell.tone)).toEqual(['accent', 'accent'])
  })

  it('fills every whole cell with one chess piece and its landing tone', () => {
    const { cells } = mosaicOf(SQUARE)
    expect(cells).toHaveLength(4)
    for (const cell of cells) {
      expect(cell.cut).toBe(false)
      expect(cell.tone).toBe('run')
      expect(cell.piece).toMatch(/^[KQRBNPkqrbnp]$/u)
      expect(cell.parts).toEqual([{ at: [MOSAIC_TUNING.cell / 2, MOSAIC_TUNING.cell / 2], piece: cell.piece, tone: 'run' }])
    }
  })

  it("cuts a cell the outline crosses, placing its piece in the mark's lower left part", () => {
    const cut = mosaicOf(TRIANGLE).cells.find((cell) => cell.left + cell.top === 0)!
    expect(cut.cut).toBe(true)
    expect(cut.parts).toHaveLength(1)
    expect(cut.parts[0]!.tone).toBe('run')
    expect(cut.parts[0]!.at[0]).toBeLessThan(MOSAIC_TUNING.cell / 2)
    expect(cut.parts[0]!.at[1]).toBeGreaterThan(MOSAIC_TUNING.cell / 2)
  })

  it('keeps a piece in a narrow strip that falls between placement samples', () => {
    const svg = '<svg viewBox="25 25 25 25"><path d="M30 25H50V50H30Z"/><path data-role="mark_accent" d="M27 25H28V50H27Z"/></svg>'
    const { cells, paths } = mosaicOf(svg)
    const cell = cells[0]!
    const [x, y] = cell.parts.find((part) => part.tone === 'accent')!.at
    expect(insideOf(ringsOf(paths.accent))(cell.left + x, cell.top + y)).toBe(true)
  })

  it('splits a cell that straddles both tones into two parts with distinct pieces', () => {
    const [cell] = mosaicOf(SPLIT_SEAM).cells
    expect(cell!.cut).toBe(true)
    expect(cell!.parts.map((part) => part.tone)).toEqual(['run', 'accent'])
    const [runPart, accentPart] = cell!.parts
    expect(runPart!.at[0]).toBeLessThan(accentPart!.at[0])
    expect(runPart!.at[1]).toBeGreaterThan(accentPart!.at[1])
    expect(runPart!.piece.toUpperCase()).not.toBe(accentPart!.piece.toUpperCase())
  })
})

describe('mosaicOf layout and split-S mark', () => {
  it("sets a cut cell's piece at the cell's middle when the mark fills it whole", () => {
    const middle = MOSAIC_TUNING.cell / 2
    for (const cell of mosaicOf(SQUARE, { ...MOSAIC_TUNING, whole: 2 }).cells) {
      expect(cell.cut).toBe(true)
      expect(cell.parts).toHaveLength(1)
      expect(cell.parts[0]!.at).toEqual([middle, middle])
    }
  })

  it('leaves out a cell the outline only grazes', () => {
    expect(mosaicOf(TRIANGLE).cells.map((cell) => [cell.left, cell.top])).not.toContainEqual([25, 0])
  })

  it('pours from the foot of the mark to its top, spread across the scroll', () => {
    const { cells } = mosaicOf(SQUARE, { ...MOSAIC_TUNING, jitter: 0 })
    const order = cells.toSorted((a, b) => a.at - b.at).map((cell) => cell.y)
    expect(order[0]).toBeGreaterThan(order.at(-1)!)
    expect(Math.min(...cells.map((cell) => cell.at))).toBe(MOSAIC_TUNING.first)
  })

  it('assigns every cell of the split-S mark to the exact subpath where it lands', () => {
    const mosaic = mosaicOf()
    const inside = { accent: insideOf(ringsOf(mosaic.paths.accent)), run: insideOf(ringsOf(mosaic.paths.run)) }
    const opposite = { accent: 'run', run: 'accent' } as const

    expect(mosaic.cells.filter((cell) => cell.tone === 'run').length).toBeGreaterThan(150)
    expect(mosaic.cells.filter((cell) => cell.tone === 'accent').length).toBeGreaterThan(150)

    const landings = mosaic.cells.flatMap((cell) =>
      cell.parts.map((part) => {
        const [px, py] = [cell.left + part.at[0], cell.top + part.at[1]]
        return [inside[part.tone](px, py), inside[opposite[part.tone]](px, py)] as const
      })
    )
    expect(landings).toAllEqual([true, false])
    expect([
      toneNear(mosaic, 110, -560),
      toneNear(mosaic, 320, -266),
      toneNear(mosaic, 320, -175),
      toneNear(mosaic, 530, -210),
      toneNear(mosaic, 320, -502),
      toneNear(mosaic, 320, -595)
    ]).toEqual(['run', 'run', 'run', 'accent', 'accent', 'accent'])
  })

  it('lays the mark out the same way on every call', () => {
    expect(mosaicOf()).toEqual(mosaicOf())
  })
})
