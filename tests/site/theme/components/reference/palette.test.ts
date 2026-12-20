// @vitest-environment happy-dom
import { DOMWrapper, flushPromises, mount } from '@vue/test-utils'
import { describe, expect, vi } from 'vitest'

import { hexOf } from '../../../../../docs/.vitepress/lib/identity/tokens.ts'
import * as lib from '../../../../../docs/.vitepress/lib/reference/palette.ts'
import { Palette } from '../../../../../docs/.vitepress/theme/components/reference/palette.ts'
import { test as base } from '../../../common/clock.ts'
import { reduceMotion } from '../../../common/motion.ts'
import { resized } from '../../../common/size.ts'
import { onScreen } from '../../../common/unfold.ts'

vi.mock('@vueuse/core', async (original) => ({
  ...(await original<typeof import('@vueuse/core')>()),
  useElementSize: (await import('../../../common/size.ts')).useElementSize
}))

const held = (at: number): number => lib.heldOf(lib.TOKENS[at]!, 'page', 'light')

/**
 * Extends the clock's `test` with a `still` fixture, the drawing mounted for a
 * reader who prefers reduced motion, every timer it starts run.
 */
const test = base.extend('still', ({ clock }) => {
  onScreen()
  reduceMotion()
  const drawn = mount(Palette)
  clock.runAllTimers()
  return drawn
})

describe('Palette', () => {
  test('sets a square per color, the first picked, its hex written on it', ({ clock }) => {
    onScreen()
    const drawn = mount(Palette)
    clock.runAllTimers()
    const squares = drawn.findAll('button')
    expect(squares.length).toBe(lib.TOKENS.length)
    expect(squares[0]!.text()).toBe(hexOf(lib.TOKENS[0]!))
    expect(squares[0]!.attributes('aria-pressed')).toBe('true')
  })

  test("shows a picked color's card and each of its ratios on the grounds", async ({ still }) => {
    await still.findAll('button')[4]!.trigger('click')
    await flushPromises()
    expect(still.find('[data-at] small').text()).toContain(hexOf(lib.TOKENS[4]!))
    expect(still.findAll('b')[0]!.text()).toBe(held(4).toFixed(2))
  })

  test('reserves the widest ratio beside each level, so a count moves nothing', ({ clock }) => {
    onScreen()
    const drawn = mount(Palette)
    clock.runAllTimers()
    const widest = Math.max(
      ...lib.TOKENS.flatMap((token) =>
        lib.SCHEMES.flatMap((scheme) => lib.GROUNDS.map((ground) => lib.heldOf(token, ground, scheme).toFixed(2).length))
      )
    )
    const styles = drawn.findAll('b').map((figure) => figure.attributes('style'))
    expect(new Set(styles)).toEqual(new Set([`min-width: ${widest}ch;`]))
  })

  test('glides one ring to the picked square, at six columns once the column is narrow', async ({ clock }) => {
    onScreen()
    reduceMotion()
    resized(342)
    const drawn = mount(Palette)
    clock.runAllTimers()
    await drawn.findAll('button')[7]!.trigger('click')
    expect(drawn.attributes('data-narrow')).toBe('')
    expect(drawn.find('i[aria-hidden]').attributes('style')).toContain('translate(100%, 100%)')
  })
})

describe('Palette, as it unfolds', () => {
  test('shows the rank and the card whole until a scroll brings the drawing on screen', async () => {
    onScreen()
    const drawn = mount(Palette)
    await flushPromises()
    expect([...drawn.element.children].slice(0, 2).map((part) => new DOMWrapper(part).attributes('data-off'))).toEqual([
      undefined,
      undefined
    ])
  })

  test('unfolds through its colors and settles on the first', async ({ clock }) => {
    const show = onScreen()
    const drawn = mount(Palette)
    await show()
    await flushPromises()
    expect(Element.prototype.animate).toHaveBeenCalledTimes(lib.TOKENS.length)
    clock.advanceTimersByTime(2800)
    await flushPromises()
    expect(drawn.findAll('button')[4]!.attributes('aria-pressed')).toBe('true')
    clock.advanceTimersByTime(1700)
    await flushPromises()
    expect(drawn.findAll('button')[11]!.attributes('aria-pressed')).toBe('true')
    clock.advanceTimersByTime(4000)
    await flushPromises()
    expect(drawn.findAll('button')[0]!.attributes('aria-pressed')).toBe('true')
    expect(new DOMWrapper(drawn.element.children[1]!).attributes('data-off')).toBeUndefined()
  })

  test('states every value at once for a reader who prefers reduced motion', async ({ still }) => {
    await flushPromises()
    expect(new DOMWrapper(still.element.children[1]!).attributes('data-off')).toBeUndefined()
    expect(still.findAll('b')[0]!.text()).toBe(held(0).toFixed(2))
  })

  test('names a chart series only where a color no role takes is one', async ({ still }) => {
    expect(still.text()).toContain('No role, a chart series')
    await still.findAll('button')[lib.TOKENS.indexOf('warning')]!.trigger('click')
    await flushPromises()
    expect(still.find('[data-at] code').text()).toBe('No role')
  })

  test("draws each ground's pawn from the set in the picked color with no outline", ({ still }) => {
    const pawns = still.findAll('use')
    expect(pawns).toHaveLength(lib.SCHEMES.length * lib.GROUNDS.length)
    for (const pawn of pawns) {
      expect(pawn.attributes('href')).toBe('#piece-wp')
      expect(pawn.attributes('style')).toBe(`--rf:${hexOf(lib.TOKENS[0]!)};--rs:none`)
      expect(pawn.element.parentElement!.getAttribute('viewBox')).toBe('9 8 27 33')
    }
  })
})
