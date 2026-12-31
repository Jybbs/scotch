import { type RenderedImage, renderAsync } from '@resvg/resvg-js'
import { Readable } from 'node:stream'

import { facesOf } from '../cards/faces.ts'
import * as gif from './gif.ts'
import { Outliner } from './outline.ts'
import type * as preview from './preview.ts'
import { SHOOTING, type Shooting } from './reel.ts'
import * as terminal from './terminal.ts'
import * as typeset from './typeset.ts'

/**
 * Renders the terminal at its tier's scale, a frame for each take of the
 * session at its delay. One
 * rendering of the finished run supplies the palette, both ends of the loop,
 * and the reduced-motion PNG.
 *
 * Args:
 *   metaUrl  : The `import.meta.url` of the module calling, which the faces
 *     are found from.
 *   scheme   : The color scheme the terminal is drawn in.
 *   tier     : The width tier, which names the run the CLI printed at its
 *     columns.
 *   shooting : How many frames are drawn at once.
 *
 * Returns:
 *   The GIF's bytes and the PNG's.
 */
export async function encodeTerminal(
  metaUrl: string,
  scheme: preview.Scheme,
  tier: terminal.Tier,
  shooting: Readonly<Shooting> = SHOOTING
): Promise<{ gif: Buffer; still: Buffer }> {
  const outliner = new Outliner(facesOf(metaUrl))
  const session = terminal.sessionOf(tier)
  const takes = terminal.takesOf(terminal.stepsOf(session))
  const { scale } = terminal.TIERS[tier]
  const { ground, rule, text } = terminal.GROUNDS[scheme]
  const draw = async (moment: terminal.Moment): Promise<RenderedImage> => {
    const svg = await typeset.drawMoment(session, moment, scheme, outliner, scale)
    return renderAsync(svg, { background: ground, fitTo: { mode: 'zoom', value: scale }, font: { loadSystemFonts: false } })
  }
  const [first, last] = [takes[0]!, takes.at(-1)!]
  const still = await draw(first.moment)
  const finished = still.pixels
  const counts = new Map<number, number>()
  gif.countColors(counts, finished)
  const fixed = [ground, rule, text, ...terminal.colorsOf()].map((hex) => Number.parseInt(hex.slice(1), 16))
  const encoder = new gif.Encoder(first.delay, session.height * scale, gif.paletteOf(counts, fixed), session.width * scale)
  encoder.add(finished)
  const frames: AsyncIterable<{ delay: number; pixels: Uint8Array }> = Readable.from(takes.slice(1, -1)).map(
    async ({ delay, moment }: terminal.Take) => ({ delay, pixels: (await draw(moment)).pixels }),
    { concurrency: shooting.concurrency }
  )
  for await (const { delay, pixels } of frames) encoder.add(pixels, delay)
  encoder.add(finished, last.delay)
  return { gif: encoder.bytes(), still: still.asPng() }
}
