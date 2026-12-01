import { describe, expect, it } from 'vitest'

import { LISTED }              from '../../../../docs/.vitepress/lib/data/files.ts'
import { counted }             from '../../../../docs/.vitepress/lib/data/numbers.ts'
import { frontOf }             from '../../../../docs/.vitepress/lib/front/example.ts'
import { beatsOf, commandsOf } from '../../../../docs/.vitepress/lib/front/session.ts'

const commands = commandsOf(frontOf())

describe('beatsOf', () => {
  it('types a command three characters a beat, then prints what it leaves', () => {
    const beats = beatsOf([{ ...commands[0]!, command: 'scotch' }])
    expect(beats).toEqual([
      { done: false, step: 0, typed: 0 },
      { done: false, step: 0, typed: 3 },
      { done: false, step: 0, typed: 6 },
      { done: true, step: 0, typed: 6 }
    ])
  })

  it('stops short of a command whose length the beat does not divide', () => {
    expect(beatsOf([{ ...commands[0]!, command: 'scotch f' }]).at(-2))
      .toEqual({ done: false, step: 0, typed: 8 })
  })

  it('plays every command in turn', () => {
    expect(new Set(beatsOf(commands).map(beat => beat.step))).toEqual(new Set([0, 1, 2]))
  })
})

describe('commandsOf', () => {
  it('lists the three commands a reader runs from a fresh clone', () => {
    expect(commands.map(each => each.command))
      .toEqual(['scotch fetch games', 'scotch index games', 'scotch match game docs/public/games/front.pgn'])
  })

  it("prints each command's own lines from the CLI, the fetch's result ahead of the index's table", () => {
    const text = (at: number): string[] => commands[at]!.out.map(line => line.text)
    const files = counted(LISTED.length)
    expect(commands[0]).toMatchObject({ figure: files })
    expect(text(0).at(-1)).toMatch(new RegExp(`^ +result ${files} fetched of ${files}, `, 'u'))
    expect(text(1).at(-1)).toMatch(/^ +indexed [\d,]+ games into /u)
    expect(text(1).some(line => line.trimStart().startsWith('sections'))).toBe(true)
  })

  it('stops the match report on the run the two games share, ahead of the parting', () => {
    const text = commands[2]!.out.map(line => line.text)
    expect(commands[2]).toMatchObject({ figure: '6' })
    expect(text.at(-1)).toMatch(/^ +shares 6 positions, plies 7–12 and 7–12$/u)
    expect(text.join(' ')).not.toContain('parts')
  })

  it('sets each line of a labeled report in under its label', () => {
    expect(new Set(commands[0]!.out.map(line => line.hang))).toEqual(new Set([10]))
  })
})
