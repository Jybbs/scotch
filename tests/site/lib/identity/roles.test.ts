import { describe, expect, it } from 'vitest'

import { contrast, mix } from '../../../../docs/.vitepress/lib/identity/colors.ts'
import * as roles from '../../../../docs/.vitepress/lib/identity/roles.ts'
import { propertyOf } from '../../../../docs/.vitepress/lib/identity/tokens.ts'
import { SECTIONS } from '../../../../docs/.vitepress/lib/site/sections.ts'

type Kind = roles.Role['kind']
type Scheme = (typeof SCHEMES)[number]

const SCHEMES = ['dark', 'light'] as const

const LIT_SHARE = 9

const page = (scheme: Scheme): string => roles.resolve(roles.ROLES.page[scheme])
const litRow = (scheme: Scheme): string => mix(roles.resolve(roles.ROLES.run[scheme]), LIT_SHARE, page(scheme), 'srgb')
const rolesOf = (kind: Kind) => Object.entries(roles.ROLES).filter(([, role]) => role.kind === kind)
const grounds = rolesOf('ground')
const crossed = (kind: Kind) =>
  SCHEMES.flatMap((scheme) =>
    rolesOf(kind).flatMap(([role, paints]) =>
      grounds.map(([ground, under]) => ({
        ground,
        paint: roles.resolve(paints[scheme]),
        role,
        scheme,
        under: roles.resolve(under[scheme])
      }))
    )
  )

describe('the roles hold the contrast WCAG 2.2 sets', () => {
  it.each(crossed('text'))('sets $role at 4.5:1 or more on $ground in the $scheme scheme', ({ paint, under }) => {
    expect(contrast(paint, under)).toBeGreaterThanOrEqual(4.5)
  })

  it.each(['lit_number', 'start_stored', 'start_submitted'])('sets the word role %s as text', (role) => {
    expect(roles.ROLES[role as keyof typeof roles.ROLES]?.kind).toBe('text')
  })

  it.each(SCHEMES.flatMap((scheme) => (['lit_number', 'start_stored', 'start_submitted'] as const).map((role) => ({ role, scheme }))))(
    'sets $role at 4.5:1 or more on the lit row in the $scheme scheme',
    ({ role, scheme }) => {
      expect(contrast(roles.resolve(roles.ROLES[role][scheme]), litRow(scheme))).toBeGreaterThanOrEqual(4.5)
    }
  )

  it.each(crossed('mark'))('draws the $role mark at 3:1 or more on $ground in the $scheme scheme', ({ paint, under }) => {
    expect(contrast(paint, under)).toBeGreaterThanOrEqual(3)
  })

  it.each(SCHEMES.flatMap((scheme) => rolesOf('mark').map(([role, paints]) => ({ paint: roles.resolve(paints[scheme]), role, scheme }))))(
    'draws the $role mark at 3:1 or more on the lit row in the $scheme scheme',
    ({ paint, scheme }) => {
      expect(contrast(paint, litRow(scheme))).toBeGreaterThanOrEqual(3)
    }
  )

  it.each(SECTIONS)('accents the $slug preview card at 3:1 or more on the dark page', ({ color }) => {
    expect(contrast(roles.resolve(color), page('dark'))).toBeGreaterThanOrEqual(3)
  })
})

describe('the brand button', () => {
  it.each(SCHEMES)("sets the page's color on the run's fill at 4.5:1 or more in the %s scheme", (scheme) => {
    expect(contrast(page(scheme), roles.resolve(roles.ROLES.run[scheme]))).toBeGreaterThanOrEqual(4.5)
  })
})

describe('resolve', () => {
  it.each([
    ['primary', '#764017'],
    ['white', '#ffffff'],
    ['black', '#000000'],
    [['white', 100, 'black'], '#ffffff']
  ] as [roles.Paint, string][])('resolves %j to %s', (paint, hex) => {
    expect(roles.resolve(paint)).toBe(hex)
  })
})

describe('rolesSheet', () => {
  it('sets each role through light-dark, a mix through color-mix in OKLab, and an end by its keyword', () => {
    expect(roles.rolesSheet({ shade: { dark: ['dark', 66, 'black'], kind: 'ground', light: 'ground' } })).toContain(
      '  --sc-shade: light-dark(var(--sc-ground), color-mix(in oklab, var(--sc-dark) 66%, black));'
    )
  })

  it.each(Object.keys(roles.ROLES))('sets the %s role', (role) => {
    expect(roles.rolesSheet()).toMatch(new RegExp(`^  ${propertyOf(role)}: light-dark\\(`, 'mu'))
  })
})
