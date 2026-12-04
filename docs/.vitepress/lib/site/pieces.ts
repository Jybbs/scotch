import pieces from '../rendered/pieces.json' with { type: 'json' }

export type Piece = keyof typeof pieces

/**
 * The drawing of each piece of Colin M.L. Burnett's set on its 45-unit
 * square, named by its symbol in Forsyth–Edwards Notation, an uppercase letter
 * for a white piece and a lowercase one for a black piece.
 */
export const DRAWINGS = pieces

/**
 * Reads the kind of a piece whatever its color, as the lowercase letter
 * Forsyth–Edwards Notation names it by.
 */
export function pieceKind(piece: Piece): Lowercase<Piece> {
  return piece.toLowerCase() as Lowercase<Piece>
}

/**
 * The properties of the drawing's own fills, strokes, and stroke widths, each
 * the custom property a `use` of the piece sets to paint over it.
 */
const PAINT = { 'fill': '--rf', 'stroke': '--rs', 'stroke-width': '--rw' } as const

const PAINT_KEYS = new Set(Object.keys(PAINT))

/**
 * The size a reference to a symbol takes, the symbol's own square, since a
 * reference with none fills the SVG it stands in.
 */
const USE = 'width="45" height="45" '

/**
 * Names the symbol holding a piece's drawing in the set a page carries.
 */
export function symbolId(piece: Piece): string {
  return `piece-${white(piece) ? 'w' : 'b'}${pieceKind(piece)}`
}

/**
 * Rewrites each element of a drawing so every fill, stroke, and stroke width it
 * paints takes the value of a custom property where a `use` of the symbol sets
 * one, and the drawing's own value or the one it inherits where none does, since
 * a selector written for the `use` and its ancestors cannot reach the drawing
 * the symbol holds, and drops the drawing's `id`.
 */
function paintable(drawing: string): string {
  return drawing.replaceAll(/<(g|path|circle)\b([^>]*?)(\/?)>/gu, (_, name: string, attrs: string, close: string) => {
    const styled = new Map<string, string>()
    const kept   = [] as string[]
    for (const [, key, value] of attrs.matchAll(/\s([\w-]+)="([^"]*)"/gu)) {
      if (key === 'style') {
        for (const [prop, ...rest] of value!.split(';').map(part => part.split(':'))) {
          if (rest.length > 0) styled.set(prop!.trim(), rest.join(':').trim())
        }
      } else if (PAINT_KEYS.has(key!)) styled.set(key!, value!)
      else if (key !== 'id') kept.push(` ${key}="${value}"`)
    }
    const painted = Object.entries(PAINT).map(([prop, variable]) =>
      `${prop}:var(${variable},${styled.get(prop) ?? 'inherit'})`)
    const others  = [...styled].filter(([prop]) => !PAINT_KEYS.has(prop)).map(([prop, value]) => `${prop}:${value}`)
    return `<${name}${kept.join('')} style="${[...painted, ...others].join(';')}"${close}>`
  })
}

/**
 * The line the set carries ahead of its drawings, so a copy taken from any
 * page keeps the copyright and the notice the faces page sets out in full.
 */
export function noticeLine(notice: string): string {
  return `<!-- The pieces are Colin M.L. Burnett's set, offered under the 3-clause BSD license. `
       + `Copyright (c) Colin M.L. Burnett. Notice: ${notice} -->`
}

/**
 * Writes the symbols of all twelve drawings, each on its 45-unit square, with
 * the copyright line and a link to the notice ahead of them, for a page to carry
 * once so every piece on it takes a `use` of its symbol.
 *
 * Args:
 *   notice : The address of the notice on the faces page.
 */
export function symbolSet(notice: string): string {
  const symbols = (Object.keys(DRAWINGS) as Piece[]).map(piece =>
    `<symbol id="${symbolId(piece)}" viewBox="0 0 45 45">${paintable(DRAWINGS[piece])}</symbol>`)
  return `${noticeLine(notice)}${symbols.join('')}`
}

/**
 * Writes a piece as a reference to its symbol in the set the page carries,
 * with `style` set on it where given to paint over the drawing through `--rf`,
 * `--rs`, and `--rw`.
 */
export function drawn(piece: Piece, style = ''): string {
  return `<use ${USE}href="#${symbolId(piece)}"${style && ` style="${style}"`}/>`
}

/**
 * Writes a piece as a reference to its symbol, a black piece drawn over a
 * second reference of class `halo`, which sets `--rf`, `--rs`, and `--rw` to
 * ring it in the light squares' color so it reads on a dark square.
 */
export function ringed(piece: Piece, halo: string): string {
  return white(piece) ? drawn(piece) : `<use class="${halo}" ${USE}href="#${symbolId(piece)}"/>${drawn(piece)}`
}

/**
 * Wraps a drawing on a piece's 45-unit square in a whole SVG, hidden from a
 * screen reader.
 *
 * Args:
 *   body    : The drawing.
 *   pixels  : The width and the height the SVG declares, or none, leaving its
 *     size to the page it sits in.
 *   viewBox : The part of the square the SVG shows, the whole square unless
 *     told otherwise.
 */
export function svgOf(body: string, pixels?: number, viewBox = '0 0 45 45'): string {
  const size = pixels === undefined ? '' : `width="${pixels}" height="${pixels}" `
  return `<svg xmlns="http://www.w3.org/2000/svg" ${size}viewBox="${viewBox}" aria-hidden="true">`
       + `${body}</svg>`
}

/**
 * Reads whether a piece is White's, named by an uppercase letter.
 */
export function white(piece: Piece): boolean {
  return piece === piece.toUpperCase()
}
