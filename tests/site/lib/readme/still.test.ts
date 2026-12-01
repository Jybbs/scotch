import { renderAsync } from '@resvg/resvg-js'
import fs              from 'node:fs'
import path            from 'node:path'

import { describe, expect, it } from 'vitest'

import { facesOf }                                           from '../../../../docs/.vitepress/lib/cards/faces.ts'
import { Outliner }                                          from '../../../../docs/.vitepress/lib/readme/outline.ts'
import { SCHEMES }                                           from '../../../../docs/.vitepress/lib/readme/preview.ts'
import { type Tier, TIERS, sessionOf, stepsOf }              from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { drawBeat }                                          from '../../../../docs/.vitepress/lib/readme/typeset.ts'
import { readmeDir }                                         from '../../../../docs/.vitepress/lib/readme/write.ts'

describe('the README terminal', () => {
  it.each(SCHEMES.flatMap(scheme => (Object.keys(TIERS) as Tier[]).map(tier => [tier, scheme] as const)))(
    'holds the %s %s still a fresh draw of the printed run writes',
    async (tier, scheme) => {
      const session = sessionOf(tier)
      const outline = new Outliner(facesOf(import.meta.url))
      const svg     = await drawBeat(session, stepsOf(session).at(-1)!.beat, scheme, outline)
      const still   = (await renderAsync(svg, { fitTo: { mode: 'width', value: 2 * session.width } })).asPng()
      const written = fs.readFileSync(path.join(readmeDir(import.meta.url), `terminal-${tier}-${scheme}.png`))
      expect(still.equals(written)).toBe(true)
    },
    30_000
  )
})
