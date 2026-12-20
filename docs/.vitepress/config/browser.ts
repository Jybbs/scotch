import { type ChildProcess, execFile, execFileSync } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

import { defineBrowserProvider } from '@vitest/browser'

import { CoverageSession } from './chrome.ts'

const execute = promisify(execFile)
const name = 'agent-browser'
const config = fileURLToPath(new URL('./agent-browser.json', import.meta.url))
const signals = ['SIGINT', 'SIGTERM', 'SIGHUP'] as const

function browserSession() {
  const { AGENT_BROWSER_EXECUTABLE_PATH, HOME, PATH, SystemRoot, TEMP, TMPDIR, USERPROFILE } = process.env
  const env = { AGENT_BROWSER_EXECUTABLE_PATH, HOME, PATH, SystemRoot, TEMP, TMPDIR, USERPROFILE }
  const flags = process.platform === 'linux' && process.env.CI ? '--mute-audio,--no-sandbox' : '--mute-audio'
  const args = ['--config', config, '--session', randomUUID(), '--args', flags]
  const run = (...command: string[]) => execute(name, [...args, ...command], { env })
  const opening = new Set<ChildProcess>()

  function cancelOpen() {
    for (const child of opening) child.kill('SIGKILL')
  }

  function detach() {
    process.off('exit', stop)
    for (const signal of signals) process.off(signal, interrupt)
  }

  function stop() {
    cancelOpen()
    execFileSync(name, [...args, 'close'], { env, timeout: 10_000 })
    detach()
  }

  function interrupt(signal: NodeJS.Signals) {
    try {
      stop()
    } finally {
      if (!process.listenerCount(signal)) process.kill(process.pid, signal)
    }
  }

  process.once('exit', stop)
  for (const signal of signals) process.prependOnceListener(signal, interrupt)
  return {
    async close() {
      cancelOpen()
      await run('close')
      detach()
    },
    async open(url: string) {
      const pending = run('open', url)
      opening.add(pending.child)
      try {
        await pending
      } finally {
        opening.delete(pending.child)
      }
    },
    run
  }
}

declare module 'vitest/browser' {
  interface BrowserCommands {
    __vitest_viewport(size: { height: number; width: number }): Promise<void>
  }
}

export const canvasBrowser = defineBrowserProvider({
  name,
  supportedBrowser: ['chrome'],
  providerFactory(project) {
    let session: ReturnType<typeof browserSession> | undefined
    let page: URL | undefined
    let connection: CoverageSession | undefined

    project.browser!.registerCommand('__vitest_viewport', async (_, { height, width }) => {
      await session!.run('set', 'viewport', String(width), String(height))
    })

    return {
      name,
      supportsParallelism: false,
      getCommandsContext: () => ({}),
      async openPage(sessionId, url) {
        const next = new URL(url)
        if (next.searchParams.get('sessionId') !== sessionId) throw new Error('Invalid canvas session URL')
        connection?.close()
        connection = undefined
        page = next
        session ??= browserSession()
        await session.open(url)
      },
      async getCDPSession(sessionId) {
        if (!session || !page || page.searchParams.get('sessionId') !== sessionId) throw new Error('Unknown canvas session')
        if (!connection) {
          const { stdout } = await session.run('get', 'cdp-url')
          connection = await CoverageSession.connect(stdout.trim(), page.href)
        }
        return connection
      },
      async close() {
        connection?.close()
        await session?.close()
        session = undefined
      }
    }
  }
})
