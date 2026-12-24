import { join } from 'node:path'

import { $ }                        from 'bun'
import { describe, expect, it, vi } from 'vitest'

import { type Gh, answerOf, ghOf, jsonOf, outputOf, stdoutOf } from '../../.github/scripts/gh.ts'
import * as github                                             from './common/github.ts'
import { ROOT }                                                from './common/root.ts'

describe('answerOf', () => {
  it('reads the exit status and both streams of a shell command as text', async () => {
    const output = await $`echo out; echo err 1>&2; exit 3`.nothrow().quiet()
    expect(answerOf(output)).toEqual(github.answer(3, 'out\n', 'err\n'))
  })
})

describe('ghOf', () => {
  it('passes each argument whole and sends the input on standard input', async () => {
    await github.stubbed('printf "%s\\n" "$@"\ncat\nexit 4')
    expect(await ghOf(['api', 'repos/{owner}/{repo} x'], '{"a":1}')).toEqual(github.answer(4, 'api\nrepos/{owner}/{repo} x\n{"a":1}'))
  })

  it('prints nothing of the answer on the streams of the script calling it', async () => {
    await github.stubbed('echo out; echo err 1>&2')
    const script = `import { ghOf } from '${join(ROOT, '.github/scripts/gh.ts')}'; await ghOf(['api'])`
    expect(answerOf(await $`bun -e ${script}`.nothrow().quiet())).toEqual(github.answer())
  })
})

describe('outputOf', () => {
  it('returns the untrimmed standard output of a command that exited 0', () => {
    expect(outputOf(github.answer(0, 'out\n'), ['bun', 'info'])).toBe('out\n')
  })

  it('throws with the command and its standard error where it exits nonzero', () => {
    expect(() => outputOf(github.answer(2, '', 'boom\n'), ['bun', 'info'])).toThrow(/^bun info failed with boom$/u)
  })
})

describe('stdoutOf', () => {
  it('returns the trimmed standard output of a call that succeeded', async () => {
    const gh = vi.fn<Gh>(github.answered(0, 'https://github.com\n'))
    expect(await stdoutOf(gh, ['release', 'view'])).toBe('https://github.com')
    expect(gh).toHaveBeenCalledWith(['release', 'view'])
  })

  it('throws with the call and its standard error where it fails', async () => {
    const read = stdoutOf(github.answered(1, '', 'HTTP 502\n'), ['release', 'view'])
    await expect(read).rejects.toThrow(/^gh release view failed with HTTP 502$/u)
  })
})

describe('jsonOf', () => {
  it('parses the standard output of a call that succeeded', async () => {
    const gh = () => Promise.resolve(github.found([{ headSha: 'a' }]))
    expect(await jsonOf(gh, ['run', 'list'])).toEqual([{ headSha: 'a' }])
  })
})
