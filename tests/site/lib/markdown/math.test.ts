import { createMarkdownRenderer } from 'vitepress'
import { describe, expect, it }   from 'vitest'

import { markdownRules } from '../../../../docs/.vitepress/lib/markdown/rules.ts'
import { pageText }      from '../../common/pages.ts'

const md = await createMarkdownRenderer('/tmp', { config: markdownRules })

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
  it.each(['keys', 'reading'])('sets every expression of the %s methods page as MathML', page => {
    const source = pageText(`methods/${page}.md`)
    const html  = md.render(source)
    const count = [...source.matchAll(/\$\$[^]*?\$\$|\$[^$\n]+\$/gu)].length
    expect(count).toBeGreaterThan(0)
    expect(html.match(/<math[\s>]/gu)).toHaveLength(count)
    expect(html).not.toMatch(/<mjx-|<svg|class="temml-error"|color:#b22222|\$/u)
  })

  it('keeps a {{…}} in an expression as written', () => {
    expect(read('Is $\\text{\\{\\{a\\}\\}}$.\n')).toEqual(['{{a}}'])
    expect(md.render('$x$\n')).toContain('<math v-pre')
    expect(md.render('$$\nx\n$$\n')).toContain('<math v-pre')
  })

  it('sets a display expression as block MathML', () => {
    expect(md.render('$$\nx^2\n$$\n')).toContain('display="block"')
  })
})
