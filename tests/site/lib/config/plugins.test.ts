import tailwindcss    from '@tailwindcss/vite'
import { describe, expect, it } from 'vitest'

import { fallbackSheet, sitePlugins } from '../../../../docs/.vitepress/lib/config/plugins.ts'
import { IDENTITY }                   from '../../../../docs/.vitepress/lib/identity/tokens.ts'

it('serves the identity’s sheet ahead of every plugin Tailwind adds', () => {
  expect(sitePlugins().map(({ name }) => name))
    .toStrictEqual(['scotch-identity', ...tailwindcss().map(({ name }) => name)])
})

describe('fallbackSheet', () => {
  it('serves the fallback sheet through the identity plugin', async () => {
    const [identity] = sitePlugins()
    const load       = identity!.load as unknown as (id: string) => Promise<string>
    expect(await load('\0virtual:scotch-identity.css'))
      .toContain(await fallbackSheet(import.meta.url))
  })

  it('writes one fallback per face and style, sized over its Latin file', async () => {
    const written = await fallbackSheet(import.meta.url)
    const rules   = [...written.matchAll(/@font-face\s*\{([^}]*)\}/gu)]
      .map(([, block = '']) => block.replaceAll(/\s+/gu, ' ').trim())
    expect(rules).toMatchInlineSnapshot(`
      [
        "font-family: "Petrona Variable fallback"; src: local("Georgia"), local("Georgia Regular"), local("Georgia-Regular"); size-adjust: 97.3529%; ascent-override: 88.133%; descent-override: 27.7341%; line-gap-override: 0%; font-style: normal; font-weight: 100 900;",
        "font-family: "Petrona Variable fallback"; src: local("Georgia"), local("Georgia Regular"), local("Georgia-Regular"); size-adjust: 90.3991%; ascent-override: 94.9124%; descent-override: 29.8675%; line-gap-override: 0%; font-style: italic; font-weight: 100 900;",
        "font-family: "JetBrains Mono Variable fallback"; src: local("Menlo"), local("Menlo Regular"), local("Menlo-Regular"); size-adjust: 99.6594%; ascent-override: 102.3486%; descent-override: 30.1025%; line-gap-override: 0%; font-style: normal; font-weight: 100 800;",
        "font-family: "JetBrains Mono Variable fallback"; src: local("Menlo"), local("Menlo Regular"), local("Menlo-Regular"); size-adjust: 99.6594%; ascent-override: 102.3486%; descent-override: 30.1025%; line-gap-override: 0%; font-style: italic; font-weight: 100 800;",
        "font-family: "Hedvig Letters Serif Variable fallback"; src: local("Georgia"), local("Georgia Regular"), local("Georgia-Regular"); size-adjust: 103.6337%; ascent-override: 98.4235%; descent-override: 30.878%; line-gap-override: 0%; font-style: normal; font-weight: 400;",
      ]
    `)
  })

  it('writes no fallback for a face whose stack names no family the metrics cover', async () => {
    const [face] = Object.entries(IDENTITY.faces)
    const bare   = { ...IDENTITY, faces: { [face![0]]: { ...face![1], fallbacks: ['serif'] } } }
    expect(await fallbackSheet(import.meta.url, bare as typeof IDENTITY)).toBe('')
  })
})
