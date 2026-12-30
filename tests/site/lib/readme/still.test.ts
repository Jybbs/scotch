import { renderAsync } from '@resvg/resvg-js'
import fs from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { facesOf } from '../../../../docs/.vitepress/lib/cards/faces.ts'
import { Outliner } from '../../../../docs/.vitepress/lib/readme/outline.ts'
import { snap } from '../../../../docs/.vitepress/lib/readme/parts.ts'
import { SCHEMES } from '../../../../docs/.vitepress/lib/readme/preview.ts'
import { GROUNDS, type Tier, TIERS, sessionOf, stepsOf } from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { drawBeat } from '../../../../docs/.vitepress/lib/readme/typeset.ts'
import { readmeDir } from '../../../../docs/.vitepress/lib/readme/write.ts'

describe('the README terminal', () => {
  it.each(SCHEMES.flatMap((scheme) => (Object.keys(TIERS) as Tier[]).map((tier) => [tier, scheme] as const)))(
    'shows the finished %s %s run at the GIF’s size and pixel positions',
    async (tier, scheme) => {
      const file = path.join(readmeDir(import.meta.url), `terminal-${tier}-${scheme}`)
      const gif = fs.readFileSync(`${file}.gif`)
      const written = fs.readFileSync(`${file}.png`)
      expect(written.readUInt32BE(16)).toBe(gif.readUInt16LE(6))
      expect(written.readUInt32BE(20)).toBe(gif.readUInt16LE(8))
      const session = sessionOf(tier)
      const scale = gif.readUInt16LE(6) / session.width
      const outline = new Outliner(facesOf(import.meta.url))
      const svg = await drawBeat(session, stepsOf(session).at(-1)!.beat, scheme, outline, (value) => snap(value, scale))
      const still = await renderAsync(svg, {
        background: GROUNDS[scheme].ground,
        fitTo: { mode: 'zoom', value: scale },
        font: { loadSystemFonts: false }
      })
      expect(still.asPng().equals(written)).toBe(true)
    },
    30_000
  )
})
