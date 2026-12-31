import { renderAsync } from '@resvg/resvg-js'
import { describe, expect, it } from 'vitest'

import { facesOf } from '../../../../docs/.vitepress/lib/cards/faces.ts'
import { Outliner } from '../../../../docs/.vitepress/lib/readme/outline.ts'
import * as terminal from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { drawMoment } from '../../../../docs/.vitepress/lib/readme/typeset.ts'
import { shotAt } from '../../common/shots.ts'

/**
 * The wide session, its frames, and each move it plays as the frames of one
 * step, every move but the opening hold.
 */
const session = terminal.sessionOf('wide')
const takes = terminal.takesOf(terminal.stepsOf(session))
const MOTIONS = [...Map.groupBy(takes, ({ moment }) => moment.beat).values()]
  .map((group) => ({ move: terminal.moveOf(group[0]!.moment.before, group[0]!.moment.beat), takes: group }))
  .filter(({ move }) => move !== 'hold')
/**
 * Three beats a step apart: the empty prompt, one character typed, and the
 * first part printed.
 */
const [EMPTY, TYPED, PRINTED] = [
  { parts: 0, suggested: false, typed: 0 },
  { parts: 0, suggested: false, typed: 1 },
  { parts: 1, suggested: false, typed: 1 }
]

describe('sessionOf', () => {
  it.each(Object.keys(terminal.TIERS) as terminal.Tier[])('reads the %s run with every line in a part', (tier) => {
    const read = terminal.sessionOf(tier)
    expect(read.lines).toHaveLength(read.parts.length)
    expect(terminal.partsOf(read)).toBeGreaterThanOrEqual(5)
  })
})

describe('stepsOf', () => {
  it('types one character per beat and holds the result across the loop', () => {
    const steps = terminal.stepsOf(session)
    const typing = steps.slice(
      2,
      steps.findIndex(({ beat }) => beat.suggested)
    )
    expect(typing.map(({ beat }) => beat.typed)).toEqual(Array.from({ length: typing.length }, (_, at) => at + 1))
    expect(new Set(typing.map(({ hold }) => hold))).toEqual(new Set([100]))
    expect(steps.at(-1)!.hold + steps[0]!.hold).toBeGreaterThanOrEqual(6000)
  })

  it('opens on the finished run and ends on it after typing, suggesting, and printing each part', () => {
    const steps = terminal.stepsOf(session)
    expect(steps[0]!.beat).toMatchObject({ parts: terminal.partsOf(session), typed: session.command.length })
    expect(steps.at(-1)!.beat).toEqual(steps[0]!.beat)
    expect(steps.some(({ beat }) => beat.suggested)).toBe(true)
  })
})

describe('moveOf', () => {
  it.each([
    { before: PRINTED, beat: EMPTY, move: 'clear' },
    { before: TYPED, beat: PRINTED, move: 'print' },
    { before: TYPED, beat: { ...TYPED, suggested: true }, move: 'suggest' },
    { before: { ...TYPED, suggested: true }, beat: { ...TYPED, typed: 9 }, move: 'accept' },
    { before: EMPTY, beat: TYPED, move: 'type' },
    { before: TYPED, beat: TYPED, move: 'hold' }
  ])('names the move to $move', ({ before, beat, move }) => {
    expect(terminal.moveOf(before, beat)).toBe(move)
  })

  it('names every move the session plays', () => {
    expect(new Set(MOTIONS.map(({ move }) => move))).toEqual(new Set(terminal.MOVES.filter((move) => move !== 'hold')))
  })
})

describe('takesOf', () => {
  it('plays each move at 50 fps, its last frame holding for the rest of its step', () => {
    const played = terminal.takesOf([
      { beat: EMPTY, hold: 1000 },
      { beat: TYPED, hold: 100 },
      { beat: PRINTED, hold: 400 }
    ])
    const printing = Array.from({ length: terminal.SPANS.print / 20 - 1 }, () => 20)
    expect(played.map(({ delay }) => delay)).toEqual([1000, 20, 20, 20, 20, 20, ...printing, 400 - printing.length * 20])
    expect(played.map(({ moment }) => moment.t)).toEqual([0, 20, 40, 60, 80, 100, ...printing.map((_, at) => 20 * (at + 1)), 300])
  })

  it('holds the session for as long as its steps hold', () => {
    const steps = terminal.stepsOf(session)
    expect(takes.reduce((sum, { delay }) => sum + delay, 0)).toBe(steps.reduce((sum, { hold }) => sum + hold, 0))
  })
})

describe('drawMoment', () => {
  it('draws the panel headed TERMINAL with the finished run in the scheme’s ground', async () => {
    const narrow = terminal.sessionOf('narrow')
    const [first] = terminal.takesOf(terminal.stepsOf(narrow))
    const svg = await drawMoment(narrow, first!.moment, 'dark', new Outliner(facesOf(import.meta.url)))
    expect(svg).toContain(`width="${narrow.width}"`)
    expect(svg).toContain('fill="#000000"')
    expect(svg).toContain('fill="#81707f"')
  }, 30_000)

  it.each(MOTIONS)('changes every frame of the $move move until it settles', async ({ takes: frames }) => {
    const drawn = await Promise.all(frames.map(({ moment }) => drawMoment(session, moment, 'dark', shotAt(0).outliner, 3)))
    expect(drawn).toMoveUntilSettled()
  })

  it('ends the loop on the pixels it opens on, so the terminal plays on with no jump', async () => {
    const outliner = new Outliner(facesOf(import.meta.url))
    const [first, last] = await Promise.all(
      [takes[0]!, takes.at(-1)!].map(async ({ moment }) => {
        const svg = await drawMoment(session, moment, 'light', outliner, 2)
        return (await renderAsync(svg, { fitTo: { mode: 'zoom', value: 2 }, font: { loadSystemFonts: false } })).pixels
      })
    )
    expect(Buffer.from(last!).equals(first!)).toBe(true)
  }, 30_000)
})
