// @vitest-environment happy-dom
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, onTestFinished, vi } from 'vitest'

import { ORDER, START }   from '../../../../../docs/.vitepress/lib/reference/roles.ts'
import * as palette       from '../../../../../docs/.vitepress/lib/reference/palette.ts'
import { Roles }          from '../../../../../docs/.vitepress/theme/components/reference/roles.ts'
import { test as base }   from '../../../common/clock.ts'
import { prevented }      from '../../../common/keys.ts'
import { reduceMotion }   from '../../../common/motion.ts'
import { observeResizes } from '../../../common/observer.ts'
import { resized }        from '../../../common/size.ts'
import { onScreen }       from '../../../common/unfold.ts'

vi.mock('@vueuse/core', async original => ({
  ...await original<typeof import('@vueuse/core')>(),
  useElementSize: (await import('../../../common/size.ts')).useElementSize
}))

/**
 * Extends the clock's `test` with a `still` fixture, the drawing mounted for a
 * reader who prefers reduced motion, every timer it starts run.
 */
const test = base.extend('still', ({ clock }) => {
  onScreen()
  reduceMotion()
  const drawn = mount(Roles)
  clock.runAllTimers()
  return drawn
})

describe('Roles', () => {
  test('sets the sample page in both schemes, the dark one over the light', ({ clock }) => {
    onScreen()
    const drawn = mount(Roles)
    clock.runAllTimers()
    expect(drawn.findAll("[data-role='page']").length).toBe(2)
    expect(drawn.find("[data-role='page']").attributes('style')).toContain(palette.colorOf('page', 'light'))
    expect(drawn.findAll("[data-role='page']")[1]!.attributes('style'))
      .toContain(palette.colorOf('page', 'dark'))
  })

  test('names the run color first, with its hex, paint, and ratio in each scheme', ({ clock }) => {
    onScreen()
    const drawn = mount(Roles)
    clock.runAllTimers()
    const card = drawn.findAll('[data-at]').at(-1)!
    expect(card.find('b').text()).toBe('run')
    expect(card.text()).toContain(palette.colorOf('run', 'light'))
    expect(card.text()).toContain(palette.colorOf('run', 'dark'))
    expect(card.text()).toContain(':1 on the page')
    expect(drawn.find('output [data-at]').text()).toBe(`${START + 1} of ${ORDER.length} · run`)
  })

  test('writes the page as itself rather than against itself', async ({ still }) => {
    await still.findAll('button[aria-label]')[0]!.trigger('click')
    await flushPromises()
    expect(still.findAll('[data-at]').at(-1)!.text()).toContain('The page itself')
  })
})

describe('Roles, the seam', () => {
  test('moves the seam by the keyboard, held inside the drawing, leaving other keys', async ({ still }) => {
    const hold = still.element.firstElementChild as HTMLElement
    vi.spyOn(hold, 'offsetWidth', 'get').mockReturnValue(600)
    const seam = still.find("[role='slider']")
    const key  = async (name: string): Promise<boolean> => {
      const answered = prevented(seam.element, name)
      await flushPromises()
      return answered
    }
    expect(await key('ArrowRight')).toBe(true)
    expect(seam.attributes('style')).toContain('translateX(16px)')
    expect(await key('ArrowLeft')).toBe(true)
    expect(await key('ArrowLeft')).toBe(true)
    expect(seam.attributes('style')).toContain('translateX(0px)')
    expect(await key('a')).toBe(false)
  })

  test('drags the seam with a pointer it captures', async ({ still }) => {
    const hold = still.element.firstElementChild as HTMLElement
    vi.spyOn(hold, 'getBoundingClientRect').mockReturnValue({ left: 0, width: 600 } as DOMRect)
    vi.spyOn(hold, 'offsetWidth', 'get').mockReturnValue(600)
    const seam = still.find("[role='slider']")
    Object.assign(seam.element, {
      hasPointerCapture : vi.fn<() => boolean>(() => false),
      setPointerCapture : vi.fn<() => void>()
    })
    await seam.trigger('pointerdown', { clientX: 300, pointerId: 1 })
    expect(seam.element.setPointerCapture).toHaveBeenCalledWith(1)
    expect(seam.attributes('style')).toContain('translateX(300px)')
    await seam.trigger('pointermove', { clientX: 150 })
    expect(seam.attributes('style')).toContain('translateX(300px)')
    Object.assign(seam.element, { hasPointerCapture: vi.fn<() => boolean>(() => true) })
    await seam.trigger('pointermove', { clientX: 150 })
    expect(seam.attributes('style')).toContain('translateX(150px)')
  })
})

describe('Roles, as the column or the unfold changes it', () => {
  test('places the ring through a transform, so its glide moves nothing in the layout', ({ still }) => {
    const style = still.find('i[aria-hidden]').attributes('style')
    expect(style).toMatch(/transform: translate\(-?[\d.]+px, -?[\d.]+px\)/u)
    expect(style).not.toMatch(/(^|;\s*)(left|top):/u)
  })

  test('remeasures once the column narrows', async ({ clock, still }) => {
    resized(342)
    await flushPromises()
    expect(still.attributes('data-narrow')).toBeUndefined()
    clock.advanceTimersToNextFrame()
    await flushPromises()
    expect(still.attributes('data-narrow')).toBe('')
  })

  test('opens the seam from the far edge and rings each role it unfolds through', async ({ clock }) => {
    const show  = onScreen()
    const drawn = mount(Roles)
    await show()
    await flushPromises()
    expect(drawn.find('i[aria-hidden]').attributes('data-off')).toBe('')
    clock.advanceTimersByTime(1600)
    await flushPromises()
    expect(drawn.find('i[aria-hidden]').attributes('data-off')).toBeUndefined()
    expect(drawn.find('output [data-at]').text()).toContain('ink')
    clock.advanceTimersByTime(1500)
    await flushPromises()
    expect(drawn.find('output [data-at]').text()).toContain('submitted')
    clock.advanceTimersByTime(1500)
    await flushPromises()
    expect(drawn.find('output [data-at]').text()).toContain('glyph_light')
    clock.advanceTimersByTime(3000)
    await flushPromises()
    expect(drawn.find('output [data-at]').text()).toContain('run')
  })
})

/**
 * Stands in for the box a browser measures a part at, 10 pixels tall and 20 down.
 */
const rect = (left: number, width: number): DOMRect => ({ height: 10, left, top: 20, width }) as DOMRect

/**
 * Gives `document` a `fonts` set that fires only what a case dispatches, until
 * the case ends.
 */
function fontsStandIn(): EventTarget {
  const fonts = new EventTarget()
  Object.defineProperty(document, 'fonts', { configurable: true, value: fonts })
  onTestFinished(() => {
    Reflect.deleteProperty(document, 'fonts')
  })
  return fonts
}

describe('Roles, the ring', () => {
  test.for(ORDER)('gives %s one part of the sample page and rings it without error', async (role, { still }) => {
    const light = still.findAll("[data-role='page']")[0]!.element
    const parts = role === 'page' ? [light] : light.querySelectorAll(`[data-role="${role}"]`)
    expect(parts).toHaveLength(1)
    vi.spyOn((role === 'page' ? light.parentElement : parts[0])!, 'getBoundingClientRect').mockReturnValue(rect(30, 40))
    await still.findAll('button[aria-label]')[ORDER.indexOf(role)]!.trigger('click')
    await flushPromises()
    expect(still.find('i[aria-hidden]').attributes('style')).toContain(`width: ${role === 'page' ? 32 : 44}px`)
  })

  test('measures the ring again when the light page resizes or the fonts load', async ({ clock }) => {
    const { resize } = observeResizes()
    const fonts      = fontsStandIn()
    onScreen()
    reduceMotion()
    const drawn = mount(Roles)
    clock.runAllTimers()
    await flushPromises()
    const part = drawn.find("[data-role='run']").element
    vi.spyOn(part, 'getBoundingClientRect').mockReturnValue(rect(30, 40))
    resize()
    await flushPromises()
    expect(drawn.find('i[aria-hidden]').attributes('style')).toContain('width: 44px')
    vi.spyOn(part, 'getBoundingClientRect').mockReturnValue(rect(30, 60))
    fonts.dispatchEvent(new Event('loadingdone'))
    await flushPromises()
    expect(drawn.find('i[aria-hidden]').attributes('style')).toContain('width: 64px')
  })

  test('leaves the seam where the unfold holds it until the ring shows', async ({ clock }) => {
    const { resize } = observeResizes()
    const show       = onScreen()
    const drawn      = mount(Roles)
    await show()
    await flushPromises()
    for (const role of ['ink', 'run']) {
      vi.spyOn(drawn.find(`[data-role='${role}']`).element, 'getBoundingClientRect').mockReturnValue(rect(30, 40))
    }
    resize()
    await flushPromises()
    expect(drawn.find("[role='slider']").attributes('style')).toContain('translateX(0px)')
    clock.advanceTimersByTime(2000)
    await flushPromises()
    resize()
    await flushPromises()
    expect(drawn.find("[role='slider']").attributes('style')).toContain('translateX(50px)')
  })
})

describe('Roles, the colored parts', () => {
  test.for(['quiet', 'run', 'lit_number', 'start_submitted', 'start_stored'] as const)('draws the %s part in the color the page sets for it', (role, { still }) => {
    const light    = still.find("[data-role='page']")
    const property = /var\((--sc-ref-[\w-]+)\)/u.exec(light.find(`[data-role="${role}"]`).attributes('style') ?? '')?.[1]
    expect(light.attributes('style')).toContain(`${property}: ${palette.colorOf(role, 'light')}`)
  })
})
