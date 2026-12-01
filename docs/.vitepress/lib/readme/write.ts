import fs   from 'node:fs'
import path from 'node:path'

import { facesOf }          from '../cards/faces.ts'
import { repoRoot }         from '../site/paths.ts'
import { STARTS, drawCard } from './cards.ts'
import { SCHEMES }          from './preview.ts'
import { encodeTerminal }  from './record.ts'
import { encodePreview }   from './reel.ts'
import { sceneOf }          from './scene.ts'
import { TIERS }            from './terminal.ts'

/**
 * Names the folder under `docs/assets/` the README's images are written to.
 */
export function readmeDir(metaUrl: string): string {
  return path.join(repoRoot(metaUrl), 'docs', 'assets', 'readme')
}

/**
 * Writes the README's images under `docs/assets/readme/`: each card of Where
 * to Start in each scheme, the preview in each scheme, and the terminal in
 * each scheme and width tier, as a GIF and as a PNG of its finished run.
 *
 * Args:
 *   metaUrl : The `import.meta.url` of the module calling, which the repository
 *     root is found from.
 *   encode  : Encodes the preview in one scheme, `encodePreview` by default.
 *   record  : Encodes the terminal in one scheme and tier, `encodeTerminal` by
 *     default.
 *
 * Returns:
 *   The path of each file written, relative to the repository's root.
 */
export async function writeReadme(
  metaUrl : string,
  encode  : typeof encodePreview  = encodePreview,
  record  : typeof encodeTerminal = encodeTerminal
): Promise<string[]> {
  const folder = readmeDir(metaUrl)
  const fonts  = facesOf(metaUrl)
  const scene  = sceneOf()
  const cards  = SCHEMES.flatMap(scheme => STARTS.map(async start =>
    [`${start.section.slug}-${scheme}.svg`, await drawCard(fonts, scheme, start)] as const))
  const films  = SCHEMES.map(async scheme =>
    [`preview-${scheme}.gif`, await encode(metaUrl, scheme, scene)] as const)
  const tiers  = SCHEMES.flatMap(scheme => (Object.keys(TIERS) as (keyof typeof TIERS)[]).map(async tier => {
    const { gif, still } = await record(metaUrl, scheme, tier)
    return [[`terminal-${tier}-${scheme}.gif`, gif], [`terminal-${tier}-${scheme}.png`, still]] as const
  }))
  const files  = [...await Promise.all([...cards, ...films]), ...(await Promise.all(tiers)).flat()]
  fs.mkdirSync(folder, { recursive: true })
  for (const [name, data] of files) fs.writeFileSync(path.join(folder, name), data)
  return files.map(([name]) => path.relative(repoRoot(metaUrl), path.join(folder, name)))
}
