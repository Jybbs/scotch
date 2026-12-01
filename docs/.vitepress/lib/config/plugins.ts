import tailwindcss                                            from '@tailwindcss/vite'
import { generateFontFace, getMetricsForFamily, readMetrics } from 'fontaine'
import { readFileSync }                                       from 'node:fs'
import { createRequire }                                      from 'node:module'
import { pathToFileURL }                                      from 'node:url'
import type { Plugin }                                        from 'vite'

import { fallbackName, identityPlugin } from '../identity/sheet.ts'
import { IDENTITY }                     from '../identity/tokens.ts'

type Metrics = Parameters<typeof generateFontFace>[0]

/**
 * Lists the Vite plugins the site builds through, the one serving the
 * identity's sheet ahead of Tailwind's.
 */
export function sitePlugins(): Plugin[] {
  return [identityPlugin(() => fallbackSheet(import.meta.url)), ...tailwindcss()]
}

/**
 * Names the stylesheets of each face's Fontsource package the theme imports,
 * one per style the site sets.
 */
const SHEETS: Record<keyof typeof IDENTITY.faces, string[]> = {
  body    : ['wght.css', 'wght-italic.css'],
  code    : ['wght.css', 'wght-italic.css'],
  display : ['opsz.css']
}

/**
 * Holds the metrics of a system family the metrics collection lacks, read from
 * the font the system ships, keyed by the family a stack names.
 */
const SYSTEM_METRICS: Record<string, Metrics> = {
  Menlo: {
    ascent     : 1901,
    descent    : -483,
    lineGap    : 0,
    unitsPerEm : 2048,
    xWidthAvg  : 1233
  }
}

/**
 * Writes one `@font-face` per face and style that sizes the first fallback of
 * the face's stack with metrics, over the face's Latin file, so the text a
 * reader sees before the face loads takes the lines and the height it takes
 * after.
 *
 * Params:
 *   identity : The identity whose faces are matched.
 *   metaUrl  : The `import.meta.url` of the module calling, which the faces'
 *              packages are resolved from.
 */
export async function fallbackSheet(metaUrl: string, identity = IDENTITY): Promise<string> {
  const require = createRequire(metaUrl)
  const rules   = await Promise.all(Object.entries(identity.faces).map(async ([face, entry]) => {
    const { family, fallbacks, package: name } = entry
    const font = await firstMetrics(fallbacks)
    if (!font) return []
    return Promise.all(SHEETS[face as keyof typeof SHEETS].map(async sheet => {
      const css     = readFileSync(require.resolve(`${name}/${sheet}`), 'utf8')
      const latin   = [...css.matchAll(/@font-face\s*\{([^}]*)\}/gu)]
        .map(([, block = '']) => block)
        .find(block => /-latin-(?!ext-)/u.test(block))
      const file    = latin?.match(/url\(\.\/(files\/[^)]*\.woff2)\)/u)?.[1]
      const metrics = file && await readMetrics(pathToFileURL(require.resolve(`${name}/${file}`)))
      if (!latin || !metrics) return ''
      return generateFontFace(metrics, {
        'font-style'  : latin.match(/font-style:\s*([^;]+);/u)?.[1],
        'font-weight' : latin.match(/font-weight:\s*([^;]+);/u)?.[1],
        font          : font.family,
        metrics       : font.metrics,
        name          : fallbackName(family)
      })
    }))
  }))
  return rules.flat().join('')
}

/**
 * Reads the metrics of the first family in a stack the metrics collection
 * carries or the system's own table holds.
 */
async function firstMetrics(families: string[]) {
  const found = await Promise.all(families.map(async family =>
    ({ family, metrics: SYSTEM_METRICS[family] ?? await getMetricsForFamily(family) })))
  return found.find(({ metrics }) => metrics) as { family: string, metrics: Metrics } | undefined
}
