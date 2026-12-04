import { describe, expect, it } from 'vitest'

import * as pieces from '../../../../docs/.vitepress/lib/site/pieces.ts'

describe('svgOf', () => {
  it.each(Object.keys(pieces.DRAWINGS) as pieces.Piece[])('wraps the %s on its 45-unit square', piece => {
    expect(pieces.svgOf(pieces.DRAWINGS[piece])).toBe(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 45 45" aria-hidden="true">'
      + `${pieces.DRAWINGS[piece]}</svg>`
    )
  })

  it('declares its size and shows the part of its square a caller names', () => {
    expect(pieces.svgOf(pieces.DRAWINGS.q, 48, '3.5 2 38 38.5')).toBe(
        '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="3.5 2 38 38.5" '
      + `aria-hidden="true">${pieces.DRAWINGS.q}</svg>`
    )
  })
})

const paths = (drawing: string): string[] => [...drawing.matchAll(/ d="([^"]+)"/gu)].map(([, d]) => d!)

const unpainted = (drawing: string): string[] =>
  [...drawing.matchAll(/\s([\w-]+="[^"]*")/gu)].map(([, attribute]) => attribute!)
    .filter(attribute => !/^(?:id|style|fill|stroke|stroke-width)=/u.test(attribute))

describe('symbolSet', () => {
  const NOTICE = 'https://scotch.fyi/identity/faces#the-pieces-license'
  const set    = pieces.symbolSet(NOTICE)
  const keys   = Object.keys(pieces.DRAWINGS) as pieces.Piece[]

  it('opens on the copyright line and a link to the notice', () => {
    expect(set.startsWith('<!-- ')).toBe(true)
    expect(set.indexOf('Copyright (c)')).toBeLessThan(set.indexOf('<symbol'))
    expect(set).toContain('Copyright (c) Colin M.L. Burnett')
    expect(set).toContain(NOTICE)
  })

  it('holds one symbol of each of the twelve drawings on its 45-unit square, under a unique id', () => {
    const ids = [...set.matchAll(/<symbol id="([^"]+)" viewBox="0 0 45 45">/gu)].map(([, id]) => id)
    expect(ids).toEqual(keys.map(piece => pieces.symbolId(piece)))
    expect(new Set(ids).size).toBe(12)
    expect(set).not.toMatch(/ id="(?:white|black)-/u)
  })

  it.each(keys)('keeps every path of the %s and sets each paint through a variable', piece => {
    const symbol = new RegExp(`<symbol id="${pieces.symbolId(piece)}"[^>]*>(.*?)</symbol>`, 'u').exec(set)![1]!
    expect(paths(symbol)).toEqual(paths(pieces.DRAWINGS[piece]))
    for (const [, tag] of symbol.matchAll(/<(?:g|path|circle)\b([^>]*)>/gu)) {
      expect(tag).toMatch(/style="fill:var\(--rf,[^;]+\);stroke:var\(--rs,[^;]+\);stroke-width:var\(--rw,[^;]+\)/u)
      expect(tag).not.toMatch(/ (?:fill|stroke|stroke-width)="/u)
    }
  })

  it.each(keys)('keeps every attribute of the %s that paints nothing, dropping only its id', piece => {
    const symbol = new RegExp(`<symbol id="${pieces.symbolId(piece)}"[^>]*>(.*?)</symbol>`, 'u').exec(set)![1]!
    expect(unpainted(symbol)).toEqual(unpainted(pieces.DRAWINGS[piece]))
  })

  it("falls back to a drawing's own paint, its inline style over its attributes", () => {
    expect(set).toContain('style="fill:var(--rf,#000000);stroke:var(--rs,#000000);stroke-width:var(--rw,inherit)"')
    expect(set).toContain('style="fill:var(--rf,#fff);stroke:var(--rs,#000);stroke-width:var(--rw,1.5)')
  })
})

describe('drawn', () => {
  it('refers to the symbol, painting over it through the style it takes', () => {
    expect(pieces.drawn('N')).toBe('<use width="45" height="45" href="#piece-wn"/>')
    expect(pieces.drawn('P', '--rf:red')).toBe('<use width="45" height="45" href="#piece-wp" style="--rf:red"/>')
  })
})

describe('ringed', () => {
  it('draws a white piece once and a black piece over a ring', () => {
    expect(pieces.ringed('Q', 'halo')).toBe('<use width="45" height="45" href="#piece-wq"/>')
    expect(pieces.ringed('q', 'halo')).toBe(
      '<use class="halo" width="45" height="45" href="#piece-bq"/><use width="45" height="45" href="#piece-bq"/>'
    )
  })
})
