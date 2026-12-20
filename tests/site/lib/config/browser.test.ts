import { fork } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import path from 'node:path'
import { text } from 'node:stream/consumers'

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

function browserCli(interrupt: boolean) {
  return `#!${process.execPath}
    const { appendFileSync } = require('node:fs')
    const browser = Object.keys(process.env).filter(key => key.startsWith('AGENT_BROWSER_'))
    const args = process.argv.slice(2)
    appendFileSync('calls', JSON.stringify({ args, browser }) + '\\n')
    if (${interrupt} && args.includes('open')) {
      // Keep open pending until canceled or the provider exits and closes stdin.
      process.stdin.resume()
      process.kill(process.ppid, 'SIGTERM')
    }
  `
}

const provider = new URL('../../../../docs/.vitepress/config/browser.ts', import.meta.url)
const script = `
  import assert from 'node:assert/strict'
  import { canvasBrowser } from '${provider.href}'
  const provider = canvasBrowser.providerFactory({ browser: { registerCommand() {} } })
  const end = process.argv[2]
  process.once('SIGTERM', () => {
    process.exitCode = 143
    process.channel.unref()
  })
  const opening = provider.openPage('canvas', '${url}')
  if (end === 'SIGTERM during open') await assert.rejects(opening, { signal: 'SIGKILL' })
  else await opening
  if (end === 'close') await provider.close()
  if (end === 'SIGTERM') {
    process.channel.ref()
    process.send('ready')
  }
`

const endings = ['close', 'SIGTERM', 'SIGTERM during open', 'exit']

test.for(endings)('isolates the browser and closes its own session on %s', async (end, { repo, onTestFinished }) => {
  fs.chmodSync(repo.write('agent-browser', browserCli(end === 'SIGTERM during open')), 0o700)
  const child = fork(repo.write('check.mjs', script), [end], {
    cwd: repo.root,
    execArgv: [],
    silent: true,
    env: {
      AGENT_BROWSER_AUTO_CONNECT: 'true',
      AGENT_BROWSER_CDP: '9222',
      AGENT_BROWSER_CONFIG: 'other.json',
      AGENT_BROWSER_EXECUTABLE_PATH: '/custom/chrome',
      AGENT_BROWSER_PROFILE: 'Default',
      PATH: [repo.root, path.dirname(process.execPath)].join(path.delimiter)
    }
  })
  onTestFinished(() => {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL')
  })
  child.once('message', (message) => {
    if (message === 'ready') child.kill('SIGTERM')
  })
  const [[status], stderr] = await Promise.all([once(child, 'exit'), text(child.stderr!)])
  expect(stderr).toBe('')
  expect(status).toBe(end.startsWith('SIGTERM') ? 143 : 0)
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
