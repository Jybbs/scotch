import { describe, expect, it, vi } from 'vitest'

import rendered from '../../../../docs/.vitepress/lib/rendered/tie.json' with { type: 'json' }

import * as numbers from '../../../../docs/.vitepress/lib/data/numbers.ts'
import * as tags from '../../../../docs/.vitepress/lib/data/tags.ts'
import * as tie from '../../../../docs/.vitepress/lib/data/tie.ts'

const ORDINALS = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth']

/**
 * Reads a rating tag from the rendered tie as the index does, a whole number
 * from 1 to the ceiling or none.
 */
function ratingOf(text: string): number | null {
  const value = Number(text)
  return /^\d+$/u.test(text) && value > 0 && value <= rendered.ceiling ? value : null
}

/**
 * Reads the ratings of each rendered game as a pair, `null` for a side with none.
 */
const RATINGS = rendered.games.map(({ tags: held }) => [ratingOf(held.WhiteElo), ratingOf(held.BlackElo)] as const)

/**
 * Reads the value the order sorts the game at `at` by, the mean of two ratings
 * or the one there is.
 */
function keyOf(at: number): number | null {
  const [white, black] = RATINGS[at]!
  return white !== null && black !== null ? (white + black) / 2 : (white ?? black)
}

/**
 * Counts the ratings the game at `at` carries.
 */
function ratedOf(at: number): number {
  return RATINGS[at]!.filter((rating) => rating !== null).length
}

const [first] = tie.tiedGames
const single = tie.tiedGames.find((game) => game.rated === 1)!
const unrated = tie.tiedGames.find((game) => game.rated === 0)!
const paired = tie.tiedGames.filter((game) => game.rated === 2)

/**
 * Lists the tied games the mean bin at `at` holds.
 */
function heldIn(at: number): tie.TiedGame[] {
  const { high, low } = tie.meanBins[at]!
  return paired.filter((game) => (low ?? -Infinity) <= game.key! && game.key! < (high ?? Infinity))
}

/**
 * Writes how a sentence ranks a game at `rank` among its kind, counted from 0.
 */
function highestAt(rank: number): string {
  return rank ? `the ${ORDINALS[rank]} highest` : 'the highest'
}

/**
 * Writes the places of `games` and the verb that follows them, as the readout does.
 */
function placesOf(games: readonly tie.TiedGame[]): string {
  return games.length === 1 ? `game ${games[0]!.place} does` : `games ${games[0]!.place} to ${games.at(-1)!.place} do`
}

describe('the tied games', () => {
  it('reads each tied game’s ratings and the value the order sorts it by, in the order a tie takes', () => {
    expect(tie.tiedGames.map((game) => [game.place, game.rated, game.key])).toEqual(
      rendered.games.map((_, at) => [at + 1, ratedOf(at), keyOf(at)])
    )
    expect(first!.name).toBe([rendered.games[0]!.tags.White, rendered.games[0]!.tags.Black].map((name) => name.split(',')[0]).join(' – '))
    const places = tie.ratingKinds.map((kind) => kind.games.map((game) => game.place))
    expect(places.flat()).toEqual(tie.tiedGames.map((game) => game.place))
    expect(tie.ratingKinds.map((kind) => kind.rated)).toEqual([2, 1, 0])
    expect(numbers.summed(tie.ratingKinds.map((kind) => kind.count))).toBe(tags.TAGS.every.games)
  })

  it('orders the games by ratings carried and then by the value, highest first', () => {
    const rated = tie.tiedGames.map((game) => game.rated)
    expect(rated).toEqual(rated.toSorted((a, b) => b - a))
  })

  it.each([2, 1])('orders the games carrying %i ratings by the value, highest first', (count) => {
    const keys = tie.tiedGames.filter((game) => game.rated === count).map((game) => game.key!)
    expect(keys).toEqual(keys.toSorted((a, b) => b - a))
  })

  it.each([
    [{ games: 1, high: 2200, low: null }, 'under 2200'],
    [{ games: 1, high: 2250, low: 2200 }, 'from 2200 to under 2250'],
    [{ games: 1, high: null, low: 2850 }, 'of 2850 or more']
  ])('names the means a bin holds', (bin, phrase) => {
    expect(tie.meanPhrase(bin)).toBe(phrase)
  })

  it.each([
    ['2785', 2785],
    ['1', 1],
    [String(rendered.ceiling), rendered.ceiling],
    [String(rendered.ceiling + 1), null],
    ['3000', null],
    ['0', null],
    ['', null],
    ['2700?', null]
  ])('reads the rating tag %j as %j, as the index reads it', (text, value) => {
    expect(tie.rating(text)).toBe(value)
  })

  it('finds the bin a game carrying both ratings falls in, and none for any other', () => {
    expect(paired.every((game) => heldIn(tie.binOf(game)).includes(game))).toBe(true)
    expect(
      tie.tiedGames
        .filter((game) => game.rated < 2)
        .map((game) => tie.binOf(game))
        .every((at) => at === -1)
    ).toBe(true)
  })
})

describe('the readout of the tie order', () => {
  it('lights a tied game, a kind of rating, or a bin, beside the share the meter fills to', () => {
    expect(tie.litBy({ at: single.place - 1, by: 'game' })).toEqual({
      bin: null,
      game: single,
      games: [single],
      kind: 1,
      share: tie.ratingKinds[1]!.share
    })
    expect(tie.litBy({ at: 2, by: 'kind' }).games).toEqual(tie.ratingKinds[2]!.games)
    const bin = tie.binOf(paired[0]!)
    expect(tie.litBy({ at: bin, by: 'bin' })).toEqual({
      bin: bin,
      game: null,
      games: heldIn(bin),
      kind: 0,
      share: tie.meanBins[bin]!.games / tags.TAGS.every.games
    })
  })

  it('reads out a tied game by the rule that set its place', () => {
    const last = paired.at(-1)!
    const held = rendered.games[last.place - 1]!.tags
    expect(tie.panelOf({ at: last.place - 1, by: 'game' })).toEqual({
      big: String(last.place),
      line: `${held.Date.slice(0, 4)} · ${held.Event} · ${held.WhiteElo} · ${held.BlackElo}`,
      sentence:
        `It carries both ratings, so the match sorts it by their mean, ${keyOf(last.place - 1)}, ` +
        `${highestAt(paired.length - 1)} of the ${paired.length} tied games carrying ` +
        `both, so it comes ${ORDINALS[last.place - 1]}.`,
      title: last.name
    })
    expect(tie.panelOf({ at: single.place - 1, by: 'game' }).sentence).toBe(
      `It carries one rating, so it follows the ${paired.length} tied games carrying both and sorts by ` +
        `that rating, ${single.key}, the highest of the ${tie.ratingKinds[1]!.games.length} carrying one, ` +
        `so it comes ${ORDINALS[single.place - 1]}.`
    )
    expect(tie.panelOf({ at: unrated.place - 1, by: 'game' }).sentence).toBe(
      `It carries neither rating, so it comes after the ${unrated.place - 1} rated games and keeps the ` +
        `order the index stores the rest in, as stored game ${numbers.counted(unrated.number)}, so it ` +
        `comes ${ORDINALS[unrated.place - 1]}.`
    )
  })
})

describe('the words of the tie order', () => {
  it.each([0, 1, 2])('reads out kind %i by the tests its games pass and the tied games it holds', (at) => {
    const kind = tie.ratingKinds[at]!
    const panel = tie.panelOf({ at, by: 'kind' })
    expect(panel.title).toBe(`${kind.label}, ${kind.rule}`)
    const held = tie.places(kind.games)
    expect(panel.line).toBe(`${numbers.counted(kind.count)} stored games · the tie’s ${held}`)
    const tied = `, as the tie’s ${placesOf(kind.games)}.`
    expect(panel.sentence.endsWith(tied)).toBe(true)
    expect(tie.kindLead(kind)).toContain(`and take their place ${kind.rule}${tied}`)
    expect(tie.kindLead(kind).endsWith(tied)).toBe(true)
  })

  it('reads out a bin by its share of the games carrying both and the tied games it holds', () => {
    const both = tie.ratingKinds[0]!.count
    const at = tie.binOf(first!)
    const bin = tie.meanBins[at]!
    const panel = tie.panelOf({ at, by: 'bin' })
    expect(panel).toMatchObject({
      big: tie.shared(bin.games / both),
      line: `${numbers.counted(bin.games)} stored games · of those carrying both`,
      title: `A mean ${tie.meanPhrase(bin)}`
    })
    expect(panel.sentence).toBe(
      `${numbers.counted(bin.games)} of the ${numbers.counted(both)} stored games carrying both ratings ` +
        `fall here, as the tie’s ${placesOf(heldIn(at))}.`
    )
    expect(tie.panelOf({ at: 0, by: 'bin' }).sentence).toMatch(/fall here\.$/u)
    expect(tie.panelOf({ at: tie.meanBins.length - 1, by: 'bin' }).title).toBe(`A mean ${tie.meanPhrase(tie.meanBins.at(-1)!)}`)
  })

  it.each([
    [0, '0%'],
    [0.0004, '0.04%'],
    [0.06, '6.0%'],
    [0.92, '92%']
  ])('writes a share of %f as %s', (share, text) => {
    expect(tie.shared(share)).toBe(text)
  })

  it('speaks the ratings each kind of tied game carries', () => {
    const [white, black] = RATINGS[first!.place - 1]!
    expect([first!, single, unrated].map((game) => tie.ratingSpoken(game))).toEqual([
      `rated ${white} and ${black}, a mean of ${first!.key}`,
      `rated ${single.key} on one side alone`,
      'rated on neither side'
    ])
  })
})

describe('the verb of a kind holding one tied game', () => {
  it('reads does in the head and the readout', async () => {
    expect(tie.kindLead({ ...tie.ratingKinds[1]!, games: [single] }).endsWith(`, as the tie’s game ${single.place} does.`)).toBe(true)
    vi.resetModules()
    vi.doMock('../../../../docs/.vitepress/lib/rendered/tie.json', () => ({ default: { ...rendered, games: rendered.games.slice(0, -1) } }))
    const lean = await import('../../../../docs/.vitepress/lib/data/tie.ts')
    vi.doUnmock('../../../../docs/.vitepress/lib/rendered/tie.json')
    const [lone] = lean.ratingKinds[2]!.games
    expect(lean.ratingKinds[2]!.games).toHaveLength(1)
    expect(lean.panelOf({ at: 2, by: 'kind' }).sentence.endsWith(`, as the tie’s game ${lone!.place} does.`)).toBe(true)
  })
})
