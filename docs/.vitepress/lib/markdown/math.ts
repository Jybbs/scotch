import type { MarkdownRenderer } from 'vitepress'

/**
 * Reads inline math written in GitHub's form, its TeX set between backticks
 * inside the dollar signs, as the TeX alone, so an expression a page writes in
 * that form to keep Markdown off a backslash renders on the site as it does on
 * GitHub rather than with a backtick at each end.
 *
 * Args:
 *   md: The renderer VitePress builds for the site.
 */
export function readGitHubMath(md: MarkdownRenderer): void {
  md.core.ruler.push('scotch-math', (state) => {
    for (const child of state.tokens.flatMap((token) => token.children ?? [])) {
      if (child.type === 'math_inline') child.content = child.content.replace(/^`([^]*)`$/u, '$1')
    }
  })
}

/**
 * Marks each expression's MathML `v-pre`, so Vue sets its text as written
 * rather than reading a `{{…}}` in it as an interpolation, as VitePress's own
 * math option did.
 *
 * Args:
 *   md: The renderer VitePress builds for the site.
 */
export function holdMathText(md: MarkdownRenderer): void {
  for (const kind of ['math_inline', 'math_block'] as const) {
    const rule = md.renderer.rules[kind]!
    md.renderer.rules[kind] = (...args) => rule(...args).replace(/^<math\b/u, '<math v-pre')
  }
}
