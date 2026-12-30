import { DRAWINGS } from '../site/pieces.ts'
import type { Outliner } from './outline.ts'
import { rect } from './parts.ts'
import type { Scheme } from './preview.ts'
import { GLYPHS, GRID, GROUNDS, ROLES, type Beat, type Printed, type Session, columnsOf, partsOf, wrapped } from './terminal.ts'

/**
 * Sets the text of one run at a column of a row, in the weight and color its
 * style gives it.
 */
async function textOf(
  text: string,
  style: { bold: boolean; color: string },
  outliner: Outliner,
  at: { row: number; x: number }
): Promise<string> {
  const { x } = at
  const y = GRID.bar + GRID.gap + at.row * GRID.line
  const paths = await outliner.line(text, {
    bold: style.bold,
    color: style.color,
    face: 'code',
    height: GRID.line,
    size: GRID.size,
    width: Math.ceil(columnsOf(text) * GRID.advance)
  })
  return paths ? `<g transform="translate(${x} ${y})">${paths}</g>` : ''
}

/**
 * Draws a piece at the cell of a square the CLI printed it on.
 */
function pieceOf(glyph: string, column: number, row: number, align: (value: number) => number): string {
  const side = GRID.line - 1
  const x = align(GRID.margin + column * GRID.advance + (2 * GRID.advance - side) / 2)
  const y = align(GRID.bar + GRID.gap + row * GRID.line + (GRID.line - side) / 2)
  const body = DRAWINGS[GLYPHS[glyph]!].replace(/ id="[^"]*"/u, '')
  return `<g transform="translate(${x} ${y}) scale(${side / 45})">${body}</g>`
}

/**
 * Draws one printed line at a row: each run's background, the piece standing on
 * a square, or the run's text.
 */
async function lineOf(line: Printed, row: number, text: string, outliner: Outliner, align: (value: number) => number): Promise<string> {
  let column = 0
  const drawn: Promise<string>[] = []
  for (const { style, text: run } of line) {
    const here = column
    const width = columnsOf(run)
    column += width
    const x = align(GRID.margin + here * GRID.advance)
    if (style?.background) {
      const right = align(GRID.margin + column * GRID.advance)
      drawn.push(
        Promise.resolve(rect({ fill: style.background, height: GRID.line, width: right - x, x, y: GRID.bar + GRID.gap + row * GRID.line }))
      )
    }
    const glyph = [...run].find((each) => each in GLYPHS)
    if (glyph) {
      drawn.push(Promise.resolve(pieceOf(glyph, here, row, align)))
      continue
    }
    if (!run.trim()) continue
    const role = style?.role ? ROLES[style.role] : undefined
    drawn.push(textOf(run, { bold: style?.bold ?? role?.bold ?? false, color: style?.color ?? role?.color ?? text }, outliner, { row, x }))
  }
  return (await Promise.all(drawn)).join('')
}

/**
 * Draws the prompt and the command typed after it, wrapped at the session's
 * columns, the shell's suggestion for the rest drawn in gray after it.
 */
function promptOf(
  session: Session,
  beat: Beat,
  colors: { quiet: string; text: string },
  outliner: Outliner,
  align: (value: number) => number
): Promise<string>[] {
  const { quiet, text } = colors
  const rows = wrapped(session.command, session.columns)
  const shown = session.command.slice(0, beat.typed)
  const body: Promise<string>[] = []
  let at = 0
  for (const [row, chunk] of rows.entries()) {
    const x = align(GRID.margin + 2 * GRID.advance)
    const done = shown.slice(at, at + chunk.length)
    const rest = beat.suggested ? chunk.slice(done.length) : ''
    if (row === 0) body.push(textOf('$', { bold: false, color: text }, outliner, { row, x: GRID.margin }))
    if (done) body.push(textOf(done, { bold: false, color: text }, outliner, { row, x }))
    if (rest) body.push(textOf(rest, { bold: false, color: quiet }, outliner, { row, x: align(x + done.length * GRID.advance) }))
    at += chunk.length
  }
  return body
}

/**
 * Finds the cell after the `typed` characters of a command wrapped into `rows`,
 * a character at the end of a row opening the next.
 */
function typingAt(rows: string[], typed: number): { column: number; row: number } {
  let before = 0
  for (const [row, chunk] of rows.entries()) {
    if (typed < before + chunk.length || row === rows.length - 1) return { column: 2 + typed - before, row }
    before += chunk.length
  }
  return { column: 2, row: 0 }
}

/**
 * Draws one beat of the terminal in one scheme as an SVG at the tier's width:
 * the panel headed TERMINAL, the prompt with the command typed so far and the
 * shell's suggestion for the rest in gray, and the parts of the report printed.
 */
export async function drawBeat(
  session: Session,
  beat: Beat,
  scheme: Scheme,
  outliner: Outliner,
  align: (value: number) => number = (value) => value
): Promise<string> {
  const { ground, rule, text } = GROUNDS[scheme]
  const { height, width } = session
  const quiet = ROLES.mute!.color!
  const used = wrapped(session.command, session.columns).length
  const last = used + session.lines.length
  const finished = beat.parts >= partsOf(session)
  const title = await Promise.all([
    outliner.line('TERMINAL', { color: text, face: 'code', height: 32, size: 11, spacing: 1.1, width: 90 }),
    outliner.line('zsh · ~/scotch', { align: 'flex-end', color: quiet, face: 'code', height: 32, size: 11, width: 180 })
  ])
  const body = promptOf(session, beat, { quiet, text }, outliner, align)
  session.lines.forEach((line, row) => {
    if (session.parts[row]! < beat.parts) body.push(lineOf(line, used + row, text, outliner, align))
  })
  if (finished) body.push(textOf('$', { bold: false, color: text }, outliner, { row: last, x: GRID.margin }))
  const typing = typingAt(wrapped(session.command, session.columns), beat.typed)
  const cursor = finished ? { column: 2, row: last } : beat.parts > 0 ? undefined : typing
  const bar =
    cursor &&
    rect({
      fill: text,
      height: GRID.line - 6,
      width: 2,
      x: align(GRID.margin + cursor.column * GRID.advance),
      y: GRID.bar + GRID.gap + cursor.row * GRID.line + 3
    })
  const size = `width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"`
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" ${size}>` +
    `<rect x="0.5" y="0.5" width="${width - 1}" height="${height - 1}" rx="7" fill="${ground}" stroke="${rule}"/>` +
    `<g transform="translate(${GRID.margin} 0)">${title[0]}</g>` +
    `<g transform="translate(${width - GRID.margin - 180} 0)">${title[1]}</g>` +
    rect({ fill: ROLES.accent!.color!, height: 2, width: 62, x: GRID.margin, y: GRID.bar - 2 }) +
    rect({ fill: rule, height: 1, width: width - 2, x: 1, y: GRID.bar - 1 }) +
    (await Promise.all(body)).join('') +
    (bar ?? '') +
    '</svg>'
  )
}
