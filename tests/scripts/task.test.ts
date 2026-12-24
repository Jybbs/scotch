import { join } from 'node:path'

import { $ } from 'bun'
import { describe, expect, it } from 'vitest'

import { ROOT } from './common/root.ts'

describe('repo:release', () => {
  it('passes its arguments to the script, which refuses one it does not take', async () => {
    const task = join(ROOT, '.mise/tasks/repo/release')
    const { exitCode, stdout } = await $`${task} --json --nope`.cwd(ROOT).nothrow().quiet()
    expect(exitCode).toBe(2)
    expect(JSON.parse(stdout.toString())).toMatchObject({ state: 'fail', step: 'arguments', v: 1 })
  })
})
