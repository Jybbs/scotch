import type { Match, Side } from '../viewer/examples.ts'
import { type Piece, Store } from './crate/scotch.js'
import { type Game, mapped } from './readers.ts'

/**
 * Where the store is published: `manifest.json` naming the current file and
 * the bytes its head takes, beside each file under a name hashed from its
 * bytes.
 */
const ORIGIN = 'https://store.scotch.fyi'

/**
 * The tags of each game a game piece holds, in the order of their slots.
 */
type Shelf = readonly Readonly<Record<string, string>>[]

/**
 * The callable shape of `fetch` a caller supplies to read the published store.
 */
export type Fetch = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>

/**
 * The stored games sharing the longest run with a submitted game: the tags of
 * each, the first beside every game tied with it in the order `scotch match
 * game` ranks them, and the match the game at a place among them makes with
 * the submitted game, whose moves are read only once it is asked for.
 */
export interface Matches {
  match: (place: number) => Match
  ties: readonly Pick<Side, 'headers'>[]
}

/**
 * Reads the tags a game piece carries, refusing them unless each of its `count`
 * records is valid, whether or not a match asked for it.
 */
function decoded(bytes: Uint8Array, count: number): Shelf {
  const tags: unknown = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes))
  if (
    !Array.isArray(tags) ||
    tags.length !== count ||
    !tags.every(
      (record: unknown) =>
        record !== null &&
        typeof record === 'object' &&
        !Array.isArray(record) &&
        Object.hasOwn(record, 'Result') &&
        Object.values(record).every((value) => typeof value === 'string')
    )
  )
    throw new Error('Invalid store tags')
  return tags
}

/**
 * Reads the manifest `scotch publish store` writes beside the file it
 * publishes, refusing one that names another file or an unreadable head.
 */
function manifest(value: unknown): { head: number; store: string } {
  if (value && typeof value === 'object' && 'store' in value && 'head' in value) {
    const { head, store } = value
    // Magic, two 64-bit counts and a 32-bit count precede the offset tables.
    if (
      typeof head === 'number' &&
      Number.isSafeInteger(head) &&
      head > 28 &&
      head <= 0xffff_ffff &&
      typeof store === 'string' &&
      /^[a-f0-9]{16}\.bin$/u.test(store)
    )
      return { head, store }
  }
  throw new Error('Invalid store manifest')
}

/**
 * Reads the bytes of `url` from `from` to the one before `to` through a range
 * request, refusing an answer holding other than the range.
 */
async function ranged(fetch: Fetch, from: bigint, to: bigint, url: string): Promise<Uint8Array<ArrayBuffer>> {
  if (from < 0n || from >= to || to - from > 0xffff_ffffn) throw new Error('Invalid store range')
  const answered = await fetch(url, { headers: { Range: `bytes=${from}-${to - 1n}` } })
  if (answered.status !== 206) throw new Error(`The store answered ${answered.status} to a range request`)
  const range = answered.headers.get('Content-Range')
  if (range !== null) {
    const [, first, last, size] = /^bytes (\d+)-(\d+)\/(\d+|\*)$/iu.exec(range) ?? []
    if (!first || !last || !size || BigInt(first) !== from || BigInt(last) !== to - 1n || (size !== '*' && BigInt(size) < to))
      throw new Error('Invalid store Content-Range')
  }
  const bytes = new Uint8Array(await answered.arrayBuffer())
  if (BigInt(bytes.byteLength) !== to - from) throw new Error('Wrong store range length')
  return bytes
}

/**
 * Reads a submitted game as one side of a match.
 */
function sideOf(game: Game): Side {
  return { headers: game.tags, moves: game.sans, placements: game.placements }
}

/**
 * The published store as a match reads it: the file's head, each piece a
 * lookup has reached, and the tags each game piece's block carries.
 */
export class Published {
  private static readonly opening = new WeakMap<Fetch, Map<string, Promise<Published>>>()
  private static readonly results = new FinalizationRegistry<Published>((owner) => owner.release())
  private users = 0
  private readonly fetch: Fetch
  private readonly head: bigint
  private readonly pending = new Map<string, Promise<void>>()
  private readonly shelves = new Map<number, Shelf>()
  private readonly store: Store
  private readonly url: string

  private constructor(fetch: Fetch, head: Uint8Array, url: string) {
    this.fetch = fetch
    this.head = BigInt(head.byteLength)
    this.store = new Store(head)
    this.url = url
  }

  /**
   * Reads the manifest at `origin` and the head of the file it names, the
   * first two requests a match makes. Each caller owns one reference even
   * when two callers share a single opening request.
   */
  static async open(origin = ORIGIN, fetch: Fetch = globalThis.fetch): Promise<Published> {
    const openings = Published.opening.get(fetch) ?? new Map<string, Promise<Published>>()
    Published.opening.set(fetch, openings)
    const current = openings.get(origin) ?? Published.load(origin, fetch).finally(() => openings.delete(origin))
    openings.set(origin, current)
    const published = await current
    published.users += 1
    return published
  }

  /**
   * Finds the stored games sharing the longest run with `game` and reads the
   * tags of each, leaving the ties empty and the match at place `0` holding
   * no stored game where none shares a position with it.
   */
  async matches(game: Game): Promise<Matches> {
    this.users += 1
    try {
      const found = await this.lookup(game)
      // A returned match reads tied games lazily and can outlive the cached store.
      if (found.ties.length > 0) Published.results.register(found.match, this)
      else this.release()
      return found
    } catch (error) {
      this.release()
      throw error
    }
  }

  /**
   * Releases a caller, lookup, or outstanding piece without invalidating other
   * readers.
   */
  release(): void {
    this.users -= 1
    if (this.users === 0) this.store[Symbol.dispose]()
  }

  private static async load(origin: string, fetch: Fetch): Promise<Published> {
    const answered = await fetch(`${origin}/manifest.json`, { cache: 'no-cache' })
    if (!answered.ok) throw new Error(`The store’s manifest answered ${answered.status}`)
    const { head, store } = manifest(await answered.json())
    const url = `${origin}/${store}`
    return new Published(fetch, await ranged(fetch, 0n, BigInt(head), url), url)
  }

  private async lookup(game: Game): Promise<Matches> {
    const submitted = sideOf(game)
    const keys = BigUint64Array.from(game.keys)
    using first = await this.settled(() => this.store.best(keys, 1))
    using more = first.ties > 0 ? await this.settled(() => this.store.best(keys, first.ties + 1)) : undefined
    const best = more ?? first
    const ties = best.ties
    const runs = mapped(best.runs, (run) => {
      const headers = this.shelves.get(run.piece)?.[run.place]
      if (!headers) throw new Error('Missing stored game headers')
      return { headers, slot: run.slot, span: { length: run.length, offset: run.offset, start: run.start } }
    })
    return {
      ties: runs.map(({ headers }) => ({ headers })),

      match: (place: number): Match => {
        const run = runs[place]
        if (!run) return { span: null, stored: null, submitted, ties: 0 }
        using side = this.store.side(run.slot)
        return { span: run.span, stored: { headers: run.headers, moves: side.moves, placements: side.placements }, submitted, ties }
      }
    }
  }

  /**
   * Reads the piece `piece` names out of the file, a key piece as it stands and
   * a game piece out of its block of raw DEFLATE, keeping the tags the block
   * carries beside it.
   */
  private fetched(piece: Piece): Promise<void> {
    const key = `${piece.keys}:${piece.at}`
    const prior = this.pending.get(key)
    if (prior) return prior
    // Promise.all can reject before the other pieces finish loading.
    this.users += 1
    const current = this.load(piece).finally(() => {
      this.pending.delete(key)
      this.release()
    })
    this.pending.set(key, current)
    return current
  }

  private async load({ at, from, keys, records, to }: Piece): Promise<void> {
    if (from < this.head) throw new Error('Store piece overlaps its head')
    const bytes = await ranged(this.fetch, from, to, this.url)
    if (keys) {
      this.store.add(true, at, bytes)
      return
    }
    const inflated = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'))
    const block = new Uint8Array(await new Response(inflated).arrayBuffer())
    if (block.length < 4) throw new Error('Missing game piece length')
    const end = 4 + new DataView(block.buffer).getUint32(0, true)
    if (end <= 4 || end >= block.length) throw new Error('Invalid game piece length')
    const tags = decoded(block.subarray(end), records)
    this.store.add(false, at, block.subarray(4, end))
    this.shelves.set(at, tags)
  }

  /**
   * Returns what `look` returns once every piece it reaches is held, fetching
   * the pieces an answer reached before the store held them and calling it
   * again.
   */
  private async settled<T extends Disposable>(look: () => T): Promise<T> {
    const answer = look()
    let complete = false
    try {
      const wanted = this.store.wanted()
      if (wanted.length === 0) {
        complete = true
        return answer
      }
      await Promise.all(mapped(wanted, (piece) => this.fetched(piece)))
    } finally {
      if (!complete) answer[Symbol.dispose]()
    }
    return this.settled(look)
  }
}
