import { execFile } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { promisify } from 'node:util'

import { defineBrowserProvider } from '@vitest/browser'

import { CoverageSession } from './chrome.ts'

const execute = promisify(execFile)
const name = 'agent-browser'

declare module 'vitest/browser' {
  interface BrowserCommands {
    __vitest_viewport(size: { height: number; width: number }): Promise<void>
  }
}

export const canvasBrowser = defineBrowserProvider({
  name,
  supportedBrowser: ['chrome'],
  providerFactory(project) {
    const session = randomUUID()
    const run = (...args: string[]) => execute(name, ['--session', session, ...args])
    let connection: CoverageSession | undefined
    let started = false

    project.browser!.registerCommand('__vitest_viewport', async (_, { height, width }) => {
      await run('set', 'viewport', String(width), String(height))
    })

    return {
      name,
      supportsParallelism: false,
      getCommandsContext: () => ({}),
      async openPage(_, url) {
        started = true
        await run('--args', '--mute-audio', 'open', url)
      },
      async getCDPSession() {
        if (!connection) {
          const { stdout } = await run('get', 'cdp-url')
          connection = await CoverageSession.connect(stdout.trim())
        }
        return connection
      },
      async close() {
        connection?.close()
        if (started) await run('close')
      }
    }
  }
})
