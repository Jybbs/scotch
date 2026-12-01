import { renderAsync } from '@resvg/resvg-js'

import { facesOf }   from '../cards/faces.ts'
import * as gif      from './gif.ts'
import { Outliner }  from './outline.ts'
import type * as preview from './preview.ts'
import * as terminal from './terminal.ts'
import * as typeset  from './typeset.ts'

/**
 * Converts an RGBA image to the RGB bytes the encoder takes.
 */
function opaque(rgba: Uint8Array): Uint8Array {
  const out = new Uint8Array((rgba.length / 4) * 3)
  for (let at = 0; at < rgba.length / 4; at++) out.set(rgba.subarray(4 * at, 4 * at + 3), 3 * at)
  return out
}

/**
 * Encodes the README's terminal in one scheme and tier as a GIF at twice its
 * size, opening on the finished run, beside a PNG of the finished run at the
 * same size, which the README shows where the reader asks for less motion.
 * Each beat is drawn once and held for its own delay, every beat's colors
 * counted into one palette that keeps the scheme's own colors exact.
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
  metaUrl : string,
  scheme  : preview.Scheme,
  tier    : terminal.Tier
): Promise<{ gif: Buffer, still: Buffer }> {
  const outliner = new Outliner(facesOf(metaUrl))
  const session  = terminal.sessionOf(tier)
  const steps    = terminal.stepsOf(session)
  const images   = await Promise.all(steps.map(async ({ beat }) =>
    renderAsync(await typeset.drawBeat(session, beat, scheme, outliner), { fitTo: { mode: 'width', value: 2 * session.width } })))
  const pixels   = images.map(image => opaque(image.pixels))
  const counts   = new Map<number, number>()
  for (const frame of pixels) {
    for (let at = 0; at < frame.length; at += 3) {
      const color = gif.packed(frame, at)
      counts.set(color, (counts.get(color) ?? 0) + 1)
    }
  }
  const { ground, rule, text } = terminal.GROUNDS[scheme]
  const fixed   = [ground, rule, text, ...terminal.colorsOf()].map(hex => Number.parseInt(hex.slice(1), 16))
  const encoder = new gif.Encoder(10, images[0]!.height, gif.paletteOf(counts, fixed), images[0]!.width)
  for (const [at, frame] of pixels.entries()) encoder.add(frame, steps[at]!.hold)
  return { gif: encoder.bytes(), still: images.at(-1)!.asPng() }
}
