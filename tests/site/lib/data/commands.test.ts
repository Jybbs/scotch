import { describe, expect, it } from 'vitest'

import rendered from '../../../../docs/.vitepress/lib/rendered/commands.json' with { type: 'json' }
import disk from '../../../../docs/.vitepress/lib/rendered/disk.json' with { type: 'json' }

import * as commands from '../../../../docs/.vitepress/lib/data/commands.ts'

const GAMES = 'index/games.parquet'
const MANIFEST = 'downloads/manifest.json'

const NAMES = rendered.commands.map(({ noun, verb }) => `${verb} ${noun}`)
const LAYOUT = rendered.files.map((file) => ({
  path: file.path.replace(/^\.cache\/data\//u, ''),
  readers: file.readers.map((reader) => reader.replace(/^scotch /u, '')),
  writer: file.writer.replace(/^scotch /u, '')
}))
const SIZES = disk as Record<string, string>

/**
 * Reads the folder a path of the layout sits in, with its trailing slash.
 */
function folderOf(path: string): string {
  return /^\w+\//u.exec(path)![0]
}

const FOLDERS = [...new Set(LAYOUT.map(({ path }) => folderOf(path)))]

/**
 * Finds the file at `path` in the layout the help's files list.
 */
function fileAt(path: string): (typeof LAYOUT)[number] {
  return LAYOUT.find((file) => file.path === path)!
}

/**
 * Reads what `command` does to the file at `path`, if anything.
 */
function doesTo(command: string, path: string): string | undefined {
  const file = fileAt(path)
  return file.writer === command ? 'writes' : file.readers.includes(command) ? 'reads' : undefined
}

/**
 * Writes the readings beneath the grid for the commands `names`.
 */
function readingsFor(names: string[]): string[][] {
  const edges = names.flatMap((name) => LAYOUT.map((file) => doesTo(name, file.path)))
  const files = LAYOUT.filter((file) => names.some((name) => doesTo(name, file.path)))
  return [
    names.length === 1 ? ['Command', names[0]!] : ['Commands', String(names.length)],
    ['Writes', String(edges.filter((edge) => edge === 'writes').length)],
    ['Reads', String(edges.filter((edge) => edge === 'reads').length)],
    ['Touches', `${files.length} of ${LAYOUT.length}`, 'files']
  ]
}

describe('commands', () => {
  it('reads every command the help lists and every file of the layout, split at its folder', () => {
    expect(commands.COMMANDS.map(({ name }) => name)).toEqual(NAMES)
    expect(NAMES).toEqual([...new Set(NAMES)].toSorted())
    expect(commands.FILES.map(({ path }) => path)).toEqual(LAYOUT.map(({ path }) => path))
    expect(commands.FILES.map(({ folder, name }) => folder + name)).toEqual(LAYOUT.map(({ path }) => path.replace(/^(\w+\/)www\./u, '$1')))
    expect(commands.FOLDERS).toEqual(FOLDERS)
    expect(commands.commandsOf('show').map(({ name }) => name)).toEqual(NAMES.filter((name) => name.startsWith('show ')))
  })

  it.each(FOLDERS)('lists the files of the layout that sit in %s', (folder) => {
    expect(commands.filesOf(folder).map(({ path }) => path)).toEqual(
      LAYOUT.map(({ path }) => path).filter((path) => path.startsWith(folder))
    )
  })

  it.each(NAMES.flatMap((name) => LAYOUT.map(({ path }) => [name, path] as const)))(
    'reads what each command does to each file',
    (name, path) => {
      expect(commands.edgeOf(name, path)).toBe(doesTo(name, path))
    }
  )
})

describe('reaches', () => {
  const row = NAMES.indexOf('fetch games')
  const column = LAYOUT.findIndex((file) => file.path === MANIFEST)

  it.each([
    { aim: null, command: 'fetch games', file: null, reached: false },
    { aim: { square: [row, column] as const }, command: 'fetch games', file: MANIFEST, reached: true },
    { aim: { square: [row, column] as const }, command: 'index games', file: null, reached: false },
    { aim: { command: 'fetch games' }, command: 'fetch games', file: null, reached: true },
    { aim: { command: 'fetch games' }, command: 'fetch games', file: GAMES, reached: false },
    { aim: { command: 'fetch games' }, command: null, file: MANIFEST, reached: true },
    { aim: { command: 'fetch games' }, command: null, file: null, reached: false },
    { aim: { file: GAMES }, command: null, file: GAMES, reached: true },
    { aim: { file: GAMES }, command: 'match game', file: GAMES, reached: true },
    { aim: { file: GAMES }, command: 'match game', file: null, reached: true },
    { aim: { file: GAMES }, command: 'fetch games', file: null, reached: false },
    { aim: { file: GAMES }, command: null, file: null, reached: false }
  ])('reads whether $aim reaches $command and $file', ({ aim, command, file, reached }) => {
    expect(commands.reaches(aim, command, file)).toBe(reached)
  })
})

describe('readingsOf', () => {
  const written = LAYOUT.find((file) => file.writer === 'fetch games')!
  const idle = NAMES.find((name) => !LAYOUT.some((file) => doesTo(name, file.path)))!

  it('reads the readings of every command, then of one verb', () => {
    expect(commands.readingsOf(null, 'all')).toEqual(readingsFor(NAMES))
    expect(commands.readingsOf(null, 'fetch')).toEqual(readingsFor(NAMES.filter((name) => name.startsWith('fetch '))))
  })

  it('reads the readings of a command that touches no file', () => {
    expect(commands.readingsOf({ command: idle }, 'all')).toEqual(readingsFor([idle]))
  })

  it('reads who writes a file, how many read it, and the size of its folder', () => {
    const file = fileAt(GAMES)
    expect(commands.readingsOf({ file: GAMES }, 'all')).toEqual([
      ['File', GAMES.replace(/^\w+\//u, '')],
      ['Written by', file.writer],
      ['Read by', String(file.readers.length), 'commands'],
      ['Folder', SIZES[folderOf(GAMES)]]
    ])
  })

  it('reads what a command does to a file and the size of its folder', () => {
    const column = LAYOUT.indexOf(written)
    expect(commands.readingsOf({ square: [NAMES.indexOf(idle), column] }, 'all')).toEqual([
      ['Command', idle],
      ['File', written.path.replace(/^\w+\/(www\.)?/u, '')],
      ['Does', 'Neither'],
      ['Folder', SIZES[folderOf(written.path)]]
    ])
  })
})
