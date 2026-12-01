import runs from '../rendered/runs.json' with { type: 'json' }

/**
 * How a run of a printed line is drawn: the palette role the CLI names for
 * its color or the hex of a color no role holds, a background, and whether it
 * is bold.
 */
export interface Style {
  background? : string
  bold?       : boolean
  color?      : string
  role?       : string
}

/**
 * One line a command printed: its text, the runs of text a terminal colors it
 * in, and the columns a wrapped line sets in beneath its first.
 */
export interface Line {
  hang : number
  runs : readonly Run[]
  text : string
}

/**
 * One run of a printed line, beside the style the CLI wrote it in.
 */
export interface Run {
  style? : Style
  text   : string
}

/**
 * One command beside the lines it printed.
 */
export interface Printed {
  command : string
  out     : readonly Line[]
}

/**
 * Reads the lines the CLI printed for the run `name`, as far as the first one
 * `until` accepts, or all of them.
 */
export function printedOf(name: keyof typeof runs, until?: (line: string) => boolean): Printed {
  const { command, lines, spans, styles } = runs[name]
  const hang = 'hang' in runs[name] ? runs[name].hang as number : 0
  const out  = lines.map((text, at): Line => ({
    hang : hang,
    text : text,
    runs : spans[at]!.map(([part, index]) => ({
      text  : part as string,
      style : index === undefined ? undefined : styles[index as number] as Style
    }))
  }))
  const stop = until ? out.findIndex(line => until(line.text)) : -1
  return { command, out: stop < 0 ? out : out.slice(0, stop + 1) }
}
