import { describe, expect, it } from 'vitest'

import { DURATIONS } from '../../../../docs/.vitepress/lib/motion/timing.ts'
import * as parts from '../../../../docs/.vitepress/lib/readme/parts.ts'

/**
 * A frame holding on ply 3, and one halfway through the slide from ply 3 to 4.
 */
const HOLD = { from: 3, span: 100, t: 20, to: 3 }
const HALFWAY = { from: 3, span: 100, t: 50, to: 4 }

describe('at', () => {
  it.each([
    { expected: '<g transform="translate(1 2)">b</g>', name: 'opaque', opacity: 1 },
    { expected: '<g transform="translate(1 2)" opacity="0.500">b</g>', name: 'faded', opacity: 0.5 },
    { expected: '', name: 'faded out', opacity: 0.001 }
  ])('places a drawing $name', ({ expected, opacity }) => {
    expect(parts.at(1, 2, 'b', opacity)).toBe(expected)
  })
})

describe('crossfade', () => {
  it('draws the ply alone while the frame holds', async () => {
    expect(await parts.crossfade(HOLD, (ply) => `p${ply}`)).toBe('p3')
  })

  it("fades the ply it leaves into the ply it reaches over the site's fade", async () => {
    const share = HALFWAY.t / DURATIONS.fade
    expect(await parts.crossfade(HALFWAY, (ply) => Promise.resolve(`p${ply}`))).toBe(
      `<g transform="translate(0 0)" opacity="${(1 - share).toFixed(3)}">p3</g>` +
        `<g transform="translate(0 0)" opacity="${share.toFixed(3)}">p4</g>`
    )
  })
})

describe('progress', () => {
  it.each([
    { expected: 1, frame: HOLD, name: 'a hold' },
    { expected: 0, frame: { ...HALFWAY, t: 0 }, name: 'the start of a slide' },
    { expected: 1, frame: { ...HALFWAY, t: 200 }, name: 'a frame past its span' }
  ])('reads $expected at $name', ({ expected, frame }) => {
    expect(parts.progress(frame)).toBeCloseTo(expected)
  })

  it('reads a slide past halfway at its middle, as the glide eases out', () => {
    expect(parts.progress(HALFWAY)).toBeGreaterThan(0.5)
  })
})

/**
 * Reads a mark's share of its way at each frame of a 600-millisecond slide, the
 * frame at its start first.
 */
function slide(pixels: number): number[] {
  return Array.from({ length: 31 }, (_, step) => parts.stride({ from: 0, span: 600, t: 20 * step, to: 1 }, pixels))
}

describe('stride', () => {
  it.each([1, 7, 72, 216, 4200])('moves a mark of %i pixels one whole pixel or more each frame until it arrives', (pixels) => {
    const shares = slide(pixels)
    expect(shares.map((share) => Math.round(share * pixels))).toMoveUntilSettled()
    expect(shares.map((share) => share * pixels - Math.round(share * pixels))).toAllEqual(expect.closeTo(0, 9))
    expect(shares.at(-1)).toBe(1)
  })

  it('eases out along the glide, moving fastest in its first third and most of the way by half its time', () => {
    const shares = slide(4200)
    const steps = shares.slice(1).map((share, at) => share - shares[at]!)
    expect(steps.indexOf(Math.max(...steps))).toBeLessThan(steps.length / 3)
    expect(shares[15]).toBeGreaterThan(0.9)
  })

  it.each([
    { expected: 1, frame: HOLD, name: 'a hold', pixels: 72 },
    { expected: parts.progress(HALFWAY), frame: HALFWAY, name: 'a mark that travels nowhere', pixels: 0 }
  ])('reads the glide at $name', ({ expected, frame, pixels }) => {
    expect(parts.stride(frame, pixels)).toBe(expected)
  })
})

describe('rect and swatch', () => {
  it('write a rectangle carrying each attribute in the order given', () => {
    expect(parts.rect({ fill: '#000', 'stroke-width': 2 })).toBe('<rect fill="#000" stroke-width="2"/>')
    expect(parts.swatch('#111', 4, 5)).toBe('<rect fill="#111" height="9" rx="2" width="9" x="4" y="5"/>')
  })
})

describe('HEIGHT', () => {
  it('reaches from the top of the rings to the foot of the status line', () => {
    expect(parts.HEIGHT).toBe(parts.TOPS.status + parts.LAYOUT.line)
  })
})
