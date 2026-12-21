import type { InitInput }          from '../games/crate/scotch.js'
import { type Game, loadReader }   from '../games/readers.ts'
import { type Matches, Published } from '../games/store.ts'

/**
 * Where matching a submitted game reads from: the WebAssembly module the reader
 * and the store run in, the origin the store is published at, and the fetch
 * every request goes through.
 */
export interface Sources {
  fetch?  : typeof globalThis.fetch
  module? : InitInput
  origin? : string
}

/**
 * What submitting a game gives: the stored games it shares its longest run
 * with, in the order `scotch match game` ranks them, or the line naming why
 * it makes no match.
 */
export type Submission = { matches: Matches, problem?: undefined }
                       | { matches?: undefined, problem: string }

/**
 * Reads the message an error carries, or the value thrown in its place as text.
 */
function messageOf(error: unknown): string {
  return Error.isError(error) ? error.message : String(error)
}

/**
 * Builds the problem naming `name`, what a text was read from, as unreadable,
 * and why.
 */
export function unreadable(name: string, error: unknown): { problem: string } {
  return { problem: `Cannot read ${name}: ${messageOf(error)}` }
}

/**
 * Matches a game submitted as PGN against the published store, loading the
 * reader and opening the store on the first submission, so the page fetches no
 * store file before a game is submitted.
 */
export class Matcher {
  private published?       : Promise<Published>
  private reader?          : ReturnType<typeof loadReader>
  private readonly sources : Sources

  constructor(sources: Sources = {}) {
    this.sources = sources
  }

  /**
   * Reads the one game `text` carries and matches it, reporting a text
   * holding no game or several, and a game carrying a problem, such as an
   * illegal move or a variant other than standard chess, as `scotch match
   * game` reports them, a text the reader throws on, and a reader or a store
   * it cannot load, which the next submission loads again.
   *
   * Args:
   *   name : What the text was read from, which the line naming a problem
   *     names.
   *   text : The PGN text.
   */
  async submit(name: string, text: string): Promise<Submission> {
    const read = await (this.reader ??= loadReader(
      this.sources.module ?? new URL('../games/crate/scotch_bg.wasm', import.meta.url)
    )).catch((error: unknown) => {
      this.reader = undefined
      return messageOf(error)
    })
    if (typeof read === 'string') return { problem: `Cannot load the reader: ${read}` }
    let games: Game[]
    try {
      games = read(text)
    } catch (error) {
      return unreadable(name, error)
    }
    const [game, ...rest] = games
    if (!game) return { problem: `Found no game in ${name}` }
    if (rest.length > 0) return { problem: `Found several games in ${name}, so paste one game` }
    if (game.errors.length > 0) {
      return { problem: [`Found problems in the game in ${name}:`, ...game.errors].join('\n') }
    }
    this.published ??= Published.open(this.sources.origin, this.sources.fetch)
    const published = this.published
    let store: Published | undefined
    try {
      store = await published
      return { matches: await store.matches(game) }
    } catch (error) {
      // A file can be retired after its head was read. Refresh the manifest
      // on retry without discarding a newer submission's store.
      if (this.published === published) {
        this.published = undefined
        // Let submissions already awaiting this promise enter matches first.
        queueMicrotask(() => store?.release())
      }
      return { problem: `Cannot reach the store: ${messageOf(error)}` }
    }
  }
}
