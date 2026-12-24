import { readFile, symlink } from 'node:fs/promises'
import { delimiter, join } from 'node:path'

import { $ } from 'bun'
import { describe, expect, it } from 'vitest'

import { ROOT } from './common/root.ts'
import { scratchOf } from './common/scratch.ts'

const TASK = join(ROOT, '.mise/tasks/repo/release')

/**
 * Runs the task at a pseudo-terminal, from a scratch checkout of one commit
 * with the stand-in `gh` first on `PATH`, typing the reply `replies` holds for
 * a question once it is printed, and returns the exit status, what was printed,
 * and each call `gh` took.
 */
const atTerminal = async (replies: Map<string, string>) => {
  const checkout = await scratchOf('release-task-')
  await symlink(join(ROOT, '.github'), join(checkout, '.github'))
  await $`git init --quiet`.cwd(checkout).quiet()
  await $`git -c user.name=Releaser -c user.email=releaser@example.com commit --allow-empty --no-gpg-sign -m seed`
    .cwd(checkout)
    .quiet()
  const log = join(checkout, 'calls.log')
  const path = [join(import.meta.dirname, 'fixtures'), process.env.PATH].join(delimiter)
  const decoder = new TextDecoder()
  let printed = ''
  const child = Bun.spawn([TASK], {
    cwd: checkout,
    env: { ...process.env, GH_CALLS: log, PATH: path },
    terminal: {
      data: (terminal, bytes) => {
        printed += decoder.decode(bytes, { stream: true })
        for (const [question, reply] of replies) {
          if (!printed.includes(question)) continue
          replies.delete(question)
          terminal.write(reply)
        }
      }
    }
  })
  const exitCode = await child.exited
  child.terminal!.close()
  return { calls: (await readFile(log, 'utf8')).trim().split('\n'), exitCode, printed }
}

describe('repo:release', () => {
  it('passes its arguments to the script, which refuses one it does not take', async () => {
    const { exitCode, stdout } = await $`${TASK} --json --nope`.cwd(ROOT).nothrow().quiet()
    expect(exitCode).toBe(2)
    expect(JSON.parse(stdout.toString())).toMatchObject({ state: 'fail', step: 'arguments', v: 1 })
  })

  it('asks at a terminal for the next version and the notes, and sends no write on a no', async () => {
    const replies = new Map([
      ['What will the next version be?', '\r'],
      ['Approve these notes? [y/N]', 'n\r']
    ])
    const { calls, exitCode, printed } = await atTerminal(replies)
    expect(printed).toContain('What will the next version be?')
    expect(printed).toContain('Approve these notes? [y/N]')
    expect(exitCode).toBe(11)
    expect(calls.filter((call) => !/^(api (?!.*--method)|run list )/u.test(call))).toEqual([])
  })
})
