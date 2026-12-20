import { describe, expect, it } from 'vitest'

import { PAGE, TERMS, addressOf, termOf } from '../../../../docs/.vitepress/lib/reference/terms.ts'
import { builtPages, pageText } from '../../common/pages.ts'

describe('TERMS', () => {
  it('declares the terms the pages define, the terms page among the built pages', () => {
    const names = TERMS.map((term) => term.name)
    expect(names).toEqual(names.toSorted((a, b) => a.localeCompare(b, 'en')))
    expect(new Set(names).size).toBe(names.length)
    expect(TERMS.map((term) => term.anchor)).toEqual(names.map((name) => name.toLowerCase().replaceAll(' ', '-')))
    expect(builtPages()).toContain(PAGE)
  })

  it.each(TERMS.filter((term) => term.address.startsWith('.')).map((term) => [term.name, term.address] as const))(
    'links %s to a page the site builds',
    (_, address) => {
      expect(builtPages()).toContain(address.replace('../', '').split('#')[0])
    }
  )

  it('compiles each pattern in the dialect the renderer reads', () => {
    expect(() => TERMS.map((term) => new RegExp(term.pattern, 'iu'))).not.toThrow()
  })
})

describe('addressOf', () => {
  it("writes the address of a term's heading", () => {
    expect(addressOf(TERMS[0]!)).toBe(`/reference/terms#${TERMS[0]!.anchor}`)
  })
})

describe('termOf', () => {
  it('finds a term by the fragment its heading takes', () => {
    expect(termOf('ply')?.name).toBe('Ply')
    expect(termOf('absent')).toBeUndefined()
    expect(termOf()).toBeUndefined()
  })
})

describe('the terms page', () => {
  it('holds the sentence of each term', () => {
    const page = pageText('reference/terms.md')
    expect(TERMS.every((term) => page.includes(term.sentence))).toBe(true)
  })
})
