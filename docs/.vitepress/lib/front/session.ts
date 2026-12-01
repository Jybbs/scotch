import { LISTED }     from '../data/files.ts'
import { counted }    from '../data/numbers.ts'
import { STORE }      from '../data/store.ts'
import type { Front } from './example.ts'
import { type Line, printedOf } from './printed.ts'

/**
 * One beat of the session: the command it types into, how many of that
 * command's characters it has typed, and whether the command has printed what
 * it leaves.
 */
export interface Beat {
  done  : boolean
  step  : number
  typed : number
}

/**
 * One command of the session: its verb, what a reader types, the lines it
 * prints, and the figure the readout names beside its unit.
 */
export interface Command {
  command : string
  figure  : string
  out     : readonly Line[]
  unit    : string
  verb    : string
}

/**
 * The characters the session types in one beat.
 */
const TYPED = 3

/**
 * Lists the beats the session plays: each command typed a few characters a
 * beat, then printing what it leaves.
 */
export function beatsOf(commands: readonly Pick<Command, 'command'>[]): Beat[] {
  return commands.flatMap(({ command }, step) => [
    ...Array.from({ length: Math.ceil(command.length / TYPED) + 1 }, (_, beat) =>
      ({ done: false, step, typed: Math.min(beat * TYPED, command.length) })),
    { done: true, step, typed: command.length }
  ])
}

/**
 * Reads whether a printed line opens on `word` once its label is right-aligned.
 */
function starts(word: string): (line: string) => boolean {
  return line => line.trimStart().startsWith(word)
}

/**
 * Lists the three commands a reader runs from a fresh clone, each beside the
 * lines the CLI prints for it: the fetch's files and result, the index's
 * sections and the count it indexed, and the match's stored game ahead of the
 * run the two games share.
 */
export function commandsOf(front: Front): Command[] {
  return [
    {
      ...printedOf('fetch-clone'),
      figure : counted(LISTED.length),
      unit   : 'files',
      verb   : 'Fetch'
    },
    {
      ...printedOf('index-games', starts('indexed')),
      figure : counted(STORE.positions),
      unit   : 'positions',
      verb   : 'Index'
    },
    {
      ...printedOf('match-front', starts('shares')),
      figure : String(front.example.run.length),
      unit   : 'positions shared',
      verb   : 'Match'
    }
  ]
}
