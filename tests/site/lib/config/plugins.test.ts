import tailwindcss    from '@tailwindcss/vite'
import { describe, expect, it } from 'vitest'

import { fallbackSheet, sitePlugins } from '../../../../docs/.vitepress/lib/config/plugins.ts'
import { IDENTITY }                   from '../../../../docs/.vitepress/lib/identity/tokens.ts'

it('serves the identity’s sheet ahead of every plugin Tailwind adds', () => {
  expect(sitePlugins().map(({ name }) => name))
    .toStrictEqual(['scotch-identity', ...tailwindcss().map(({ name }) => name)])
})

describe('fallbackSheet', () => {
  const faces = Object.values(IDENTITY.faces)

  it.each([
    ['Petrona', 2],
    ['Hedvig Letters Serif', 1],
    ['JetBrains Mono', 2]
  ])('writes %s one fallback per style, sized over a family its stack names', async (family, count) => {
    const written = await fallbackSheet(import.meta.url)
    const rules   = written.split('@font-face').filter(rule => rule.includes(`"${family} Variable fallback"`))
    expect(rules).toHaveLength(count)
    const { fallbacks } = faces.find(face => face.family === family)!
    for (const rule of rules) {
      expect(fallbacks.some(name => rule.includes(`local("${name}")`))).toBe(true)
      expect(rule).toMatch(/size-adjust: \d/u)
    }
  })

  it('writes no fallback for a face whose stack names no family the metrics cover', async () => {
    const [face] = Object.entries(IDENTITY.faces)
    const bare   = { ...IDENTITY, faces: { [face![0]]: { ...face![1], fallbacks: ['serif'] } } }
    expect(await fallbackSheet(import.meta.url, bare as typeof IDENTITY)).toBe('')
  })
})

