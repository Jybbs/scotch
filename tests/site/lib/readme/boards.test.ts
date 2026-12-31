import { describe, expect, it } from 'vitest'

import { mix } from '../../../../docs/.vitepress/lib/identity/colors.ts'
import { boardOf, captionOf, ringOf } from '../../../../docs/.vitepress/lib/readme/boards.ts'
import { sceneOf } from '../../../../docs/.vitepress/lib/readme/scene.ts'
import { scene, shotAt, slidesOf } from '../../common/shots.ts'

/**
 * The two games the preview draws a board for.
 */
const GAMES = ['submitted', 'stored'] as const

/**
 * The preview's scene with the submitted game's first position missing the
 * piece on h1, so the move to ply 1 takes it.
 */
const capturing = (() => {
  const front = sceneOf().front
  const submitted = front.example.submitted.map((position, ply) =>
    ply === 1 ? { ...position, standing: position.standing.filter(({ square }) => square !== 7) } : position
  )
  return sceneOf({ ...front, example: { ...front.example, submitted } })
})()
const { meet, part } = scene.loaded.shared!
/**
 * Each slide the preview plays on each board where a piece moves and none is
 * taken or comes back, so every piece drawn stays opaque throughout.
 */
const SLIDES = slidesOf().flatMap(({ frames, name }) =>
  GAMES.filter((game) => {
    const [before, after] = [frames[0]!.from, frames[0]!.to].map((ply) => scene.front.example[game][ply]!.standing)
    const squares = new Map(before!.map(({ id, square }) => [id, square]))
    const kept = after!.length === squares.size && after!.every(({ id }) => squares.has(id))
    return kept && after!.some(({ id, square }) => squares.get(id) !== square)
  }).map((game) => ({ frames, game, name }))
)
/**
 * Each slide the preview plays into or out of the run the two games share.
 */
const TURNS = slidesOf().filter(({ frames: [first] }) => scene.loaded.sharing(first!.from) !== scene.loaded.sharing(first!.to))
/**
 * Lists each piece a board draws, as the group placing it.
 */
function uses(svg: string): string[] {
  return [...svg.matchAll(/<g [^>]*><use [^>]*\/><\/g>/gu)].map(([use]) => use)
}

describe('boardOf', () => {
  it('draws every piece of the position at its square while the frame holds', async () => {
    expect(uses(await boardOf('submitted', shotAt(0), 0))).toHaveLength(32)
  })

  it('fades out a piece the move takes, and draws nothing of it once taken', async () => {
    const [sliding, taken] = await Promise.all([
      boardOf('submitted', shotAt(0, 1, 50, capturing), 0),
      boardOf('submitted', shotAt(1, 1, 50, capturing), 0)
    ])
    expect(uses(sliding).filter((use) => use.includes('opacity'))).toHaveLength(1)
    expect(uses(taken)).toHaveLength(31)
  })

  it('fades a taken piece back in as the preview slides back to the start', async () => {
    const back = await boardOf('submitted', shotAt(1, 0, 50, capturing), 0)
    expect(uses(back).filter((use) => use.includes('opacity'))).toHaveLength(1)
  })

  it.each(SLIDES)(
    'moves the $game board one device pixel or more each frame of slide $name until every piece lands',
    async ({ frames, game }) => {
      const drawn = await Promise.all(frames.map((frame) => boardOf(game, { ...shotAt(0), frame }, 0)))
      expect(drawn.map((svg) => uses(svg))).toMoveUntilSettled()
    }
  )

  it.each([
    { marks: 0, ply: 0, where: 'at the starting position' },
    { marks: 2, ply: 1, where: 'after a move' }
  ])('outlines $marks squares $where', async ({ marks, ply }) => {
    const svg = await boardOf('submitted', shotAt(ply), 0)
    expect([...svg.matchAll(/stroke-width/gu)]).toHaveLength(marks)
  })
})

describe('captionOf', () => {
  it.each([
    { move: '[Start]', ply: 0 },
    { move: '[1. d4]', ply: 1 }
  ])('names the side and sets $move at ply $ply', async ({ move, ply }) => {
    const svg = await captionOf('stored', 'Grandmaster’s', shotAt(ply), 0)
    expect(svg).toContain('[Grandmaster’s]')
    expect(svg).toContain(move)
  })
})

describe('ringOf', () => {
  it.each(TURNS)('turns the ring one level of a channel or more each frame of slide $name until it settles', ({ frames }) => {
    expect(frames.map((frame) => ringOf('submitted', { ...shotAt(0), frame }, 3))).toMoveUntilSettled()
  })

  it.each([
    { ply: meet, share: 100, where: 'in the run' },
    { ply: part, share: 0, where: 'where the games part' }
  ])('rings the board in the run mixed $share% into its color $where', ({ ply, share }) => {
    const { colors } = shotAt(ply)
    const band = mix(colors.run, share, colors.submitted, 'srgb')
    expect(ringOf('submitted', shotAt(ply), 3)).toContain(`fill="${band}"`)
  })
})
