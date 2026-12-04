// @vitest-environment happy-dom
import { mount }                from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import * as palette from '../../../../../docs/.vitepress/lib/reference/palette.ts'
import { sheet }    from '../../../../../docs/.vitepress/theme/components/reference/sheet.ts'

describe('sheet', () => {
  it.each(palette.SCHEMES)("draws each glyph's pawn from the set in its role's %s color with no outline", scheme => {
    const drawn = mount({ render: () => sheet(scheme) })
    for (const role of ['glyph_light', 'glyph_dark'] as const) {
      const pawn = drawn.find(`[data-role="${role}"] use`)
      expect(pawn.attributes('href')).toBe('#piece-wp')
      expect(pawn.attributes('style')).toBe(`--rf:${palette.colorOf(role, scheme)};--rs:none`)
    }
  })
})
