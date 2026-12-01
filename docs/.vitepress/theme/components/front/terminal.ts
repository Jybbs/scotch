import { type VNode, h } from 'vue'

import type { Line, Style } from '../../../lib/front/printed.ts'

/**
 * The dark screen every terminal on the front page and in the Guide draws,
 * translucent over the front page's layer wherever the reader allows
 * transparency.
 */
export const SCREEN = [
  'grid overflow-hidden rounded-[9px] bg-dark text-ground [box-shadow:0_0_0_1px_var(--sc-rule)]',
  'in-[.VPHome]:bg-[color-mix(in_srgb,var(--sc-dark)_88%,transparent)]',
  'in-[.VPHome]:[backdrop-filter:blur(2px)]',
  'in-[.VPHome]:opaque:bg-dark in-[.VPHome]:opaque:[backdrop-filter:none]'
]

/**
 * The printed text of a terminal, in the code face.
 */
export const PRINTED = 'm-0 overflow-hidden px-4 py-3.5 font-code text-[0.875rem]/[1.75] font-normal '
                     + 'whitespace-pre-wrap'

/**
 * The dimmed text of the screen.
 */
const DIM = 'text-[color-mix(in_oklab,var(--sc-ground)_70%,var(--sc-dark))]'

/**
 * A line a command printed, set in from the prompt and dimmed beside it.
 */
export const OUT = `pl-[2ch] ${DIM}`

/**
 * The prompt's color, the series' violet lightened until it reads at 4.5:1 on
 * the lighter screen the front page draws in the light scheme.
 */
const PROMPT = 'text-[color-mix(in_oklab,var(--sc-series-4)_80%,var(--sc-ground))]'

/**
 * The class each color the CLI names by role draws in on the terminal's dark
 * screen, in the site's own tokens, a role missing here drawing in the
 * screen's own color. The stored and submitted games take the dark scheme's
 * `start_stored` and `start_submitted` mixes in both schemes, since the screen
 * stays dark.
 */
const ROLES: Readonly<Record<string, string>> = {
  accent    : 'text-series-4',
  alert     : 'text-critical',
  amber     : 'text-warning',
  bright    : DIM,
  copper    : 'text-warning',
  draw      : 'text-series-1',
  light     : 'text-light',
  mute      : DIM,
  rule      : DIM,
  stored    : 'text-[color-mix(in_oklab,var(--sc-series-3)_69%,var(--sc-ground))]',
  submitted : 'text-[color-mix(in_oklab,var(--sc-series-2)_54%,var(--sc-ground))]'
}

/**
 * Tells a line whose columns are aligned by runs of spaces, or a rule drawn
 * beneath them, which a screen too narrow for it scrolls instead of wrapping
 * apart.
 */
export function tabular({ text }: Line): boolean {
  return /\S {3,}\S|─{3}/u.test(text)
}

/**
 * Draws a line the CLI printed in the colors it wrote it in, set in from the
 * prompt, a wrapped line hanging beneath its label's column.
 */
export function printed(line: Line): VNode {
  const { hang, runs } = line
  return h('div', {
    'class'    : 'pl-[2ch]',
    'data-out' : '',
    'data-tab' : tabular(line) ? '' : undefined,
    'style'    : hang ? { paddingLeft: `${hang + 2}ch`, textIndent: `-${hang}ch` } : undefined
  }, runs.length > 0 ? runs.flatMap(each => run(each)) : ' ')
}

/**
 * Breaks a text into the pieces a line may wrap between, a path breaking after
 * each slash instead of inside a name.
 */
function breakable(text: string): (VNode | string)[] {
  return text.split(/(?<=\/)/u).flatMap((piece, at) => at ? [h('wbr'), piece] : [piece])
}

/**
 * Draws one run of a printed line.
 */
function run({ style, text }: Line['runs'][number]): (VNode | string)[] {
  if (!style) return breakable(text)
  return [h('span', {
    class : [style.bold ? 'font-bold' : '', style.role ? ROLES[style.role] : ''],
    style : colored(style)
  }, breakable(text))]
}

/**
 * Reads the inline colors of a style: its background and the color no role
 * names.
 */
function colored({ background, color }: Style): Record<string, string> | undefined {
  return background || color ? { ...background && { background }, ...color && { color } } : undefined
}

/**
 * Draws the prompt a command is typed behind, in bold where `bold` is set.
 */
export function prompt(text: string, bold = false): VNode {
  return h('span', { class: bold ? `font-bold ${PROMPT}` : PROMPT }, text)
}

/**
 * Draws the block cursor, blinking while the drawings move.
 */
export function cursor(): VNode {
  return h('span', {
    'data-cursor' : '',
    'class'       : 'inline-block h-[1.05em] w-[0.55em] bg-ground align-[-0.18em] playing:animate-blink'
  })
}

/**
 * Draws one light of a window's title bar.
 */
function light(): VNode {
  return h('i', {
    class: 'size-[9px] rounded-[50%] bg-[color-mix(in_oklab,var(--sc-ground)_22%,var(--sc-dark))]'
  })
}

/**
 * Draws the three lights of a window's title bar beside the folder it is
 * open in.
 */
export function lights(): VNode[] {
  return [light(), light(), light(), h('span', { class: 'mx-auto' }, '~/scotch')]
}

/**
 * Draws a terminal's title bar over its contents, the bar's items laid out
 * by `layout`, hidden from a screen reader unless `hidden` is cleared for a
 * bar holding a control.
 */
export function bar(items: (VNode | null)[], hidden = true, layout = ''): VNode {
  return h('header', {
    'aria-hidden' : hidden ? 'true' : undefined,
    'class'       : [
      'flex items-center gap-[7px] px-3 font-code text-[0.65rem]/none font-medium tracking-[0.06em]',
      'bg-[color-mix(in_oklab,var(--sc-ground)_10%,var(--sc-dark))]',
      'text-[color-mix(in_oklab,var(--sc-ground)_62%,var(--sc-dark))]',
      'in-[.VPHome]:bg-[color-mix(in_srgb,var(--sc-ground)_8%,transparent)]',
      layout
    ]
  }, items)
}
