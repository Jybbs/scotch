import { type RenderedImage, renderAsync } from '@resvg/resvg-js'
import { Readable } from 'node:stream'

import { facesOf } from '../cards/faces.ts'
import * as gif from './gif.ts'
import { Outliner } from './outline.ts'
import { LAYOUT, SCALE, snap } from './parts.ts'
import type * as preview from './preview.ts'
import * as terminal from './terminal.ts'
import * as typeset from './typeset.ts'

/**
 * Renders the terminal at the smallest integer scale covering twice the full
 * README column. One rendering of the finished run supplies the palette,
 * both ends of the loop, and the reduced-motion PNG.
 *
 * Args:
 *   metaUrl : The `import.meta.url` of the module calling, which the faces are
 *     found from.
 *   scheme  : The color scheme the terminal is drawn in.
 *   tier    : The width tier, which names the run the CLI printed at its
 *     columns.
 *
 * Returns:
 *   The GIF's bytes and the PNG's.
 */
export async function encodeTerminal(
  metaUrl: string,
  scheme: preview.Scheme,
  tier: terminal.Tier
): Promise<{ gif: Buffer; still: Buffer }> {
  const outliner = new Outliner(facesOf(metaUrl))
  const session = terminal.sessionOf(tier)
  const steps = terminal.stepsOf(session)
  const scale = Math.ceil((SCALE * LAYOUT.width) / session.width)
  const { ground, rule, text } = terminal.GROUNDS[scheme]
  const draw = async (beat: terminal.Beat): Promise<RenderedImage> => {
    const svg = await typeset.drawBeat(session, beat, scheme, outliner, (value) => snap(value, scale))
    return renderAsync(svg, { background: ground, fitTo: { mode: 'zoom', value: scale }, font: { loadSystemFonts: false } })
  }
  const first = steps[0]!
  const still = await draw(first.beat)
  const finished = still.pixels
  const counts = new Map<number, number>()
  gif.countColors(counts, finished)
  const fixed = [ground, rule, text, ...terminal.colorsOf()].map((hex) => Number.parseInt(hex.slice(1), 16))
  const encoder = new gif.Encoder(first.hold, session.height * scale, gif.paletteOf(counts, fixed), session.width * scale)
  encoder.add(finished)
  const frames: AsyncIterable<{ hold: number; pixels: Uint8Array }> = Readable.from(steps.slice(1, -1)).map(
    async ({ beat, hold }: terminal.Step) => ({ hold, pixels: (await draw(beat)).pixels })
  )
  for await (const { hold, pixels } of frames) encoder.add(pixels, hold)
  encoder.add(finished, steps.at(-1)!.hold)
  return { gif: encoder.bytes(), still: still.asPng() }
}
