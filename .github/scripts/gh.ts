/**
 * Runs `gh` for every script but `lift.ts`, which runs it through the `Run` it
 * takes. A caller reads the exit status and both streams of a call, or its
 * standard output as text or JSON through `stdoutOf` and `jsonOf` where the
 * call must succeed, each throwing through `outputOf`, which `lift.ts` reads too.
 */
import { $ } from 'bun'

/**
 * The exit status, standard error, and standard output of one command.
 */
export interface Answer {
  code: number
  stderr: string
  stdout: string
}

/**
 * Runs `gh` with `args`, sending `input` on standard input, and returns its
 * answer.
 */
export type Gh = (args: string[], input?: string) => Promise<Answer>

/**
 * The answer a finished Bun shell command gave.
 */
export const answerOf = ({ exitCode, stderr, stdout }: $.ShellOutput): Answer => ({
  code: exitCode,
  stderr: stderr.toString(),
  stdout: stdout.toString()
})

/**
 * Runs `gh` through Bun's shell, buffering both streams and never throwing on
 * a failed call.
 */
export const ghOf: Gh = async (args, input = '') =>
  answerOf(await $`gh ${args} < ${Buffer.from(input)}`.nothrow().quiet())

/**
 * Returns the standard output of the call through `gh` with `args` parsed as
 * JSON, throwing with its standard error where the call fails.
 */
export const jsonOf = async <T>(gh: Gh, args: string[]): Promise<T> => JSON.parse(await stdoutOf(gh, args))

/**
 * Whether `gh` reported a 404 on standard error.
 */
export const notFound = (stderr: string) => stderr.includes('(HTTP 404)')

/**
 * Returns the standard output of the `answer` that `command` gave, throwing
 * with its standard error where it exited nonzero.
 */
export const outputOf = ({ code, stderr, stdout }: Answer, command: string[]) => {
  if (code) throw new Error(`${command.join(' ')} failed with ${stderr.trim()}`)
  return stdout
}

/**
 * Returns the trimmed standard output of the call through `gh` with `args`,
 * throwing with its standard error where the call fails.
 */
export const stdoutOf = async (gh: Gh, args: string[]) => outputOf(await gh(args), ['gh', ...args]).trim()
