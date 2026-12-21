import init, { type InitInput, read } from './crate/scotch.js'

/**
 * One game a PGN text carries, read and keyed by the WebAssembly build of the
 * crate the command line reads its games through.
 */
export interface Game {
  errors     : string[]
  keys       : bigint[]
  moves      : string[]
  placements : string[]
  sans       : string[]
  tags       : Record<string, string>
}

/**
 * Instantiates the WebAssembly module `source` holds or names, the
 * `scotch_bg.wasm` that `rs:wasm` writes beside the JavaScript wasm-bindgen writes for it, and returns
 * a reader of every game a PGN text carries, each read as python-chess's
 * reader reads it and keyed position by position by its Zobrist hash.
 */
export async function loadReader(source: InitInput): Promise<(text: string) => Game[]> {
  await init({ module_or_path: source })
  return text => mapped(read(text), owned => {
    const values = owned.values
    return {
      errors     : owned.errors,
      keys       : [...owned.keys],
      moves      : owned.moves,
      placements : owned.placements,
      sans       : owned.sans,
      tags       : Object.fromEntries(owned.names.map((name, at) => [name, values[at] ?? '']))
    }
  })
}

/**
 * Releases the entire array wasm-bindgen handed over, even if reading an
 * early item throws before the remaining handles have been visited.
 */
export function mapped<T extends Disposable, U>(items: T[], readItem: (item: T) => U): U[] {
  try {
    return items.map(item => readItem(item))
  } finally {
    for (const item of items) item[Symbol.dispose]()
  }
}
