import { DURATIONS } from '../motion/timing.ts'
import { DRAWINGS } from '../site/pieces.ts'
import type { Outliner } from './outline.ts'
import * as parts from './parts.ts'
import type { Scheme } from './preview.ts'
import * as terminal from './terminal.ts'

/**
 * A cell of the terminal, as its column and its row.
 */
interface Cell {
  column: number
  row: number
}

/**
 * Where the cursor stands at a moment: the cell it leaves, the cell it reaches,
 * and the point between them in CSS pixels from the left of the panel and from
 * the first row.
 */
interface Glide {
  from?: Cell
  to?: Cell
  x: number
  y: number
}

/**
 * Finds where the cursor stands at a beat: after the typed characters while
 * the command is typed, at the prompt below the finished run, and nowhere
 * while the report prints.
 */
function cursorOf(session: terminal.Session, beat: terminal.Beat): Cell | undefined {
  const rows = terminal.wrapped(session.command, session.columns)
  if (beat.parts >= terminal.partsOf(session)) return { column: 2, row: rows.length + session.lines.length }
  return beat.parts > 0 ? undefined : typingAt(rows, beat.typed)
}

/**
 * Reads how far a moment has carried a mark `pixels` device pixels along the
 * site's glide over `span` milliseconds, starting `delay` milliseconds into the
 * move, in whole pixels.
 */
function eased(moment: terminal.Moment, pixels: number, span: number, delay = 0): number {
  return parts.stride({ from: 0, span, t: moment.t - delay, to: 1 }, pixels)
}

/**
 * Finds where the cursor stands at a moment, in CSS pixels from the left of the
 * panel and from the first row: the cells it leaves and reaches, and the point
 * it has glided to between them, a cursor appearing or vanishing standing still.
 */
function glideOf(session: terminal.Session, moment: terminal.Moment, scale: number): Glide {
  const { GRID } = terminal
  const [from, to] = [cursorOf(session, moment.before), cursorOf(session, moment.beat)]
  const glide = terminal.moveOf(moment.before, moment.beat) === 'type' ? terminal.SPANS.type : DURATIONS.glide
  const ends = [from ?? to, to ?? from].map((cell) => cell ?? { column: 0, row: 0 })
  const [ax, ay, bx, by] = ends.flatMap(({ column, row }) => [GRID.margin + column * GRID.advance, row * GRID.line])
  const share = from && to ? eased(moment, Math.max(Math.abs(bx! - ax!), Math.abs(by! - ay!)) * scale, glide) : 1
  return { from, to, x: ax! + (bx! - ax!) * share, y: ay! + (by! - ay!) * share }
}

/**
 * Sets the text of one run at a column of a row, in the weight and color its
 * style gives it.
 */
async function textOf(
  text: string,
  style: { bold: boolean; color: string },
  outliner: Outliner,
  where: { row: number; x: number }
): Promise<string> {
  const { x } = where
  const y = terminal.GRID.bar + terminal.GRID.gap + where.row * terminal.GRID.line
  const paths = await outliner.line(text, {
    bold: style.bold,
    color: style.color,
    face: 'code',
    height: terminal.GRID.line,
    size: terminal.GRID.size,
    width: Math.ceil(terminal.columnsOf(text) * terminal.GRID.advance)
  })
  return paths ? `<g transform="translate(${x} ${y})">${paths}</g>` : ''
}

/**
 * Draws a piece at the cell of a square the CLI printed it on.
 */
function pieceOf(glyph: string, column: number, row: number, align: (value: number) => number): string {
  const { GRID } = terminal
  const side = GRID.line - 1
  const x = align(GRID.margin + column * GRID.advance + (2 * GRID.advance - side) / 2)
  const y = align(GRID.bar + GRID.gap + row * GRID.line + (GRID.line - side) / 2)
  const body = DRAWINGS[terminal.GLYPHS[glyph]!].replace(/ id="[^"]*"/u, '')
  return `<g transform="translate(${x} ${y}) scale(${side / 45})">${body}</g>`
}

/**
 * Draws one printed line at a row: each run's background, the piece standing on
 * a square, or the run's text.
 */
async function lineOf(
  line: terminal.Printed,
  row: number,
  text: string,
  outliner: Outliner,
  align: (value: number) => number
): Promise<string> {
  const { GRID } = terminal
  let column = 0
  const drawn: Promise<string>[] = []
  for (const { style, text: run } of line) {
    const here = column
    const width = terminal.columnsOf(run)
    column += width
    const x = align(GRID.margin + here * GRID.advance)
    if (style?.background) {
      const right = align(GRID.margin + column * GRID.advance)
      const y = GRID.bar + GRID.gap + row * GRID.line
      drawn.push(Promise.resolve(parts.rect({ fill: style.background, height: GRID.line, width: right - x, x, y })))
    }
    const glyph = [...run].find((each) => each in terminal.GLYPHS)
    if (glyph) {
      drawn.push(Promise.resolve(pieceOf(glyph, here, row, align)))
      continue
    }
    if (!run.trim()) continue
    const role = style?.role ? terminal.ROLES[style.role] : undefined
    const look = { bold: style?.bold ?? role?.bold ?? false, color: style?.color ?? role?.color ?? text }
    drawn.push(textOf(run, look, outliner, { row, x }))
  }
  return (await Promise.all(drawn)).join('')
}

/**
 * Draws the prompt and the command typed after it, wrapped at the session's
 * columns, the shell's suggestion for the rest drawn in gray after it, fading
 * in as the shell offers it and turning to the text's color as it is taken.
 */
function promptOf(
  session: terminal.Session,
  moment: terminal.Moment,
  colors: { quiet: string; text: string },
  outliner: Outliner,
  align: (value: number) => number
): Promise<string>[] {
  const { GRID } = terminal
  const { quiet, text } = colors
  const move = terminal.moveOf(moment.before, moment.beat)
  const shown = move === 'clear' ? moment.before : moment.beat
  const fade = Math.min(1, moment.t / DURATIONS.fade)
  const inked = session.command.slice(0, move === 'accept' ? moment.before.typed : shown.typed)
  const offered = shown.suggested || move === 'accept'
  const body: Promise<string>[] = []
  let start = 0
  for (const [row, chunk] of terminal.wrapped(session.command, session.columns).entries()) {
    const x = align(GRID.margin + 2 * GRID.advance)
    const done = inked.slice(start, start + chunk.length)
    const rest = offered ? chunk.slice(done.length) : ''
    const after = { row, x: align(x + done.length * GRID.advance) }
    if (row === 0) body.push(textOf('$', { bold: false, color: text }, outliner, { row, x: GRID.margin }))
    if (done) body.push(textOf(done, { bold: false, color: text }, outliner, { row, x }))
    if (rest) {
      const gray = textOf(rest, { bold: false, color: quiet }, outliner, after)
      body.push(gray.then((drawn) => parts.at(0, 0, drawn, move === 'suggest' ? fade : 1)))
    }
    if (rest && move === 'accept') {
      body.push(textOf(rest, { bold: false, color: text }, outliner, after).then((drawn) => parts.at(0, 0, drawn, fade)))
    }
    start += chunk.length
  }
  return body
}

/**
 * Finds the cell after the `typed` characters of a command wrapped into `rows`,
 * a character at the end of a row opening the next.
 */
function typingAt(rows: string[], typed: number): Cell {
  let before = 0
  for (const [row, chunk] of rows.entries()) {
    if (typed < before + chunk.length || row === rows.length - 1) return { column: 2 + typed - before, row }
    before += chunk.length
  }
  return { column: 2, row: 0 }
}

/**
 * Finds the right edge in CSS pixels of what each row of the session shows,
 * the prompt's rows, the report's lines, and the prompt under the finished run.
 */
function extentsOf(session: terminal.Session): number[] {
  const { GRID } = terminal
  const edge = (columns: number): number => GRID.margin + columns * GRID.advance
  return [
    ...terminal.wrapped(session.command, session.columns).map((chunk) => edge(2 + chunk.length)),
    ...session.lines.map((line) => edge(line.reduce((sum, { text }) => sum + terminal.columnsOf(text), 0))),
    edge(3)
  ]
}

/**
 * Finds where each row a moment reveals or wipes stops showing, in CSS pixels
 * from the panel's left edge, as a row and its edge, leaving out every row it
 * shows whole: the prompt's row up to the cursor while a character is typed,
 * each row of a part printed swept open in turn, the blank ones passed over and
 * the prompt under the run swept with them, and every row swept shut right to
 * left while the screen clears, the prompt itself kept.
 */
function revealsOf(session: terminal.Session, cursor: number, moment: terminal.Moment, scale: number): Map<number, number> {
  const { GRID } = terminal
  const extents = extentsOf(session)
  const used = terminal.wrapped(session.command, session.columns).length
  const { before, beat } = moment
  const move = terminal.moveOf(before, beat)
  const reach = new Map<number, number>()
  if (move === 'type') reach.set(typingAt(terminal.wrapped(session.command, session.columns), beat.typed).row, cursor)
  if (move === 'clear') {
    for (const [row, extent] of extents.entries()) {
      const floor = GRID.margin + (row ? 0 : 2 * GRID.advance)
      reach.set(row, extent - (extent - floor) * eased(moment, (extent - floor) * scale, DURATIONS.enter))
    }
  }
  if (move === 'print') {
    const printed = session.parts.flatMap((part, at) => (part >= before.parts && part < beat.parts ? [used + at] : []))
    const prompt = beat.parts >= terminal.partsOf(session) ? [extents.length - 1] : []
    const rows = [...printed, ...prompt].filter((row) => extents[row]! > GRID.margin)
    const lag = (DURATIONS.enter - DURATIONS.move) / Math.max(1, rows.length - 1)
    for (const [order, row] of rows.entries()) {
      const width = extents[row]! - GRID.margin
      reach.set(row, GRID.margin + width * eased(moment, width * scale, DURATIONS.move, order * lag))
    }
  }
  for (const [row, edge] of reach) if (edge >= extents[row]!) reach.delete(row)
  return reach
}

/**
 * Draws one moment of the terminal in one scheme as an SVG at the tier's width:
 * the panel headed TERMINAL, the prompt with the command typed so far and the
 * shell's suggestion for the rest in gray, the parts of the report printed,
 * the ground covering whatever a row does not show yet, and the cursor gliding
 * between the cells of the two beats, each mark aligned to the pixels of a
 * rendering at `scale`.
 */
export async function drawMoment(
  session: terminal.Session,
  moment: terminal.Moment,
  scheme: Scheme,
  outliner: Outliner,
  scale = 1
): Promise<string> {
  const { GRID } = terminal
  const { ground, rule, text } = terminal.GROUNDS[scheme]
  const { height, width } = session
  const align = (value: number): number => parts.snap(value, scale)
  const quiet = terminal.ROLES.mute!.color!
  const used = terminal.wrapped(session.command, session.columns).length
  const move = terminal.moveOf(moment.before, moment.beat)
  const shown = move === 'clear' ? moment.before : moment.beat
  const finished = shown.parts >= terminal.partsOf(session)
  const title = await Promise.all([
    outliner.line('TERMINAL', { color: text, face: 'code', height: 32, size: 11, spacing: 1.1, width: 90 }),
    outliner.line('zsh · ~/scotch', { align: 'flex-end', color: quiet, face: 'code', height: 32, size: 11, width: 180 })
  ])
  const body = promptOf(session, moment, { quiet, text }, outliner, align)
  session.lines.forEach((line, row) => {
    if (session.parts[row]! < shown.parts) body.push(lineOf(line, used + row, text, outliner, align))
  })
  if (finished) body.push(textOf('$', { bold: false, color: text }, outliner, { row: used + session.lines.length, x: GRID.margin }))
  const { from, to, x, y } = glideOf(session, moment, scale)
  const reveals = revealsOf(session, x, moment, scale)
  const covers = [...reveals].map(([row, at]) =>
    parts.rect({ fill: ground, height: GRID.line, width: width - 1 - align(at), x: align(at), y: GRID.bar + GRID.gap + row * GRID.line })
  )
  const shows = to && (from || !reveals.has(to.row))
  const bar = shows ? parts.rect({ fill: text, height: GRID.line - 6, width: 2, x: align(x), y: align(GRID.bar + GRID.gap + y + 3) }) : ''
  const size = `width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"`
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" ${size}>` +
    `<rect x="0.5" y="0.5" width="${width - 1}" height="${height - 1}" rx="7" fill="${ground}" stroke="${rule}"/>` +
    `<g transform="translate(${GRID.margin} 0)">${title[0]}</g>` +
    `<g transform="translate(${width - GRID.margin - 180} 0)">${title[1]}</g>` +
    parts.rect({ fill: terminal.ROLES.accent!.color!, height: 2, width: 62, x: GRID.margin, y: GRID.bar - 2 }) +
    parts.rect({ fill: rule, height: 1, width: width - 2, x: 1, y: GRID.bar - 1 }) +
    (await Promise.all(body)).join('') +
    covers.join('') +
    bar +
    '</svg>'
  )
}
