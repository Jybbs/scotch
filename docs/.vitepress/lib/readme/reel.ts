import { renderAsync } from '@resvg/resvg-js'
import { Readable } from 'node:stream'

import { facesOf } from '../cards/faces.ts'
import { hexOf } from '../identity/tokens.ts'
import * as gif from './gif.ts'
import { Outliner } from './outline.ts'
import * as parts from './parts.ts'
import * as preview from './preview.ts'
import { type Frame, PACE, type Scene } from './scene.ts'

/**
 * How the preview is shot: how many frames are drawn at once, and every how
 * many frames one is counted toward the palette.
 */
export interface Shooting {
  concurrency: number
  sample: number
}

/**
 * The shooting the preview and the terminal are encoded with. The concurrency
 * of 8 is untuned, and eight renders at twice the preview's width hold about
 * 53 MiB of RGBA.
 */
export const SHOOTING: Readonly<Shooting> = { concurrency: 8, sample: 5 }

/**
 * Draws the frames at the GIF's resolution, at most `concurrency` at once,
 * and passes each frame's RGBA bytes to `take` in order through
 * `Readable.map`, https://nodejs.org/api/stream.html#readablemapfn-options.
 */
async function shoot(
  draw: (frame: Frame) => Promise<string>,
  frames: readonly Frame[],
  shooting: Readonly<Shooting>,
  take: (pixels: Uint8Array) => void
): Promise<void> {
  const { concurrency } = shooting
  const fit = { mode: 'zoom', value: parts.SCALE } as const
  const shots: AsyncIterable<Uint8Array> = Readable.from(frames).map(
    async (frame: Frame) => {
      const image = await renderAsync(await draw(frame), { fitTo: fit, font: { loadSystemFonts: false } })
      return image.pixels
    },
    { concurrency }
  )
  for await (const pixels of shots) take(pixels)
}

/**
 * Encodes the preview of the Viewer playing the front page's example in one
 * scheme as a GIF, counting the colors of every `sample`-th frame into one
 * palette that keeps the scheme's own colors exact, then encoding every frame
 * against it at the frame's delay.
 *
 * Args:
 *   metaUrl  : The `import.meta.url` of the module calling, which the faces are
 *     found from.
 *   scheme   : The color scheme the frames are drawn in.
 *   scene    : The scene whose frames are drawn and encoded.
 *   shooting : How the frames are drawn and sampled.
 *
 * Returns:
 *   The GIF's bytes.
 */
export async function encodePreview(
  metaUrl: string,
  scheme: preview.Scheme,
  scene: Scene,
  shooting: Readonly<Shooting> = SHOOTING
): Promise<Buffer> {
  const colors = preview.colorsOf(scheme)
  const outliner = new Outliner(facesOf(metaUrl))
  const draw = (frame: Frame): Promise<string> => preview.drawFrame(colors, frame, outliner, scene)
  const counts = new Map<number, number>()
  await shoot(
    draw,
    scene.frames.filter((_, at) => at % shooting.sample === 0),
    shooting,
    (pixels) => gif.countColors(counts, pixels)
  )
  const fixed = [...Object.values(colors), hexOf('light'), hexOf('primary')].map((hex) => Number.parseInt(hex.slice(1), 16))
  const encoder = new gif.Encoder(PACE.frame, parts.HEIGHT * parts.SCALE, gif.paletteOf(counts, fixed), parts.LAYOUT.width * parts.SCALE)
  await shoot(draw, scene.frames, shooting, (pixels) => encoder.add(pixels))
  return encoder.bytes()
}
