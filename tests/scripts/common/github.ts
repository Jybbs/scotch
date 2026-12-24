import { chmod } from 'node:fs/promises'
import { delimiter, join } from 'node:path'

import { vi } from 'vitest'

import type { Answer, Gh } from '../../../.github/scripts/gh.ts'
import { scratchOf }       from './scratch.ts'

/**
 * The answer of one `gh` call.
 */
export const answer = (code = 0, stdout = '', stderr = ''): Answer => ({ code, stderr, stdout })

/**
 * A `gh` answering every call with `answer(...parts)`.
 */
export const answered =
  (...parts: Parameters<typeof answer>): Gh =>
  () =>
    Promise.resolve(answer(...parts))

/**
 * The answer of a read that found `body`.
 */
export const found = (body: unknown) => answer(0, JSON.stringify(body))

/**
 * The answer of a read GitHub has nothing for.
 */
export const missing = () => answer(1, '', 'gh: Not Found (HTTP 404)')

/**
 * Puts first on `PATH`, for one test, a `gh` that runs the shell `script`.
 */
export const stubbed = async (script: string) => {
  const bin = await scratchOf('gh-')
  await Bun.write(join(bin, 'gh'), `#!/bin/sh\n${script}\n`)
  await chmod(join(bin, 'gh'), 0o755)
  vi.stubEnv('PATH', `${bin}${delimiter}${process.env.PATH}`)
}
