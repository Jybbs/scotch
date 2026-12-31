import fs from 'node:fs'
import path from 'node:path'

import { describe, expect, it, vi } from 'vitest'

import { encodeTerminal } from '../../../../docs/.vitepress/lib/readme/record.ts'
import { sessionOf, stepsOf, takesOf } from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import * as typeset from '../../../../docs/.vitepress/lib/readme/typeset.ts'
import { readmeDir } from '../../../../docs/.vitepress/lib/readme/write.ts'
import { decoded } from '../../common/gif.ts'

/**
 * Adds up how long a run of frames shows in milliseconds.
 */
const total = (delays: number[]): number => delays.reduce((sum, delay) => sum + delay, 0)

describe('encodeTerminal', () => {
  it('draws the finished run once for the still and both ends of the loop, a settled frame lengthening the one before', async () => {
    const draw = vi.spyOn(typeset, 'drawMoment')
    const { gif, still } = await encodeTerminal(import.meta.url, 'dark', 'narrow')
    const { delays, frames } = decoded(gif)
    const takes = takesOf(stepsOf(sessionOf('narrow')))
    expect(total(delays)).toBe(total(takes.map(({ delay }) => delay)))
    expect(Math.min(...delays)).toBe(20)
    expect(frames.slice(1).findIndex((frame, at) => Buffer.from(frame).equals(frames[at]!))).toBe(-1)
    expect(draw).toHaveBeenCalledTimes(takes.length - 1)
    expect(Buffer.from(frames[0]!).equals(frames.at(-1)!)).toBe(true)
    const file = path.join(readmeDir(import.meta.url), 'terminal-narrow-dark')
    expect(gif.equals(fs.readFileSync(`${file}.gif`))).toBe(true)
    expect(still.equals(fs.readFileSync(`${file}.png`))).toBe(true)
  }, 60_000)
})
