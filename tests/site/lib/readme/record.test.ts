import fs from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { HEIGHT, LAYOUT } from '../../../../docs/.vitepress/lib/readme/parts.ts'
import { SCHEMES } from '../../../../docs/.vitepress/lib/readme/preview.ts'
import { encodeTerminal } from '../../../../docs/.vitepress/lib/readme/record.ts'
import { type Tier, TIERS, sessionOf, stepsOf } from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { readmeDir } from '../../../../docs/.vitepress/lib/readme/write.ts'
import { decoded } from '../../common/gif.ts'

describe('the README animations', () => {
  const drawings = [
    { height: HEIGHT, name: 'preview', width: LAYOUT.width },
    ...(Object.keys(TIERS) as Tier[]).map((tier) => {
      const { height, width } = sessionOf(tier)
      return { height, name: `terminal-${tier}`, width }
    })
  ]

  it.each(drawings.flatMap(({ height, name, width }) => SCHEMES.map((scheme) => ({ height, name, scheme, width }))))(
    'covers the full README column at 2× in $name-$scheme within 3 MB',
    ({ height, name, scheme, width }) => {
      const bytes = fs.readFileSync(path.join(readmeDir(import.meta.url), `${name}-${scheme}.gif`))
      const drawnWidth = bytes.readUInt16LE(6)
      const drawnHeight = bytes.readUInt16LE(8)
      expect(drawnWidth).toBeGreaterThanOrEqual(2 * LAYOUT.width)
      expect(drawnHeight * width).toBe(drawnWidth * height)
      expect(bytes.length).toBeLessThanOrEqual(3_000_000)
    }
  )
})

describe('encodeTerminal', () => {
  it('holds each beat for its own delay and matches the narrow dark GIF the README shows', async () => {
    const { gif } = await encodeTerminal(import.meta.url, 'dark', 'narrow')
    const { delays, frames } = decoded(gif)
    expect(delays).toEqual(stepsOf(sessionOf('narrow')).map(({ hold }) => hold))
    expect(Buffer.from(frames[0]!).equals(frames.at(-1)!)).toBe(true)
    expect(gif.equals(fs.readFileSync(path.join(readmeDir(import.meta.url), 'terminal-narrow-dark.gif')))).toBe(true)
  }, 60_000)
})
