import { describe, expect, it } from 'vitest'

import { facesOf } from '../../../../docs/.vitepress/lib/cards/faces.ts'
import { Outliner } from '../../../../docs/.vitepress/lib/readme/outline.ts'
import { partsOf, sessionOf, stepsOf, TIERS } from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { drawBeat } from '../../../../docs/.vitepress/lib/readme/typeset.ts'

describe('sessionOf', () => {
  it.each(Object.keys(TIERS) as (keyof typeof TIERS)[])('reads the %s run with every line in a part', (tier) => {
    const session = sessionOf(tier)
    expect(session.lines).toHaveLength(session.parts.length)
    expect(partsOf(session)).toBeGreaterThanOrEqual(5)
  })
})

describe('stepsOf', () => {
  it('types one character per beat and holds the result across the loop', () => {
    const steps = stepsOf(sessionOf('wide'))
    const typing = steps.slice(
      2,
      steps.findIndex(({ beat }) => beat.suggested)
    )
    expect(typing.map(({ beat }) => beat.typed)).toEqual(Array.from({ length: typing.length }, (_, at) => at + 1))
    expect(new Set(typing.map(({ hold }) => hold))).toEqual(new Set([100]))
    expect(steps.at(-1)!.hold + steps[0]!.hold).toBeGreaterThanOrEqual(6000)
  })

  it('opens on the finished run and ends on it after typing, suggesting, and printing each part', () => {
    const session = sessionOf('wide')
    const steps = stepsOf(session)
    expect(steps[0]!.beat).toMatchObject({ parts: partsOf(session), typed: session.command.length })
    expect(steps.at(-1)!.beat).toEqual(steps[0]!.beat)
    expect(steps.some(({ beat }) => beat.suggested)).toBe(true)
  })
})

describe('drawBeat', () => {
  it('draws the panel headed TERMINAL with the finished run in the scheme’s ground', async () => {
    const session = sessionOf('narrow')
    const svg = await drawBeat(session, stepsOf(session)[0]!.beat, 'dark', new Outliner(facesOf(import.meta.url)))
    expect(svg).toContain(`width="${session.width}"`)
    expect(svg).toContain('fill="#000000"')
    expect(svg).toContain('fill="#81707f"')
  }, 30_000)
})
