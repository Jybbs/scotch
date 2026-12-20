// @vitest-environment happy-dom
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, vi } from 'vitest'
import { defineComponent, h, ref } from 'vue'

import { useBeats, useUnfold } from '../../../../docs/.vitepress/lib/reference/timeline.ts'
import type { Beats, Story } from '../../../../docs/.vitepress/lib/reference/timeline.ts'
import { test } from '../../common/clock.ts'
import { pauseMotion, reduceMotion } from '../../common/motion.ts'
import { onScreen } from '../../common/unfold.ts'

function story(play: Story['play'] = vi.fn<Story['play']>()): Story {
  return { length: 1000, play, prime: vi.fn<() => void>(), settle: vi.fn<() => void>() }
}

function drawn(told: Story): ReturnType<typeof mount> {
  return mount(
    defineComponent({
      setup() {
        const node = ref<HTMLElement>()
        useUnfold(node, useBeats(), told)
        return () => h('div', { ref: node, tabindex: 0 })
      }
    })
  )
}

function held(run: (beats: Beats) => void): ReturnType<typeof mount> {
  return mount(
    defineComponent({
      setup() {
        run(useBeats())
        return () => h('div')
      }
    })
  )
}

describe('useBeats', () => {
  test('runs a timer once its time passes and drops one stopped first', ({ clock }) => {
    const run = vi.fn<() => void>()
    held((beats) => {
      beats.at(100, run)
      clock.advanceTimersByTime(100)
      expect(run).toHaveBeenCalledTimes(1)
      beats.at(100, run)
      beats.stop()
    })
    clock.advanceTimersByTime(200)
    expect(run).toHaveBeenCalledTimes(1)
  })

  test('tweens from nothing to the end and reports its end', ({ clock }) => {
    const paint = vi.fn<(eased: number, share: number) => void>()
    const done = vi.fn<() => void>()
    held((beats) => beats.tween(100, paint, { done, ease: (share) => share }))
    clock.advanceTimersByTime(200)
    expect(paint.mock.lastCall).toEqual([1, 1])
    expect(done).toHaveBeenCalledTimes(1)
  })

  test('waits out a delay before the first paint', ({ clock }) => {
    const paint = vi.fn<(eased: number, share: number) => void>()
    held((beats) => beats.tween(100, paint, { delay: 500 }))
    clock.advanceTimersByTime(200)
    expect(paint).not.toHaveBeenCalled()
    clock.advanceTimersByTime(800)
    expect(paint).toHaveBeenCalled()
  })
})

describe('useBeats, canceling', () => {
  test('replaces a glide with the next and cancels one it halts', ({ clock }) => {
    const first = vi.fn<(eased: number) => void>()
    const second = vi.fn<(eased: number) => void>()
    held((beats) => {
      beats.halt()
      beats.glide(100, first)
      beats.glide(100, second)
      beats.halt()
    })
    clock.advanceTimersByTime(200)
    expect(first).not.toHaveBeenCalled()
    expect(second).not.toHaveBeenCalled()
  })

  test('cancels what is still moving and forgets a move once it finishes', () => {
    onScreen()
    const cancel = vi.fn<() => void>()
    const moves = [] as Animation[]
    vi.mocked(Element.prototype.animate).mockImplementation(() => {
      const move = { cancel } as unknown as Animation
      moves.push(move)
      return move
    })
    const node = document.createElement('div')
    held((beats) => {
      beats.move(node, [], {})
      beats.move(node, [], {})
      moves[0]!.onfinish?.({} as AnimationPlaybackEvent)
      beats.stop()
    })
    expect(cancel).toHaveBeenCalledTimes(1)
  })

  test('paints a tween at its end at once and starts no move under reduced motion', () => {
    reduceMotion()
    onScreen()
    const paint = vi.fn<(eased: number, share: number) => void>()
    const done = vi.fn<() => void>()
    held((beats) => {
      beats.tween(100, paint, { done })
      beats.tween(100, paint)
      beats.move(document.createElement('div'), [], {})
    })
    expect(paint.mock.calls).toEqual([
      [1, 1],
      [1, 1]
    ])
    expect(done).toHaveBeenCalledTimes(1)
    expect(Element.prototype.animate).not.toHaveBeenCalled()
  })
})

describe('useUnfold', () => {
  test('stands whole from the first paint until a scroll brings the drawing on screen', () => {
    onScreen()
    const told = story()
    drawn(told)
    expect(told.settle).toHaveBeenCalledTimes(1)
    expect(told.prime).not.toHaveBeenCalled()
    expect(told.play).not.toHaveBeenCalled()
  })

  test('plays once, however often the drawing comes on screen', async () => {
    const show = onScreen()
    const told = story()
    drawn(told)
    await show()
    await show()
    expect(told.play).toHaveBeenCalledTimes(1)
  })

  test('settles at its length or as it reports its end', async ({ clock }) => {
    const show = onScreen()
    const early = story((_, done) => {
      done()
    })
    drawn(early)
    await show()
    expect(early.settle).toHaveBeenCalledTimes(2)
    const told = story()
    drawn(told)
    await show()
    clock.advanceTimersByTime(1000)
    expect(told.settle).toHaveBeenCalledTimes(2)
  })
})

/**
 * Mounts a drawing under a stand-in observer, returning the call that reports
 * it on or off screen beside the story it tells.
 */
async function observed(): Promise<{ report: (seen: boolean) => void; told: Story }> {
  const reports = new Set<IntersectionObserverCallback>()
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      public disconnect = vi.fn<() => void>()
      public observe = vi.fn<() => void>()

      public constructor(callback: IntersectionObserverCallback) {
        reports.add(callback)
      }
    }
  )
  const told = story()
  drawn(told)
  await flushPromises()
  return {
    report: (seen) => {
      reports.forEach((report) => {
        report([{ isIntersecting: seen, time: 0 } as IntersectionObserverEntry], {} as IntersectionObserver)
      })
    },
    told
  }
}

describe('useUnfold with no scroll', () => {
  test('stays whole where the drawing comes on screen with no scroll, as a capture does', async () => {
    const { report, told } = await observed()
    report(true)
    expect(told.prime).not.toHaveBeenCalled()
    expect(told.play).not.toHaveBeenCalled()
  })
})

describe('useUnfold, around the first scroll', () => {
  test('primes a drawing off screen on the first scroll, before it comes on screen', async () => {
    const { report, told } = await observed()
    report(false)
    window.dispatchEvent(new Event('scroll'))
    expect(told.prime).toHaveBeenCalledTimes(1)
    expect(told.play).not.toHaveBeenCalled()
    report(true)
    expect(told.play).toHaveBeenCalledTimes(1)
  })

  test('leaves a drawing on screen before the first scroll whole', async () => {
    const { report, told } = await observed()
    report(true)
    window.dispatchEvent(new Event('scroll'))
    report(true)
    expect(told.prime).not.toHaveBeenCalled()
    expect(told.play).not.toHaveBeenCalled()
  })

  test('settles a primed drawing for a print and plays it no more', async () => {
    const { report, told } = await observed()
    window.dispatchEvent(new Event('scroll'))
    window.dispatchEvent(new Event('beforeprint'))
    expect(told.settle).toHaveBeenCalledTimes(2)
    report(true)
    expect(told.play).not.toHaveBeenCalled()
  })
})

describe('useUnfold, as a reader touches it', () => {
  test('settles as a reader touches it, and leaves Tab and Shift to the page', async () => {
    const show = onScreen()
    const told = story()
    const drawing = drawn(told)
    await drawing.trigger('pointerdown')
    expect(told.settle).toHaveBeenCalledTimes(1)
    await show()
    await drawing.trigger('keydown', { key: 'Tab' })
    await drawing.trigger('keydown', { key: 'Shift' })
    expect(told.settle).toHaveBeenCalledTimes(1)
    await drawing.trigger('keydown', { key: 'a' })
    expect(told.settle).toHaveBeenCalledTimes(2)
    await drawing.trigger('pointerdown')
    expect(told.settle).toHaveBeenCalledTimes(2)
  })

  test('goes straight to the end under reduced motion and plays nothing', async () => {
    reduceMotion()
    const show = onScreen()
    const told = story()
    drawn(told)
    await flushPromises()
    await show()
    expect(told.settle).toHaveBeenCalled()
    expect(told.play).not.toHaveBeenCalled()
  })

  test('settles mid-unfold once the drawings come to hold still', async () => {
    const show = onScreen()
    const told = story()
    drawn(told)
    await show()
    expect(told.play).toHaveBeenCalledTimes(1)
    await pauseMotion()
    expect(told.settle).toHaveBeenCalledTimes(2)
  })
})
