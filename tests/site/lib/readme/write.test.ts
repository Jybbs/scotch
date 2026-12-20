import fs from 'node:fs'
import path from 'node:path'

import { describe, expect } from 'vitest'

import { readmeDir, writeReadme } from '../../../../docs/.vitepress/lib/readme/write.ts'
import { docsDir } from '../../../../docs/.vitepress/lib/site/paths.ts'
import { test } from '../../common/repo.ts'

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
