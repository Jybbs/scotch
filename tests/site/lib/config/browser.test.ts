import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'

import { expect, it, vi } from 'vitest'

import { CoverageSession } from '../../../../docs/.vitepress/config/chrome.ts'
import { test } from '../../common/repo.ts'

const url = 'http://localhost:63315/__vitest_test__/?sessionId=canvas'
const endpoint = 'ws://localhost:9222/devtools/browser/example'
const others = [
  { type: 'page', url: 'about:blank' },
  { type: 'page', url: url.replace('canvas', 'old') },
  { type: 'page', url: url.replace('63315', '63316') },
  { type: 'iframe', url }
]

it('connects coverage only to the requested orchestrator and session', async () => {
  const connected = vi.fn<(address: string) => void>()
  class Socket extends EventTarget {
    constructor(address: string) {
      super()
      connected(address)
      queueMicrotask(() => this.dispatchEvent(new Event('open')))
    }

    close() {
      this.dispatchEvent(new Event('close'))
    }
  }
  vi.stubGlobal('WebSocket', Socket)
  const target = { type: 'page', url, webSocketDebuggerUrl: 'ws://localhost:9222/devtools/page/canvas' }
  vi.stubGlobal(
    'fetch',
    vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(Response.json(others))
      .mockResolvedValueOnce(Response.json([...others, target]))
  )
  await expect(CoverageSession.connect(endpoint, url)).rejects.toThrow('No canvas page matches')
  const session = await CoverageSession.connect(endpoint, url)
  session.close()
  expect(connected).toHaveBeenCalledExactlyOnceWith(target.webSocketDebuggerUrl)
})

test.for(['close', 'SIGTERM', 'exit'])('isolates the browser and closes its own session on %s', (end, { repo }) => {
  const cli = repo.write(
    'agent-browser',
    [
      `#!${process.execPath}`,
      "const { appendFileSync } = require('node:fs')",
      "const browser = Object.keys(process.env).filter(key => key.startsWith('AGENT_BROWSER_'))",
      "appendFileSync('calls', JSON.stringify({ args: process.argv.slice(2), browser }) + '\\n')"
    ].join('\n')
  )
  fs.chmodSync(cli, 0o700)
  const provider = new URL('../../../../docs/.vitepress/config/browser.ts', import.meta.url)
  const script = `
    import { canvasBrowser } from '${provider.href}'
    process.once('SIGTERM', () => process.exit(143))
    const provider = canvasBrowser.providerFactory({ browser: { registerCommand() {} } })
    await provider.openPage('canvas', '${url}')
    if (process.argv[2] === 'close') await provider.close()
    if (process.argv[2] === 'SIGTERM') process.kill(process.pid, 'SIGTERM')
  `
  const result = spawnSync(process.execPath, [repo.write('check.mjs', script), end], {
    cwd: repo.root,
    env: {
      AGENT_BROWSER_AUTO_CONNECT: 'true',
      AGENT_BROWSER_CDP: '9222',
      AGENT_BROWSER_CONFIG: 'other.json',
      AGENT_BROWSER_EXECUTABLE_PATH: '/custom/chrome',
      AGENT_BROWSER_PROFILE: 'Default',
      PATH: [repo.root, path.dirname(process.execPath)].join(path.delimiter)
    }
  })
  expect(result.stderr.toString()).toBe('')
  expect(result.status).toBe(end === 'SIGTERM' ? 143 : 0)
  const calls = fs
    .readFileSync(path.join(repo.root, 'calls'), 'utf8')
    .trim()
    .split('\n')
    .map((line) => JSON.parse(line))
  const args = ['--config', expect.stringMatching(/agent-browser\.json$/u), '--session', expect.any(String), '--args', '--mute-audio']
  const browser = ['AGENT_BROWSER_EXECUTABLE_PATH']
  expect(calls).toEqual([
    { args: [...args, 'open', url], browser },
    { args: [...args, 'close'], browser }
  ])
  expect(calls[0].args[3]).toBe(calls[1].args[3])
})
