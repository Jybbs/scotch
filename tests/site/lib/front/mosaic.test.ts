import { describe, expect, it } from 'vitest'

import { MOSAIC_TUNING, type Mosaic, insideOf, mosaicOf, ringsOf } from '../../../../docs/.vitepress/lib/front/mosaic.ts'

const SQUARE = '<svg viewBox="0 0 50 50"><path d="M0 0H50V50H0Z"/></svg>'
const SPLIT_HALF =
  '<svg viewBox="0 0 50 50"><path fill="currentColor" d="M0 0H25V50H0Z"/><path data-role="mark_accent" fill="var(--sc-mark-accent)" d="M25 0H50V50H25Z"/></svg>'
const EDGES = 'M0 0H10V25H0Z M15 0H25V25H15Z'
const CENTER = 'M10 0H15V25H10Z'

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
  it('reads the box and assigns the two inks to their halves', () => {
    const mosaic = mosaicOf(SPLIT_HALF)
    expect(mosaic.box).toEqual({ height: 50, width: 50, x: 0, y: 0 })
    expect(mosaic.size).toBe(MOSAIC_TUNING.cell)
    expect(mosaic.cells).toHaveLength(4)
    expect(mosaic.cells.filter((cell) => cell.left === 0).map((cell) => cell.tone)).toEqual(['run', 'run'])
    expect(mosaic.cells.filter((cell) => cell.left === 25).map((cell) => cell.tone)).toEqual(['accent', 'accent'])
  })

  it.each([
    [EDGES, CENTER, 'run'],
    [CENTER, EDGES, 'accent'],
    ['M0 0H12.5V25H0Z', 'M12.5 0H25V25H12.5Z', 'run']
  ])('assigns the whole tile to the dominant ink for %s and %s', (run, accent, tone) => {
    const svg = `<svg viewBox="0 0 25 25"><path d="${run}"/><path data-role="mark_accent" d="${accent}"/></svg>`
    const { cells } = mosaicOf(svg)
    expect(cells).toHaveLength(1)
    expect(cells[0]!.tone).toBe(tone)
  })

  it('counts both inks toward coverage and leaves out a cell the outline only grazes', () => {
    const svg = '<svg viewBox="0 0 50 25"><path d="M0 0H8V25H0Z"/><path data-role="mark_accent" d="M8 0H13V25H8Z M25 0H29V25H25Z"/></svg>'
    expect(mosaicOf(svg).cells.map(({ left, tone }) => [left, tone])).toEqual([[0, 'run']])
  })
})

describe('mosaicOf layout and split-S mark', () => {
  it('pours from the foot of the mark to its top, spread across the scroll', () => {
    const { cells } = mosaicOf(SQUARE, { ...MOSAIC_TUNING, jitter: 0 })
    const order = cells.toSorted((a, b) => a.at - b.at).map((cell) => cell.y)
    expect(order[0]).toBeGreaterThan(order.at(-1)!)
    expect(Math.min(...cells.map((cell) => cell.at))).toBe(MOSAIC_TUNING.first)
  })

  it('places one piece in one ink at each distinct cell across both halves of the split S', () => {
    const mosaic = mosaicOf()
    const { cells, size } = mosaic
    expect(new Set(cells.map(({ left, top }) => `${left},${top}`)).size).toBe(cells.length)
    for (const cell of cells) {
      expect(cell.piece).toMatch(/^[KQRBNPkqrbnp]$/u)
      expect(['run', 'accent']).toContain(cell.tone)
      expect([cell.x, cell.y]).toEqual([cell.left + size / 2, cell.top + size / 2])
    }
    expect(cells.filter((cell) => cell.tone === 'run').length).toBeGreaterThan(150)
    expect(cells.filter((cell) => cell.tone === 'accent').length).toBeGreaterThan(150)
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
