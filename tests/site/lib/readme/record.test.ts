import fs   from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { encodeTerminal }       from '../../../../docs/.vitepress/lib/readme/record.ts'
import { sessionOf, stepsOf }   from '../../../../docs/.vitepress/lib/readme/terminal.ts'
import { readmeDir }            from '../../../../docs/.vitepress/lib/readme/write.ts'
import { decoded }              from '../../common/gif.ts'

describe('encodeTerminal', () => {
  it('holds each beat for its own delay and matches the narrow dark GIF the README shows', async () => {
    const { gif } = await encodeTerminal(import.meta.url, 'dark', 'narrow')
    expect(decoded(gif).delays).toEqual(stepsOf(sessionOf('narrow')).map(({ hold }) => hold))
    expect(gif.equals(fs.readFileSync(path.join(readmeDir(import.meta.url), 'terminal-narrow-dark.gif')))).toBe(true)
  }, 60_000)
})
