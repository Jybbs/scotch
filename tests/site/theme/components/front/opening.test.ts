// @vitest-environment happy-dom
import { mount }                    from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'

import { contrast, mix } from '../../../../../docs/.vitepress/lib/identity/colors.ts'
import * as roles        from '../../../../../docs/.vitepress/lib/identity/roles.ts'
import { hexOf }         from '../../../../../docs/.vitepress/lib/identity/tokens.ts'
import { Opening }       from '../../../../../docs/.vitepress/theme/components/front/opening.ts'
import { SCREEN }        from '../../../../../docs/.vitepress/theme/components/front/terminal.ts'
import { test }          from '../../../common/clock.ts'
import { reduceMotion }  from '../../../common/motion.ts'
import { onScreen }      from '../../../common/unfold.ts'

vi.mock('@vueuse/core', async original => ({
  ...await original<typeof import('@vueuse/core')>(),
  useElementSize: (await import('../../../common/size.ts')).useElementSize
}))

describe('Opening', () => {
  test(
    'rests whole until it plays, then fills the rails as the report names the run and parting',
    async ({ clock }) => {
      const show  = onScreen()
      const drawn = mount(Opening)
      const stage = (): string | undefined => drawn.find('[data-stage]').attributes('data-stage')
      expect(drawn.find('[data-says]').text()).toMatch(/^A match is .+\.$/u)
      expect(stage()).toBe('whole')
      await show()
      expect(stage()).toBe('empty')
      expect(drawn.find("button[aria-label='Replay the session']").attributes('disabled')).toBeDefined()
      const stages: (string | undefined)[] = []
      const said: (string | undefined)[]   = []
      new MutationObserver(() => {
        stages.push(stage())
        said.push(drawn.findAll('pre > div:last-child [data-out]').at(-1)?.text().split(' ')[0])
      }).observe(drawn.find('[data-stage]').element, { attributeFilter: ['data-stage'] })
      await clock.runAllTimersAsync()
      expect(stages).toEqual(['run', 'whole'])
      expect(said).toEqual(['shares', 'parts'])
      await drawn.find("button[aria-label='Replay the session']").trigger('click')
      expect(stage()).toBe('empty')
    }
  )

  it('shows the whole session with no replay while the site’s drawings hold still', () => {
    reduceMotion()
    const drawn = mount(Opening)
    expect(drawn.find("button[aria-label='Replay the session']").exists()).toBe(false)
    const printed = drawn.find('pre > div:last-child').findAll('[data-out]').map(line => line.text())
    expect(printed.some(line => line.startsWith('shares'))).toBe(true)
    expect(printed.some(line => line.startsWith('parts 8'))).toBe(true)
    expect(printed.at(-1)).toMatch(/^ties /u)
  })
})

describe('Opening', () => {
  it('draws the labels, each game, and the board in the colors the CLI writes them in', () => {
    reduceMotion()
    const printed = mount(Opening).find('pre > div:last-child').findAll('[data-out]')
    const shares  = printed.find(line => line.text().startsWith('shares'))!.findAll('span')
    expect(shares[0]!.classes()).toEqual(expect.arrayContaining(['font-bold', 'text-series-4']))
    expect(shares.filter(span => span.text() === '0–42').map(span => span.classes()))
      .toEqual([['text-submitted'], ['text-stored']])
    expect(printed.find(line => line.text().startsWith('parts'))!.find("span[style*='background']").exists())
      .toBe(true)
  })

  it('draws each color of the report in the site’s token for its role, and sets a wrapped line in under its label', () => {
    reduceMotion()
    const printed = mount(Opening).find('pre > div:last-child').findAll('[data-out]')
    expect(printed.some(line => line.find('.text-stored').exists())).toBe(true)
    expect(printed.some(line => line.find('.text-submitted').exists())).toBe(true)
    expect(printed.find(line => line.text().startsWith('parts'))!.attributes('style'))
      .toContain('text-indent: -10ch')
  })

  it('dims a muted run at 4.5:1 or more on the front page’s screen in the light scheme', () => {
    reduceMotion()
    const dimmed = mount(Opening).find('pre > div:last-child').findAll('[data-out] span')
      .flatMap(span => span.classes()).find(name => name.startsWith('text-[color-mix('))!
    const share  = Number(/_(\d+)%/u.exec(dimmed)![1])
    const veil   = Number(/var\(--sc-dark\)_(\d+)%,transparent/u.exec(SCREEN.join(' '))![1])
    const screen = mix(hexOf('dark'), veil, roles.resolve(roles.ROLES.page.light), 'srgb')
    expect(contrast(mix(hexOf('ground'), share, hexOf('dark')), screen)).toBeGreaterThanOrEqual(4.5)
  })
})
