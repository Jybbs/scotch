import fs from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { HEIGHT, LAYOUT } from '../../../../docs/.vitepress/lib/readme/parts.ts'
import { SCHEMES } from '../../../../docs/.vitepress/lib/readme/preview.ts'
import { type Tier, TIERS, sessionOf } from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { readmeDir, writeReadme } from '../../../../docs/.vitepress/lib/readme/write.ts'
import { docsDir, repoRoot } from '../../../../docs/.vitepress/lib/site/paths.ts'
import { test } from '../../common/repo.ts'

describe('the README animations', () => {
  const hooks = fs.readFileSync(path.join(repoRoot(import.meta.url), 'hk.pkl'), 'utf8')
  const preview = Number(hooks.match(/^local previewMaxKB = (\d+)$/mu)?.[1])
  const standard = Number(hooks.match(/^local fileMaxKB = (\d+)$/mu)?.[1])
  const drawings = [
    { height: HEIGHT, maxKB: preview, name: 'preview', width: LAYOUT.width },
    ...(Object.keys(TIERS) as Tier[]).map((tier) => {
      const { height, width } = sessionOf(tier)
      return { height, maxKB: standard, name: `terminal-${tier}`, width }
    })
  ]

  it.each(drawings.flatMap(({ height, maxKB, name, width }) => SCHEMES.map((scheme) => ({ height, maxKB, name, scheme, width }))))(
    'covers the full README column at 2× in $name-$scheme within $maxKB KiB',
    ({ height, maxKB, name, scheme, width }) => {
      const bytes = fs.readFileSync(path.join(readmeDir(import.meta.url), `${name}-${scheme}.gif`))
      const drawnWidth = bytes.readUInt16LE(6)
      const drawnHeight = bytes.readUInt16LE(8)
      expect(drawnWidth).toBeGreaterThanOrEqual(2 * LAYOUT.width)
      expect(drawnHeight * width).toBe(drawnWidth * height)
      expect(bytes.length).toBeLessThanOrEqual(maxKB * 1024)
    }
  )
})

describe('writeReadme', () => {
  test('writes each card, the preview, and the terminal in each scheme under the assets', async ({ repo }) => {
    const docs = path.join(repo.root, 'docs')
    fs.mkdirSync(docs, { recursive: true })
    fs.symlinkSync(path.join(docsDir(import.meta.url), 'node_modules'), path.join(docs, 'node_modules'))
    const written = await writeReadme(
      repo.metaUrl,
      (_, scheme) => Promise.resolve(Buffer.from(`GIF ${scheme}`)),
      (_, scheme, tier) => Promise.resolve({ gif: Buffer.from(`GIF ${tier} ${scheme}`), still: Buffer.from('PNG') })
    )
    expect(written.toSorted()).toEqual(
      [
        'docs/assets/readme/guide-dark.svg',
        'docs/assets/readme/guide-light.svg',
        'docs/assets/readme/methods-dark.svg',
        'docs/assets/readme/methods-light.svg',
        'docs/assets/readme/preview-dark.gif',
        'docs/assets/readme/preview-light.gif',
        ...['dark', 'light'].flatMap((scheme) =>
          ['medium', 'narrow', 'wide'].flatMap((tier) =>
            [`gif`, `png`].map((kind) => `docs/assets/readme/terminal-${tier}-${scheme}.${kind}`)
          )
        ),
        'docs/assets/readme/viewer-dark.svg',
        'docs/assets/readme/viewer-light.svg'
      ].toSorted()
    )
    expect(fs.readFileSync(path.join(readmeDir(repo.metaUrl), 'preview-dark.gif'), 'utf8')).toBe('GIF dark')
  }, 30_000)
})
