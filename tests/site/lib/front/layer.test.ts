import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, shallowRef } from 'vue'

import { LAYER_TUNING, MarkLayer, useMarkLayer } from '../../../../docs/.vitepress/lib/front/layer.ts'
import { type Cell, type Filled, type Mosaic, type Point, mosaicOf } from '../../../../docs/.vitepress/lib/front/mosaic.ts'
import { POUR_TUNING, Pour } from '../../../../docs/.vitepress/lib/front/pour.ts'
import { glyphsOf } from '../../../../docs/.vitepress/lib/front/sprites.ts'
import { ROLES, resolve } from '../../../../docs/.vitepress/lib/identity/roles.ts'
import { identitySheet } from '../../../../docs/.vitepress/lib/identity/sheet.ts'
import { rolesSheet } from '../../../../docs/.vitepress/lib/identity/roles.ts'
import { MOTION_KEY, type Motion, useMotion } from '../../../../docs/.vitepress/lib/motion/control.ts'
import { drawnPixels } from '../../common/pixels.ts'

/**
 * A canvas laid out on the page.
 */
interface Drawn {
  canvas: HTMLCanvasElement
}

const loop = { frame: undefined as ((step: { delta: number; timestamp: number }) => void) | undefined }
const raf = { pause: vi.fn<() => void>(), resume: vi.fn<() => void>() }

vi.mock('@vueuse/core', async (original) => ({
  ...(await original<typeof import('@vueuse/core')>()),
  useRafFn: (frame: typeof loop.frame) => {
    loop.frame = frame
    return raf
  }
}))

/**
 * Builds a canvas the given size, laid out in the page.
 */
function canvasOf(width: number, height: number): Drawn {
  const canvas = document.createElement('canvas')
  canvas.style.display = 'block'
  canvas.style.height = `${height}px`
  canvas.style.width = `${width}px`
  document.body.append(canvas)
  return { canvas }
}

/**
 * Reads the box that bounds every pixel a canvas holds, or none where it holds
 * nothing.
 */
function inked(canvas: HTMLCanvasElement): { bottom: number; left: number; right: number; top: number } | undefined {
  const { data, width } = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height)
  const box = { bottom: -1, left: Infinity, right: -1, top: Infinity }
  for (let at = 3; at < data.length; at += 4) {
    if (data[at] === 0) continue
    const [x, y] = [(at >> 2) % width, Math.floor((at >> 2) / width)]
    box.bottom = Math.max(box.bottom, y)
    box.left = Math.min(box.left, x)
    box.right = Math.max(box.right, x)
    box.top = Math.min(box.top, y)
  }
  return box.right < 0 ? undefined : box
}

/**
 * Reads where the middle of what a canvas holds stands.
 */
function middleOf(canvas: HTMLCanvasElement): [number, number] {
  const box = inked(canvas)!
  return [(box.left + box.right) / 2, (box.top + box.bottom) / 2]
}

/**
 * Mounts a layer inside a front page and returns its canvas and the page, once
 * the pieces' drawings decode.
 */
async function mounted(): Promise<Drawn & { home: HTMLElement }> {
  const home = document.createElement('div')
  const hero = document.createElement('div')
  home.className = 'VPHome'
  hero.className = 'VPHero'
  home.append(hero)
  document.body.append(home)
  const { canvas } = canvasOf(800, 600)
  vi.spyOn(home, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, -500, 800, 2600))
  vi.spyOn(hero, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, -500, 800, 1000))
  mount(
    defineComponent({
      setup: () => {
        const node = shallowRef<HTMLCanvasElement | null>(canvas)
        useMarkLayer(node)
        return () => h('i')
      }
    }),
    { attachTo: home }
  )
  home.append(canvas)
  await vi.waitFor(() => {
    expect(raf.resume).toHaveBeenCalled()
  })
  return { canvas, home }
}

/**
 * Mounts a component calling `useMotion` and returns what the call returned.
 */
async function switched(): Promise<Motion> {
  let read: Motion | undefined
  mount(
    defineComponent({
      setup: () => {
        read = useMotion()
        return () => null
      }
    })
  )
  await flushPromises()
  return read!
}

beforeEach(() => {
  raf.pause.mockClear()
  raf.resume.mockClear()
  sessionStorage.clear()
})

/**
 * Parses a hex color (`#rrggbb`) into its three byte channels.
 */
function rgbOf(hex: string): [number, number, number] {
  const value = Number.parseInt(hex.slice(1), 16)
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255]
}

/**
 * Computes the sRGB byte channels of `ink` drawn at `strength` alpha over
 * `page`, matching canvas 2D alpha compositing.
 */
function blended(page: string, ink: string, strength: number): [number, number, number] {
  const bg = rgbOf(page)
  const fg = rgbOf(ink)
  return [0, 1, 2].map((channel) => Math.round(bg[channel]! * (1 - strength) + fg[channel]! * strength)) as [number, number, number]
}

/**
 * Samples inside the rounded square, skipping the corners and points whose
 * neighbors straddle the outline, where antialiasing blends the colors.
 */
function sampleIn(cell: Cell, size: number, inside: Filled, filled: boolean): Point {
  const offsets = [-3, -2, 0, 2, 3]
  const near = [-1, 0, 1]
  for (const row of offsets) {
    for (const column of offsets) {
      if (Math.abs(row) === 3 && Math.abs(column) === 3) continue
      const x = cell.x + (column * size) / 8
      const y = cell.y + (row * size) / 8
      if (near.every((dx) => near.every((dy) => inside(x + dx, y + dy) === filled))) return [x, y]
    }
  }
  throw new Error(`No ${filled ? 'ink' : 'clear'} sample in cell at ${cell.left}, ${cell.top}`)
}

/**
 * Locates ink in every cell and clear space inside each cut square using
 * the mark's original curves, independently of the rendered pixels.
 */
function markSamples(mosaic: Mosaic, context: CanvasRenderingContext2D) {
  context.resetTransform()
  const outline = new Path2D(mosaic.path)
  const inside = (x: number, y: number) => context.isPointInPath(outline, x, y)
  const ink = mosaic.cells.map((cell) => ({
    point: cell.cut ? sampleIn(cell, mosaic.size, inside, true) : ([cell.x, cell.y] as const),
    tone: cell.tone
  }))
  const clear = mosaic.cells.filter((cell) => cell.cut).map((cell) => sampleIn(cell, mosaic.size, inside, false))
  return { clear, ink }
}

/**
 * Reads pixels at mark coordinates in the centered, fully poured layer.
 */
function pixelsOf(canvas: HTMLCanvasElement, box: Mosaic['box']) {
  const { width, height } = canvas
  const scale = LAYER_TUNING.fill * Math.min(height / box.height, width / box.width)
  const left = (width - box.width * scale) / 2
  const top = (height - box.height * scale) / 2
  const context = canvas.getContext('2d')!
  return (mx: number, my: number) => {
    const x = Math.floor(left + (mx - box.x) * scale)
    const y = Math.floor(top + (my - box.y) * scale)
    return context.getImageData(x, y, 1, 1).data
  }
}

/**
 * Installs the identity and role custom properties with `light-dark()` scheme
 * switching on `:root`, returning a cleanup handle.
 */
function installTheme(): HTMLStyleElement {
  const style = document.createElement('style')
  style.textContent = `:root { color-scheme: light; } :root.dark { color-scheme: dark; }\n${identitySheet()}${rolesSheet()}`
  document.head.append(style)
  return style
}

afterEach(() => {
  document.body.replaceChildren()
  document.documentElement.classList.remove('dark')
})

let glyphs: Awaited<ReturnType<typeof glyphsOf>>

beforeAll(async () => {
  glyphs = await glyphsOf()
})

describe('MarkLayer', () => {
  const mosaic = mosaicOf()

  it('draws no piece until one pours in', () => {
    const { canvas } = canvasOf(800, 600)
    const context = canvas.getContext('2d')!
    const layer = new MarkLayer(canvas, glyphs, mosaic)
    layer.paint(false, 2)
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.setTransform(1, 0, 0, 1, canvas.width / 2, 0)
    layer.paint(false, 2)
    expect([canvas.width, canvas.height, drawnPixels(canvas)]).toEqual([1600, 1200, 0])
  })

  it('draws every poured piece at its cell once the pour completes', () => {
    const { canvas } = canvasOf(800, 600)
    const layer = new MarkLayer(canvas, glyphs, mosaic)
    layer.pour.advance(0, false, 0, 1)
    layer.paint(true, 1)
    const { box } = mosaic
    const scale = LAYER_TUNING.fill * Math.min(600 / box.height, 800 / box.width)
    const alphas = mosaic.cells.map((cell) => {
      const [px, py] = cell.parts[0]!.at
      return canvas
        .getContext('2d')!
        .getImageData(
          Math.round((800 - box.width * scale) / 2 + (cell.left - box.x + px) * scale),
          Math.round((600 - box.height * scale) / 2 + (cell.top - box.y + py) * scale),
          1,
          1
        ).data[3]
    })
    expect(alphas.every((alpha) => alpha! > 0)).toBe(true)
  })
})

describe('MarkLayer inks', () => {
  const mosaic = mosaicOf()

  it.each([
    ['light', false],
    ['dark', true]
  ] as const)(
    'lands every cell in the exact resolved %s-scheme mark ink for its subpath and keeps the diagonal split clear',
    (scheme, dark) => {
      const style = installTheme()
      try {
        document.documentElement.classList.toggle('dark', dark)
        const { canvas } = canvasOf(800, 600)
        const strength = LAYER_TUNING.inks[scheme].strength
        const layer = new MarkLayer(canvas, glyphs, mosaic, {
          ...LAYER_TUNING,
          inks: {
            dark: { glyph: 0, strength: LAYER_TUNING.inks.dark.strength },
            light: { glyph: 0, strength: LAYER_TUNING.inks.light.strength }
          }
        })
        layer.pour.advance(0, false, 0, 1)
        layer.paint(dark, 4)

        const expected = {
          accent: blended(resolve(ROLES.page[scheme]), resolve(ROLES.mark_accent[scheme]), strength),
          run: blended(resolve(ROLES.page[scheme]), resolve(ROLES.run[scheme]), strength)
        }
        const { clear, ink } = markSamples(mosaic, canvas.getContext('2d')!)
        const pixelAt = pixelsOf(canvas, mosaic.box)

        for (const { point, tone } of ink) {
          const [r, g, b, a] = pixelAt(...point)
          const want = expected[tone]
          expect(a).toBe(255)
          expect(Math.abs(r! - want[0])).toBeLessThanOrEqual(2)
          expect(Math.abs(g! - want[1])).toBeLessThanOrEqual(2)
          expect(Math.abs(b! - want[2])).toBeLessThanOrEqual(2)
        }
        expect(clear.length).toBeGreaterThan(0)
        expect(clear.map((point) => pixelAt(...point)[3])).toAllEqual(0)
        expect(pixelAt(322.5, -384.5)[3]).toBe(0)
      } finally {
        style.remove()
      }
    }
  )
})

describe('MarkLayer on resize', () => {
  const mosaic = mosaicOf()
  it('draws its sprites again only once the size, the ratio, or the scheme changes', () => {
    const { canvas } = canvasOf(800, 600)
    const layer = new MarkLayer(canvas, glyphs, mosaic)
    const made = vi.spyOn(document, 'createElement')
    const counts = [] as number[]
    for (const [dark, ratio] of [
      [false, 1],
      [false, 1],
      [true, 1],
      [true, 2]
    ] as const) {
      layer.paint(dark, ratio)
      counts.push(made.mock.calls.filter(([name]) => name === 'canvas').length)
    }
    expect(counts).toEqual([1, 1, 2, 3].map((builds) => builds * mosaic.cells.length))
  })

  it('draws nothing into a canvas with no size', () => {
    const { canvas } = canvasOf(0, 0)
    new MarkLayer(canvas, glyphs, mosaic as Mosaic).paint(false, 1)
    expect([canvas.width, drawnPixels(canvas)]).toEqual([300, 0])
  })
})

describe('MarkLayer on a pour', () => {
  const lone = { ...mosaicOf(), cells: [mosaicOf().cells[0]!] }

  it('draws a piece still on its course away from its cell along the angle it pours in on', () => {
    const at = (moving: boolean, elapsed: number): { away: number; x: number; y: number } => {
      const { canvas } = canvasOf(800, 600)
      const layer = new MarkLayer(canvas, glyphs, lone)
      layer.pour.advance(0, moving, 0, 1)
      layer.pour.advance(elapsed, moving, 10_000, 1)
      layer.paint(false, 1)
      const [x, y] = middleOf(canvas)
      return { away: layer.pour.placed(0, Math.hypot(800, 600))!.away, x, y }
    }
    const settled = at(false, 0)
    const pouring = at(true, POUR_TUNING.pour / 2)
    expect(pouring.away).toBeGreaterThan(0)
    expect(pouring.x - settled.x).toBeCloseTo(Math.cos(lone.cells[0]!.angle) * pouring.away, -0.5)
    expect(pouring.y - settled.y).toBeCloseTo(Math.sin(lone.cells[0]!.angle) * pouring.away, -0.5)
  })
})

describe('useMarkLayer', () => {
  it('starts its frames once the pieces decode', async () => {
    await mounted()
    expect(raf.resume).toHaveBeenCalled()
  })

  it("fades the hero's board as the page scrolls past it", async () => {
    const { home } = await mounted()
    loop.frame!({ delta: 16, timestamp: 16 })
    const fade = 1 - 500 / (1000 * LAYER_TUNING.fade)
    expect(Number(home.style.getPropertyValue('--sc-front-fade'))).toBeCloseTo(fade)
  })

  it('draws every piece in its cell at once and stops its frames while the drawings hold still', async () => {
    sessionStorage.setItem(MOTION_KEY, 'paused')
    const { canvas } = await mounted()
    loop.frame!({ delta: 16, timestamp: 16 })
    expect(drawnPixels(canvas)).toBeGreaterThan(0)
    expect(raf.pause).toHaveBeenCalled()
  })
})

describe('useMarkLayer on the page', () => {
  it('pours the pieces in by how far the scroll stands down the page', async () => {
    const advance = vi.spyOn(Pour.prototype, 'advance')
    await mounted()
    loop.frame!({ delta: 16, timestamp: 16 })
    expect(advance.mock.calls[0]![3]).toBeCloseTo(500 / 2000 / LAYER_TUNING.filled)
  })

  it('pours every piece in on a page no taller than the layer', async () => {
    const advance = vi.spyOn(Pour.prototype, 'advance')
    const { home } = await mounted()
    vi.spyOn(home, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 800, 600))
    loop.frame!({ delta: 16, timestamp: 16 })
    expect(advance.mock.calls[0]![3]).toBe(1)
  })

  it('stops its frames and draws nothing once the layer leaves the front page', async () => {
    const { canvas } = await mounted()
    canvas.remove()
    loop.frame!({ delta: 16, timestamp: 16 })
    expect(raf.pause).toHaveBeenCalled()
    expect(drawnPixels(canvas)).toBe(0)
  })

  it('draws the mark and fades nothing on a page with no hero', async () => {
    sessionStorage.setItem(MOTION_KEY, 'paused')
    const { canvas, home } = await mounted()
    home.querySelector('.VPHero')!.remove()
    home.style.removeProperty('--sc-front-fade')
    loop.frame!({ delta: 16, timestamp: 16 })
    expect(home.style.getPropertyValue('--sc-front-fade')).toBe('')
    expect(drawnPixels(canvas)).toBeGreaterThan(0)
  })
})

describe('useMarkLayer on a change', () => {
  it('runs a frame once the page scrolls', async () => {
    await mounted()
    raf.resume.mockClear()
    window.dispatchEvent(new Event('scroll'))
    expect(raf.resume).toHaveBeenCalled()
  })

  it('runs a frame once the motion switch is pressed', async () => {
    await mounted()
    const motion = await switched()
    raf.resume.mockClear()
    motion.toggle()
    await flushPromises()
    expect(raf.resume).toHaveBeenCalled()
  })

  it('keeps its frames running while a piece is still on its course', async () => {
    await mounted()
    loop.frame!({ delta: 16, timestamp: 16 })
    expect(raf.pause).not.toHaveBeenCalled()
  })
})
