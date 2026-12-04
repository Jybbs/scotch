import { describe, expect, it } from 'vitest'

import pieces                   from '../../../../docs/.vitepress/lib/rendered/pieces.json' with { type: 'json' }
import { exampleOf }            from '../../../../docs/.vitepress/lib/methods/example.ts'
import * as squares             from '../../../../docs/.vitepress/lib/methods/squares.ts'
import { type Piece, symbolId } from '../../../../docs/.vitepress/lib/site/pieces.ts'

const methods = exampleOf()

/**
 * Reads the squares a ply's marks name beside the mark each takes.
 */
function marked(ply: number): Record<number, squares.Mark> {
  const marks = squares.marksAt(methods, ply)
  return Object.fromEntries(marks.flatMap((mark, square) => mark ? [[square, mark]] : []))
}

describe('marksAt', () => {
  it.each([
    [
      'each square by the game standing a piece there the ply before the two games meet',
      6, { 11: 'stored', 12: 'submitted', 27: 'submitted', 28: 'stored' }
    ],
    [
      'a square both games stand different pieces on as both where they part',
      18, { 35: 'both', 40: 'submitted', 44: 'stored', 50: 'stored' }
    ],
    ['no square on the starting position', 0, {}]
  ])('marks %s', (_, ply, marks) => {
    expect(marked(ply)).toEqual(marks)
  })
})

describe('pieceMarkup', () => {
  it.each(Object.keys(pieces) as Piece[])('draws the %s from its symbol, holding no drawing of its own', piece => {
    expect(squares.pieceMarkup(piece)).not.toMatch(/<(?:path|circle|g)\b/u)
  })

  it.each(['P', 'N', 'B', 'R', 'Q', 'K'] as Piece[])('draws the white %s once, with no ring', piece => {
    const markup = squares.pieceMarkup(piece)
    expect(markup).not.toContain(squares.HALO)
    expect(markup.match(/<use /gu)).toHaveLength(1)
  })

  it.each(['p', 'n', 'b', 'r', 'q', 'k'] as Piece[])('draws the black %s over a ringed reference', piece => {
    const href = `href="#${symbolId(piece)}"`
    const size = 'width="45" height="45"'
    expect(squares.pieceMarkup(piece)).toContain(`<use class="${squares.HALO}" ${size} ${href}/><use ${size} ${href}/></svg>`)
  })
})

describe('HALO', () => {
  it.each(['--rf', '--rs', '--rw'])('paints the reference it rings through %s', property => {
    expect(squares.HALO).toContain(`[${property}:`)
  })

  it('hides the ring under a ghost', () => {
    expect(squares.HALO).toContain('in-data-ghost:hidden')
  })
})

describe('squareAt', () => {
  it.each([[0, 'translate(0%, 700%)'], [12, 'translate(400%, 600%)'], [63, 'translate(700%, 0%)']])(
    'stands a piece on square %i from a1 in the lower left',
    (square, transform) => {
      expect(squares.squareAt(square)).toBe(transform)
    }
  )
})

describe('MARK_NAMES', () => {
  it.each(squares.MARKS)('names the %s mark as prose', mark => {
    expect(squares.MARK_NAMES[mark]).toReadAsProse()
  })
})
