import { readFileSync }           from 'node:fs'
import { createMarkdownRenderer } from 'vitepress'
import { describe, expect, it }   from 'vitest'

import { markdownRules } from '../../../../docs/.vitepress/lib/markdown/rules.ts'

const md = await createMarkdownRenderer('/tmp', { config: markdownRules })

const sourceOf = (page: string) =>
  readFileSync(new URL(`../../../../docs/pages/methods/${page}.md`, import.meta.url), 'utf8')

/**
 * Renders `source` and returns the text of each formula's MathML.
 */
function read(source: string): string[] {
  return [...md.render(source).matchAll(/<math[^>]*>([^]*?)<\/math>/gu)]
    .map(([, mathml]) => mathml!.replaceAll(/<[^>]+>/gu, ''))
}

describe('readGitHubMath', () => {
  it('reads math set between backticks as the TeX alone', () => {
    const plain = read('Holds $\\binom{k}{2}$ pairs.\n')
    expect(plain).toHaveLength(1)
    expect(read('Holds $`\\binom{k}{2}`$ pairs.\n')).toEqual(plain)
  })

  it('leaves math written without backticks as written', () => {
    expect(read('One in $2^{64}$.\n')).toEqual(['264'])
  })
})

describe('markdownItMath', () => {
  it.each(['keys', 'reading'])('sets every expression of a methods page as MathML', page => {
    const source = sourceOf(page)
    const html  = md.render(source)
    const count = [...source.matchAll(/\$\$[^]*?\$\$|\$[^$\n]+\$/gu)].length
    expect(count).toBeGreaterThan(0)
    expect(html.match(/<math[\s>]/gu)).toHaveLength(count)
    expect(html).not.toMatch(/<mjx-|<svg|class="temml-error"|\$/u)
  })

  it('sets a display expression as block MathML', () => {
    expect(md.render('$$\nx^2\n$$\n')).toContain('display="block"')
  })
})
