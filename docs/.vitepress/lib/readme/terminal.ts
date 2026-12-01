import palette from '../rendered/palette.json' with { type: 'json' }
import runs    from '../rendered/runs.json' with { type: 'json' }
import type { Piece }   from '../site/pieces.ts'
import type { Scheme }  from './preview.ts'

/**
 * The width tiers the README's terminal is drawn at, each beside the run the
 * CLI printed at its column count and the width in CSS pixels the image shows
 * at.
 */
export const TIERS = {
  medium : { pixels: 652, run: 'match-demo-medium' },
  narrow : { pixels: 350, run: 'match-demo-narrow' },
  wide   : { pixels: 815, run: 'match-demo' }
} as const satisfies Record<string, { pixels: number, run: keyof typeof runs }>

export type Tier = keyof typeof TIERS

/**
 * How a printed run is styled: the palette role the CLI names for its color or
 * the hex of a color no role holds, a background, and whether it is bold.
 */
interface Style {
  background? : string
  bold?       : boolean
  color?      : string
  role?       : string
}

/**
 * One line the CLI printed as the runs of text it colors.
 */
export type Printed = readonly { style?: Style, text: string }[]

/**
 * What one state of the terminal shows: how many characters of the command are
 * typed, whether the shell's suggestion for the rest is drawn, and how many of
 * the output's parts are printed.
 */
export interface Beat {
  parts     : number
  suggested : boolean
  typed     : number
}

/**
 * One Beat beside how long it shows in milliseconds.
 */
export interface Step {
  beat : Beat
  hold : number
}

/**
 * What a tier's terminal shows: the command, its columns, the lines the CLI
 * printed beside the part each belongs to, and the size the image is drawn at.
 */
export interface Session {
  columns : number
  command : string
  height  : number
  lines   : readonly Printed[]
  parts   : readonly number[]
  width   : number
}

/**
 * How the terminal is measured in CSS pixels: the font's size, the advance of
 * one of its columns, the height of a line, the margin around the text, the
 * title bar's height, the gap under the bar, and the room under the last line.
 */
export const GRID = { advance: 7.8, bar: 33, foot: 10, gap: 14, line: 18, margin: 17, size: 13 } as const

/**
 * The colors of GitHub's own code blocks in each scheme, the ground, the rule,
 * and the text.
 */
export const GROUNDS = {
  dark  : { ground: '#000000', rule: '#3d444d', text: '#e6edf3' },
  light : { ground: '#ffffff', rule: '#d1d9e0', text: '#1f2328' }
} as const satisfies Record<Scheme, Record<string, string>>

/**
 * How long each beat of the session shows in milliseconds: the opening on the
 * finished run, the empty prompt, each character typed, the suggestion shown,
 * the suggestion taken, the command entered, each part printed, and the
 * finished run before the loop starts over.
 */
const HOLDS = {
  accepted : 600,
  entered  : 350,
  finished : 3500,
  opening  : 1500,
  part     : 420,
  prompt   : 700,
  suggest  : 1100,
  typed    : 90
} as const

/**
 * The characters the shell has typed when it first suggests the rest of the
 * command from its history.
 */
const SUGGESTS = 'scotch m'.length

export const GLYPHS: Readonly<Record<string, Piece>> = Object.fromEntries(
  [...'♔♕♖♗♘♙♚♛♜♝♞♟'].map((glyph, at) => [glyph, 'KQRBNPkqrbnp'[at]! as Piece])
)

/**
 * The colors a palette role names, as the CLI writes them.
 */
export const ROLES = palette as Record<string, { bold: boolean, color: string | null }>

/**
 * Lists each color the terminal draws in beside the grounds: the CLI's palette
 * and each background its board sets.
 */
export function colorsOf(): string[] {
  const boards = Object.values(TIERS).flatMap(({ run }) =>
    (runs[run] as unknown as { styles: Style[] }).styles.flatMap(({ background, color }) =>
      [background, color].filter(each => each !== undefined)))
  return [...new Set([...Object.values(ROLES).flatMap(({ color }) => color ?? []), ...boards, '#ececec'])]
}

/**
 * Counts the columns a run of printed text takes, a piece's text variation
 * selector taking none.
 */
export function columnsOf(text: string): number {
  return [...text.replaceAll('︎', '')].length
}

/**
 * Wraps the command a shell prints after its `$ ` prompt at the session's
 * columns, breaking after a space where one fits, each row hanging beneath the
 * first row's command, two columns in from the prompt.
 */
export function wrapped(command: string, columns: number): string[] {
  const room = columns - 2
  return command.match(new RegExp(`.{1,${room}}(?=\\s|$)\\s*|.{1,${room}}`, 'gu')) ?? ['']
}

/**
 * Reads the session a tier shows, each line tagged with the part of the report
 * it prints with, a blank line printing with the part after it.
 */
export function sessionOf(tier: Tier): Session {
  const { columns, command, lines, spans, styles } = runs[TIERS[tier].run] as unknown as {
    columns : number
    command : string
    lines   : string[]
    spans   : [string, number?][][]
    styles  : Style[]
  }
  const printed = spans.map((row): Printed => row.map(([text, style]) =>
    ({ text, style: style === undefined ? undefined : styles[style] })))
  let part = -1
  const parts = lines.map((text, at) => {
    if (text.trim() && !lines[at - 1]?.trim()) part++
    return text.trim() ? part : part + 1
  })
  const rows = wrapped(command, columns).length + lines.length + 1
  return {
    columns,
    command,
    height : GRID.bar + GRID.gap + rows * GRID.line + GRID.foot,
    lines  : printed,
    parts,
    width  : TIERS[tier].pixels
  }
}

/**
 * Counts the parts the session's report prints in.
 */
export function partsOf(session: Session): number {
  return Math.max(...session.parts.filter((_, at) => session.lines[at]!.length > 0)) + 1
}

/**
 * Lists the beats the session plays: the finished run, then the empty prompt,
 * the command typed a character at a time, its suggestion shown and taken, and
 * the report printed a part at a time, ending on the finished run.
 */
export function stepsOf(session: Session): Step[] {
  const { command } = session
  const all   = partsOf(session)
  const done  = { parts: all, suggested: false, typed: command.length }
  const typing = Array.from({ length: SUGGESTS + 1 }, (_, count): Step =>
    ({ beat: { parts: 0, suggested: false, typed: count }, hold: count ? HOLDS.typed : HOLDS.prompt }))
  return [
    { beat: done, hold: HOLDS.opening },
    ...typing,
    { beat: { parts: 0, suggested: true, typed: SUGGESTS }, hold: HOLDS.suggest },
    { beat: { parts: 0, suggested: false, typed: command.length }, hold: HOLDS.accepted },
    { beat: { parts: 0, suggested: false, typed: command.length }, hold: HOLDS.entered },
    ...Array.from({ length: all }, (_, at): Step =>
      ({ beat: { ...done, parts: at + 1 }, hold: at + 1 === all ? HOLDS.finished : HOLDS.part }))
  ]
}
