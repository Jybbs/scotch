import type { Answer } from '../../../.github/scripts/gh.ts'

/**
 * The answer of one `gh` call.
 */
export const answer = (code = 0, stdout = '', stderr = ''): Answer => ({ code, stderr, stdout })

/**
 * The answer of a read that found `body`.
 */
export const found = (body: unknown) => answer(0, JSON.stringify(body))

/**
 * The answer of a read GitHub has nothing for.
 */
export const missing = () => answer(1, '', 'gh: Not Found (HTTP 404)')
