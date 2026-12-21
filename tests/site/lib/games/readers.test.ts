import fs   from 'node:fs'
import path from 'node:path'

import { describe, expect, it, vi } from 'vitest'

import { loadReader, mapped } from '../../../../docs/.vitepress/lib/games/readers.ts'
import KEYS           from '../../../../docs/.vitepress/lib/rendered/keys.json' with { type: 'json' }
import { publicDir }  from '../../../../docs/.vitepress/lib/site/paths.ts'
import { module }     from '../../common/store.ts'

const games  = path.join(publicDir(import.meta.url), 'games')
const keyed: Partial<Record<string, string[]>> = KEYS
const read   = await loadReader(module)

describe('loadReader', () => {
  it.each(fs.readdirSync(games))('keys each position of %s as the command line keys it', file => {
    const name   = path.parse(file).name
    const [game] = read(fs.readFileSync(path.join(games, file), 'utf8'))
    expect(keyed).toHaveProperty([name])
    expect(game?.keys).toEqual(keyed[name]?.map(BigInt))
  })

  it('reads the tags in the order python-chess holds them, its placeholders filling the roster', () => {
    const [game] = read('[Opening "Sicilian"]\n[White "Tal"]\n\n1. e4 c5 *\n')
    expect(game?.tags).toEqual({
      Black   : '?',
      Date    : '????.??.??',
      Event   : '?',
      Opening : 'Sicilian',
      Result  : '*',
      Round   : '?',
      Site    : '?',
      White   : 'Tal'
    })
    expect(Object.keys(game!.tags)).toEqual([
      'Event', 'Site', 'Date', 'Round', 'White', 'Black', 'Result', 'Opening'
    ])
  })

  it('stops the mainline at a move it cannot read, recording python-chess’s message', () => {
    const [game] = read('1. e4 e5 2. Qxh7 Nc6 *\n')
    expect(game?.moves).toEqual(['e2e4', 'e7e5'])
    expect(game?.errors).toEqual([
      "illegal san: 'Qxh7' in rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    ])
  })

  it('reads a game for each set of tags in the text, and none from tagless text between two', () => {
    expect(read('[Event "A"]\n1. e4 1-0\n[Event "B"]\n1. d4 *\n\n-----\n').map(game => game.moves))
      .toEqual([['e2e4'], ['d2d4']])
  })
})

describe('WebAssembly reader boundaries', () => {
  it('uses Python decimal digits and escapes unprintable characters in errors', () => {
    const [clock] = read('[FEN "4k3/8/8/8/8/8/8/4K3 w - - ١ ２"]\n\n2. Ka1 *\n')
    expect(clock?.errors[0]).toContain('w - - 1 2')
    const [malformed] = read('[FEN "bad\u0378\u0604\u{13431}"]\n\n*\n')
    expect(malformed?.errors[0]).toContain("'bad\\u0378\\u0604\\U00013431'")
  })

  it('frees every handle when reading the first one throws', () => {
    const dispose = vi.fn<() => void>()
    const handles = Array.from({ length: 3 }, () => ({ [Symbol.dispose]: dispose }))
    expect(() => mapped(handles, () => {
      throw new Error('unreadable')
    })).toThrow('unreadable')
    expect(dispose).toHaveBeenCalledTimes(handles.length)
  })
})
