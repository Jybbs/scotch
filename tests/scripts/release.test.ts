import { existsSync } from 'node:fs'
import { writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { PassThrough } from 'node:stream'

import { type Mock, describe, expect, it, vi } from 'vitest'

import { type Answer, type Gh, outputOf } from '../../.github/scripts/gh.ts'
import { PROJECT } from '../../.github/scripts/release-project.ts'
import * as release from '../../.github/scripts/release.ts'
import * as github from './common/github.ts'
import { ROOT } from './common/root.ts'
import { scratchOf } from './common/scratch.ts'

const API = 'repos/{owner}/{repo}'
const HEAD = 'a'.repeat(40)
const MOVED = 'b'.repeat(40)
const PATCHED = `api --method PATCH ${API}`
const CLOSED = `${PATCHED}/milestones/2 -f state=closed`
const pressOf = (tag: string) => `release edit ${tag} --draft=false --target ${HEAD} --notes-file -`
const PUBLISHED = pressOf('0.2.0')

const runOf = (workflowName: string, conclusion = 'success', status = 'completed') => ({
  conclusion,
  databaseId: 7,
  status,
  url: `https://github.com/runs/${workflowName}`,
  workflowName
})

const draftOf = (tag_name = '0.2.0') => ({
  body: 'Notes',
  draft: true,
  html_url: `https://github.com/releases/${tag_name}`,
  tag_name,
  target_commitish: 'main'
})

const passedCi = () => [runOf('Warm'), runOf('Deploy')]

const BRANCH = '12/number-next-release'
const BUMPED = 'c'.repeat(40)
const ISSUE_URL = 'https://github.com/issues/12'
const PULL_URL = 'https://github.com/pull/13'
const POSTED = `api --method POST ${API}`
const MERGE = `pr merge 13 --auto --squash --match-head-commit ${BUMPED}`
const BUMP_WRITES = ['POST issues', 'mise run bump 0.2.1', `push ${BRANCH}`, 'POST pulls', 'PATCH issues/13', MERGE]

const issueOf = (state = 'open') => ({ html_url: ISSUE_URL, number: 12, state, title: 'Number the next release `0.2.1`' })

const pullOf = (overrides: object = {}) => ({
  assignees: [] as { login: string }[],
  auto_merge: null as object | null,
  draft: false,
  html_url: PULL_URL,
  labels: [] as { name: string }[],
  merged_at: null as string | null,
  milestone: null as { number: number } | null,
  number: 13,
  state: 'open',
  ...overrides
})

/**
 * The text of `pyproject.toml` naming `version`.
 */
const manifestOf = (version?: string) => `[project]\nversion = "${version}"\n`

/**
 * The read of `pyproject.toml` at `ref`.
 */
const manifestRead = (ref: string) => `api -H Accept: application/vnd.github.raw+json ${API}/contents/pyproject.toml?ref=${ref}`

/**
 * What GitHub and the checkout hold, ready to release 0.2.0 at `HEAD`, beside
 * every write a run sends.
 */
const worldOf = () => ({
  alertReads: 0,
  alerts: [] as object[],
  autoMerges: true,
  branch: undefined as { behind: number; sha: string; version: string; beside?: string } | undefined,
  broken: '',
  bumps: true,
  git: [] as string[],
  passes: false,
  arms: true,
  templated: true,
  issues: [] as ReturnType<typeof issueOf>[],
  pulls: [] as ReturnType<typeof pullOf>[],
  sent: [] as Record<string, unknown>[],
  tree: { changed: false, version: '' },
  ci: passedCi(),
  dirty: '',
  drafting: [runOf('Draft')],
  drift: [] as string[],
  folders: [] as string[],
  failure: github.answer(1, '', 'gh: Bad Gateway (HTTP 502)'),
  head: HEAD,
  items: [] as { number: number; title: string }[],
  lands: true,
  local: HEAD,
  milestones: [{ number: 2, state: 'open', title: '0.2' }],
  project: {} as Partial<release.Project>,
  push: true,
  recheck: undefined as (() => void) | undefined,
  releases: [draftOf()],
  tags: {} as Record<string, { sha: string; type: string }>,
  version: '0.2.0',
  watches: 0,
  writes: [] as string[]
})

type World = ReturnType<typeof worldOf>

const commitOf = (message: string, ...parents: object[]) => ({ commit: { message }, parents })

/**
 * Answers each `gh` call that numbers the next release from `world`, applying
 * each write to it, and returns nothing for any other call.
 */
const bumpAnswer = (world: World, line: string, input?: string) => {
  const send = (write: string, apply: (body: Record<string, unknown>) => unknown) => {
    const body = JSON.parse(input!)
    world.writes.push(write)
    world.sent.push(body)
    return github.found(apply(body))
  }
  if (line === manifestRead(BUMPED)) return github.answer(0, manifestOf(world.branch?.version))
  if (line === 'api user --jq .login') return github.answer(0, 'releaser\n')
  if (line === `${POSTED}/issues --input -`) {
    return send('POST issues', () => world.issues[world.issues.push(issueOf()) - 1])
  }
  if (line === `${POSTED}/pulls --input -`) {
    return send('POST pulls', () => world.pulls[world.pulls.push(pullOf()) - 1])
  }
  if (line === `${PATCHED}/issues/13 --input -`) {
    return send('PATCH issues/13', (body) =>
      Object.assign(world.pulls[0]!, {
        assignees: [{ login: 'releaser' }],
        labels: [{ name: '🗜️ build' }],
        milestone: body.milestone ? { number: body.milestone } : null
      })
    )
  }
  if (line === `api ${API}/git/ref/heads/${BRANCH}`) {
    return world.branch ? github.found({ object: { sha: world.branch.sha } }) : github.missing()
  }
  if (line === `api ${API}/compare/main...${BRANCH}`) {
    const { behind, beside } = world.branch!
    const commits = [
      commitOf(PROJECT.bump.commit('0.2.1'), {}),
      commitOf("Merge branch 'main'", {}, {}),
      ...(beside ? [commitOf(beside, {})] : [])
    ]
    return github.found({ behind_by: behind, commits })
  }
  if (line === `api ${API} --jq .allow_auto_merge`) return github.answer(0, `${world.autoMerges}\n`)
  if (line === MERGE) {
    if (!world.autoMerges) {
      return github.answer(1, '', 'GraphQL: Auto merge is not allowed for this repository')
    }
    world.writes.push(line)
    const armed = world.arms ? { auto_merge: {} } : {}
    Object.assign(world.pulls[0]!, world.passes ? { merged_at: '2026-01-01T00:00:00Z' } : armed)
    return github.answer()
  }
}

/**
 * Answers each read a release makes from `world`, and returns nothing for any
 * other call.
 */
const readAnswer = (world: World, line: string) => {
  const listed = `api --paginate --slurp ${API}`
  const reads: Record<string, () => unknown> = {
    [`${listed}/releases`]: () => [world.releases],
    [`${listed}/milestones?state=all`]: () => [world.milestones],
    [`${listed}/dependabot/alerts?state=open`]: () => [world.alerts],
    [`${listed}/issues?milestone=2&state=open`]: () => [world.items],
    [`${listed}/issues?state=all`]: () => [world.issues],
    [`${listed}/pulls?state=all&head={owner}:${BRANCH}`]: () => [world.pulls],
    [`api ${API}/pulls/13`]: () => world.pulls[0]
  }
  if (line === manifestRead(world.head)) return github.answer(0, manifestOf(world.version))
  if (line === `${listed}/dependabot/alerts?state=open` && ++world.alertReads === 2) world.recheck?.()
  if (reads[line]) return github.found(reads[line]())
  if (line === `api ${API}/commits/main --jq .sha`) return github.answer(0, `${world.head}\n`)
  if (line === `api ${API} --jq .permissions.push`) return github.answer(0, `${world.push}\n`)
  if (line.startsWith(`api ${API}/git/ref/tags/`)) {
    const tag = world.tags[line.split('/').at(-1)!]
    return tag ? github.found({ object: tag }) : github.missing()
  }
  if (line === `api ${API}/git/tags/annotated`) return github.found({ object: { sha: HEAD } })
  if (line.startsWith(`run list --commit ${world.head} --limit 100 --json `)) {
    return github.found(line.endsWith('--workflow draft.yml') ? world.drafting : [...world.drafting, ...world.ci])
  }
}

/**
 * Answers each watch and write that releases the draft of `world`, applying
 * each to it, and returns nothing for any other call.
 */
const releaseAnswer = (world: World, line: string, input?: string) => {
  if (line === 'run watch 7 --exit-status') {
    world.watches += 1
    world.ci = passedCi()
    return github.answer()
  }
  const tag = world.releases[0]?.tag_name ?? ''
  if (line === pressOf(tag)) {
    world.writes.push(line)
    Object.assign(world.releases[0]!, { body: input, draft: false, target_commitish: HEAD })
    if (world.lands) world.tags[tag] = { sha: HEAD, type: 'commit' }
    return github.answer()
  }
  if (line === CLOSED) {
    world.writes.push(line)
    world.milestones[0]!.state = 'closed'
    return github.found({})
  }
  if (line.startsWith(`${PATCHED}/issues/`)) {
    world.writes.push(line)
    world.items.shift()
    return github.found({})
  }
}

/**
 * Answers each `gh` call a release makes from `world`, applying each write to
 * it, and throws on any other call.
 */
const ghAnswer = (world: World, line: string, input?: string) => {
  if (world.broken && line.includes(world.broken)) return world.failure
  const answered = bumpAnswer(world, line, input) ?? readAnswer(world, line) ?? releaseAnswer(world, line, input)
  if (!answered) throw new Error(`No stand-in for gh ${line}`)
  return answered
}

const ghOf =
  (world: World): Gh =>
  (args, input) =>
    Promise.resolve(ghAnswer(world, args.join(' '), input))

const projectOf = (world: World): release.Project => ({
  ...PROJECT,
  checks: [{ pass: 'GitHub matches.', problems: () => Promise.resolve(world.drift), step: 'settings' }],
  ...world.project
})

/**
 * Steps confirming a release, each answering what `verdicts` holds for it when
 * it is asked.
 */
const confirmsOf = (verdicts: Record<string, release.Verdict>): release.Confirmation[] =>
  Object.keys(verdicts).map((step) => ({ pass: `${step} holds.`, step, verdict: () => Promise.resolve(verdicts[step]!) }))

/**
 * Answers each `git` call of a release, in the checkout or the temporary one
 * `-C` names, pushing what the temporary one holds to the branch of `world`.
 */
const gitAnswer = (world: World, args: string[]) => {
  const inside = args[0] === '-C'
  const [command, ...rest] = inside ? args.slice(2) : args
  const line = [command, ...rest].join(' ')
  world.git.push(line)
  if (world.broken && `git ${line}`.includes(world.broken)) return world.failure
  if (command === 'show') return github.answer(0, manifestOf(world.tree.version))
  if (command === 'status') {
    return github.answer(0, inside ? (world.tree.changed ? ' M pyproject.toml\n' : '') : world.dirty)
  }
  if (command === 'rev-parse') {
    const sha = inside ? BUMPED : rest[0] === 'HEAD' ? world.local : MOVED
    return github.answer(0, `${sha}\n`)
  }
  if (command === 'worktree' && rest[0] === 'add') {
    world.tree = { changed: false, version: world.branch?.version ?? world.version }
  }
  if (command === 'merge') world.writes.push('merge main')
  if (command === 'push') {
    world.writes.push(`push ${BRANCH}`)
    world.branch = { behind: 0, sha: BUMPED, version: world.tree.version }
  }
  return github.answer()
}

const gitOf =
  (world: World): Gh =>
  (args) =>
    Promise.resolve(gitAnswer(world, args))

const shellAnswer = (world: World, command: string[]) => {
  const line = command.join(' ')
  if (world.broken && line.includes(world.broken)) return world.failure
  world.writes.push(line)
  if (world.bumps) world.tree = { changed: true, version: command.at(-1)! }
  return github.answer()
}

const shellOf =
  (world: World): release.Shell =>
  (command, folder) => {
    world.folders.push(folder)
    return Promise.resolve(shellAnswer(world, command))
  }

/**
 * Runs one release against `world` with `args`, returning its exit code and
 * each line it wrote.
 */
const run = async (world: World, args: string[] = [], confirm?: release.Confirm, json = true, ask?: release.Ask) => {
  const written: string[] = []
  world.alertReads = 0
  const root = await scratchOf('release-')
  const { template } = projectOf(world).bump
  if (world.templated) await Bun.write(join(root, template), Bun.file(join(ROOT, PROJECT.bump.template)))
  const code = await release.release(
    json ? ['--json', ...args] : args,
    ghOf(world),
    gitOf(world),
    (text) => written.push(text),
    projectOf(world),
    root,
    confirm,
    { ask, shell: shellOf(world) }
  )
  const lines: release.Line[] = json ? written.map((text) => JSON.parse(text)) : []
  return { code, last: lines.at(-1)!, lines, written }
}

/**
 * Returns `args` with the approval of the notes `world` shows under them, and
 * of publishing at `HEAD`.
 */
const approvalOf = async (world: World, args: string[] = []) => {
  const { lines } = await run(world, args)
  const asked = lines.find((line) => line.state === 'ask')
  return [...args, ...(asked?.approval ?? []), '--publish', HEAD]
}

const released = async (world: World, args: string[] = []) => run(world, await approvalOf(world, args))

/**
 * Publishes the draft of `world` as a person would by hand, at `sha`.
 */
const publishByHand = (world: World, sha = HEAD) => {
  world.releases[0]!.draft = false
  world.tags[world.releases[0]!.tag_name] = { sha, type: 'commit' }
}

const held = (lines: release.Line[]) => lines.filter((line) => line.state === 'block' || line.state === 'wait').map((line) => line.step)

const isWhole = ({ say, stage, state, step, v }: release.Line) => Boolean(say && stage && state && step) && v === 1

const no = () => Promise.resolve(false)

const yes = () => Promise.resolve(true)

/**
 * A confirmation that queues a CI run as publishing is approved.
 */
const queueingOf =
  (world: World): release.Confirm =>
  (question) => {
    if (question.startsWith('Publish')) world.ci = [runOf('Warm', '', 'queued')]
    return yes()
  }

/**
 * A read of the releases that calls `then` once the newest is published.
 */
const onceOut =
  (then: () => void): release.Project['releases'] =>
  async (gh) => {
    const listed = await PROJECT.releases(gh)
    if (!listed[0]!.draft) then()
    return listed
  }

/**
 * Adds one item to the milestone of `world` while it holds one alone.
 */
const joinOneItem = (world: World) => {
  if (world.items.length === 1) world.items.push({ number: 6, title: 'Later' })
}

const NEXT = ['--next', '0.2.1']

const writesOf = (world: World) => world.writes.filter((write) => write !== PUBLISHED && write !== CLOSED)

const said = (lines: release.Line[]) =>
  lines.filter((line) => line.stage === 'rollover' && line.step !== 'milestone').map((line) => line.say)

/**
 * Matches the `git` line that adds a temporary checkout at `from`.
 */
const addedAt = (from: string) => expect.stringMatching(`^worktree add --detach \\S+/tree ${from}$`)

it('publishes, closes the milestone, and writes nothing on a rerun', async () => {
  const world = worldOf()
  const { code, last, lines } = await released(world)
  expect([code, last.exit, last.stage]).toEqual([0, 0, 'done'])
  expect([...new Set(lines.map((line) => line.stage))]).toEqual(['init', ...release.STAGES, 'done'])
  expect(lines.filter((line) => !isWhole(line))).toEqual([])
  expect(lines.slice(0, -1).filter((line) => line.exit !== undefined)).toEqual([])
  expect((await run(world)).code).toBe(0)
  expect([world.writes, world.releases[0]!.body]).toEqual([[PUBLISHED, CLOSED], 'Notes'])
})

it.each<[string, (world: World) => void, number, string[]]>([
  ['no draft exists', (world) => (world.releases = []), 10, ['draft', 'checks']],
  ['two drafts carry the version', (world) => world.releases.push(draftOf()), 10, ['draft', 'checks']],
  ['the tag exists elsewhere', (world) => (world.tags['0.2.0'] = { sha: MOVED, type: 'commit' }), 10, ['version', 'checks']],
  ['CI was cancelled', (world) => (world.ci = [runOf('Warm', 'cancelled')]), 10, ['ci', 'checks']],
  ['the draft names another version', (world) => (world.releases = [draftOf('0.3.0')]), 10, ['draft', 'version', 'checks']],
  ['the checkout is behind', (world) => (world.local = MOVED), 10, ['checkout', 'checks']],
  ['the checkout holds changes', (world) => (world.dirty = ' M a.ts\n'), 10, ['checkout', 'checks']],
  ['CI failed', (world) => (world.ci = [runOf('Warm', 'failure')]), 10, ['ci', 'checks']],
  ['the draft workflow failed', (world) => (world.drafting = [runOf('Draft', 'failure')]), 10, ['draft-workflow', 'checks']],
  ['the draft workflow has not run', (world) => (world.drafting = []), 75, ['draft-workflow', 'checks']],
  ['an alert is open', (world) => (world.alerts = [{}]), 10, ['alerts', 'checks']],
  ['a setting drifted', (world) => (world.drift = ['a differs']), 10, ['settings', 'checks']],
  ['the milestone holds an item', (world) => (world.items = [{ number: 5, title: 'Left' }]), 10, ['milestone', 'checks']]
])('stops where %s and releases on a rerun once it clears', async (_, change, exit, steps) => {
  const world = worldOf()
  change(world)
  const { code, lines } = await run(world)
  expect([code, held(lines), world.writes]).toEqual([exit, steps, []])
  Object.assign(world, worldOf())
  expect((await released(world)).code).toBe(0)
})

it('waits on pending CI, and watches it unless --no-wait is passed', async () => {
  const world = worldOf()
  world.ci = [runOf('Deploy', '', 'in_progress')]
  expect((await run(world, ['--no-wait'])).code).toBe(75)
  const { code, lines } = await run(world)
  expect([code, held(lines)]).toEqual([11, ['ci']])
})

it.each<[string, ReturnType<typeof passedCi>, string[], string[]]>([
  ['passed', passedCi(), [], ['Warm and Deploy passed on aaaaaaa.']],
  [
    'are pending',
    [runOf('Warm', '', 'queued'), runOf('Deploy', '', 'queued')],
    ['--no-wait'],
    ['Warm and Deploy have not finished on aaaaaaa.']
  ],
  ['are watched', [runOf('Deploy', '', 'queued')], [], ['Waiting for Deploy on aaaaaaa.', 'Warm and Deploy passed on aaaaaaa.']],
  ['are absent', [], [], ['No other workflow ran on aaaaaaa.']]
])('reports CI where the other workflows %s', async (_, ci, args, says) => {
  const world = worldOf()
  world.ci = ci
  const { lines } = await run(world, args)
  expect(lines.filter((line) => line.step === 'ci').map((line) => line.say)).toEqual(says)
})

it('watches a run that queues after approval, then publishes once it passes', async () => {
  const world = worldOf()
  const { code, written } = await run(world, [], queueingOf(world), false)
  const after = written.slice(written.indexOf('Waiting for Warm on aaaaaaa.'))
  expect([code, after]).toEqual([0, expect.arrayContaining(['Warm and Deploy passed on aaaaaaa.'])])
})

it('asks for the notes and then for the press, publishing on neither alone', async () => {
  const world = worldOf()
  const first = await run(world, ['--publish', HEAD])
  expect([first.code, first.last.stage, first.last.show?.[0]?.markdown]).toEqual([11, 'review', 'Notes'])
  expect((await run(world, ['--approve-notes', 'yes', '--publish', HEAD])).last.stage).toBe('review')
  const { code, last } = await run(world, first.last.approval)
  expect([code, last.stage, last.approval]).toEqual([11, 'publish', ['--publish', HEAD]])
  expect(world.writes).toEqual([])
})

it('publishes nothing for an environment variable naming a press', async () => {
  const world = worldOf()
  const approval = (await run(world)).last.approval!
  vi.stubEnv('usage_approve_notes', approval[1])
  for (const name of ['usage_publish', 'PUBLISH']) vi.stubEnv(name, HEAD)
  const runs = [await run(world), await run(world, approval)]
  expect([runs.map(({ last }) => last.stage), world.writes]).toEqual([['review', 'publish'], []])
})

it.each<[string, (world: World) => void, number, string]>([
  ['main moves', (world) => (world.head = MOVED), 12, 'press'],
  ['the notes change', (world) => (world.releases[0]!.body = 'Other'), 11, 'notes'],
  ['an alert opens', (world) => (world.alerts = [{}]), 10, 'checks']
])('publishes nothing where %s after approval', async (_, change, exit, step) => {
  const world = worldOf()
  const args = await approvalOf(world)
  world.recheck = () => change(world)
  const { code, last } = await run(world, args)
  expect([code, last.step, world.writes]).toEqual([exit, step, []])
})

it('exits 12 where --publish names another commit', async () => {
  const world = worldOf()
  expect([(await run(world, ['--publish', MOVED])).code, world.writes]).toEqual([12, []])
})

it('waits for the tag and then rolls over without publishing again', async () => {
  const world = worldOf()
  world.lands = false
  const first = await released(world)
  expect([first.code, first.last.stage, first.last.step]).toEqual([75, 'confirm', 'tag'])
  const finishing = `mise release --publish ${HEAD} --next <version>`
  expect(first.last.say).toContain(`still owed: finish with ${finishing}.`)
  world.head = MOVED
  expect((await run(world, ['--publish', HEAD])).code).toBe(75)
  world.tags['0.2.0'] = { sha: 'annotated', type: 'tag' }
  expect((await run(world, ['--publish', HEAD])).code).toBe(0)
  expect(world.writes).toEqual([PUBLISHED, CLOSED])
})

it('fails where closing the milestone fails and closes it on a rerun', async () => {
  const world = worldOf()
  const args = await approvalOf(world)
  world.broken = 'state=closed'
  const failed = await run(world, args)
  expect([failed.code, failed.last.stage, failed.last.state]).toEqual([13, 'rollover', 'fail'])
  expect(failed.last.say).toContain(`gh ${CLOSED} exited with status 1: gh: Bad Gateway`)
  expect(failed.last.say).toContain(`later steps are owed`)
  expect(failed.last.say).toContain(`Finish them with mise release --publish ${HEAD} --next <version>.`)
  world.broken = ''
  expect([(await run(world, ['--publish', HEAD])).code, world.writes]).toEqual([0, [PUBLISHED, CLOSED]])
})

it.each<[string, string[], World['items']]>([
  ['state=closed', [], []],
  [
    '/issues/6 ',
    ['--defer-open'],
    [
      { number: 5, title: 'Left' },
      { number: 6, title: 'Later' }
    ]
  ],
  ['milestones?state=all', NEXT, []]
])('names a command that finishes after %j fails once published', async (broken, flags, items) => {
  const world = worldOf()
  world.items = [...items]
  const args = await approvalOf(world, flags)
  world.project = { releases: onceOut(() => (world.broken ||= broken)) }
  const { code, last } = await run(world, args)
  expect([code, last.say.includes('later steps are owed')]).toEqual([13, true])
  Object.assign(world, { broken: '', project: {} })
  const named = /mise release (.+)\.$/u.exec(last.say)![1]!.replace('<version>', '0.2.1').split(' ')
  expect([(await run(world, named)).code, world.items, world.milestones[0]!.state]).toEqual([0, [], 'closed'])
  expect(world.pulls.map((pull) => pull.html_url)).toEqual([PULL_URL])
})

it('names no --next where the release branch already names another version', async () => {
  const world = worldOf()
  publishByHand(world, MOVED)
  Object.assign(world, { broken: 'state=closed', version: '0.3.0' })
  const { last } = await run(world, ['--publish', MOVED])
  expect(last.say).toMatch(new RegExp(`Finish them with mise release --publish ${MOVED}\\.$`, 'u'))
})

it('reports the release as out where reading it back fails', async () => {
  const world = worldOf()
  world.project = {
    releases: onceOut(() => {
      throw new Error('Bad Gateway')
    })
  }
  const { code, last } = await released(world)
  expect([code, last.say]).toEqual([
    13,
    `0.2.0 is released, and later steps are owed: Bad Gateway. Finish them with mise release --publish ${HEAD} --next <version>.`
  ])
})

it.each<[string, string, string]>([
  ['release edit', 'publish', 'press'],
  ['/issues/5 ', 'rollover', 'deferred'],
  ['state=closed', 'rollover', 'milestone']
])('reports a failed %j call under the line it was running', async (broken, stage, step) => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  const args = await approvalOf(world, ['--defer-open'])
  world.broken = broken
  const { lines } = await run(world, args)
  expect(lines.slice(-2).map((line) => [line.stage, line.step, line.state])).toEqual([
    [stage, step, 'run'],
    [stage, step, 'fail']
  ])
})

it.each(['0.1.0', '0.2.0-rc.1', 'dataset-7'])('publishes beside the release %s at the commit being released', async (tag) => {
  const world = worldOf()
  world.releases.push({ ...draftOf(tag), draft: false, target_commitish: HEAD })
  world.tags[tag] = { sha: HEAD, type: 'commit' }
  const { code } = await released(world)
  expect([code, world.writes]).toEqual([0, [PUBLISHED, CLOSED]])
})

it('passes over a tag naming no version at an approved commit main has moved past', async () => {
  const world = worldOf()
  world.releases.push({ ...draftOf('dataset-7'), draft: false, target_commitish: HEAD })
  world.tags['dataset-7'] = { sha: HEAD, type: 'commit' }
  const args = await approvalOf(world)
  world.head = MOVED
  expect([(await run(world, args)).code, world.writes]).toEqual([12, []])
})

it('asks before closing the milestone of a release published by hand', async () => {
  const world = worldOf()
  publishByHand(world)
  const { code, last } = await run(world)
  expect([code, last.stage, last.step, last.state, world.writes]).toEqual([11, 'rollover', 'milestone', 'ask', []])
  expect([(await run(world, last.approval)).code, world.writes]).toEqual([0, [CLOSED]])
})

it.each<[boolean, number, string[]]>([
  [true, 0, [CLOSED]],
  [false, 11, []]
])('rolls over at a terminal only on a yes, given %s', async (answer, exit, writes) => {
  const world = worldOf()
  publishByHand(world)
  const confirm = vi.fn<release.Confirm>().mockResolvedValue(answer)
  expect([(await run(world, [], confirm, false)).code, world.writes]).toEqual([exit, writes])
  expect(confirm.mock.calls).toEqual([['Close milestone 0.2?']])
})

it('lists the items it would move before moving them after publishing', async () => {
  const world = worldOf()
  publishByHand(world)
  world.items = [{ number: 5, title: 'Left' }]
  const { code, last } = await run(world, ['--defer-open'])
  const digest = last.approval![1]
  expect([code, last.say, last.show?.[0]?.markdown, world.writes]).toEqual([
    11,
    'Move 1 open item out of every milestone and close milestone 0.2 for the published 0.2.0. ' +
      '0.2.0 is released, and its version bump is still owed: ' +
      `finish with mise release --publish ${HEAD} --defer-open --approve-notes ${digest} --next <version>.`,
    '- #5 Left',
    []
  ])
  expect((await run(world, ['--defer-open', ...last.approval!.slice(0, 2)])).code).toBe(11)
  await run(world, ['--defer-open', ...last.approval!])
  expect(world.writes).toEqual([`${PATCHED}/issues/5 -F milestone=null`, CLOSED])
})

it.each<[string, (world: World) => void]>([
  [
    'an older milestone is open again',
    (world) => {
      world.releases.push({ ...draftOf('0.1.0'), draft: false })
      world.milestones.push({ number: 1, state: 'open', title: '0.1' })
      world.tags['0.1.0'] = { sha: MOVED, type: 'commit' }
    }
  ],
  ['the draft was published by hand elsewhere', (world) => publishByHand(world, MOVED)]
])('writes nothing for an approval of another commit where %s', async (_, change) => {
  const world = worldOf()
  const args = await approvalOf(world)
  change(world)
  expect([(await run(world, args)).code, world.writes]).toEqual([10, []])
})

it('blocks where the tag is not at the published commit', async () => {
  const world = worldOf()
  publishByHand(world, MOVED)
  world.releases[0]!.target_commitish = HEAD
  const { code, last } = await run(world)
  expect([code, last.stage, last.state, world.writes]).toEqual([10, 'confirm', 'block', []])
  expect(last.say).toBe('0.2.0 is released, but the tag 0.2.0 is at bbbbbbb rather than aaaaaaa.')
})

it.each<[string, release.Confirm | undefined, boolean, string]>([
  ['asking without a terminal', undefined, true, 'Close milestone 0.2 for the published 0.2.0.'],
  ['answered no at one', () => Promise.resolve(false), false, 'Nothing is written without a yes.']
])('says a published release still owes its bump when %s', async (_, confirm, json, opening) => {
  const world = worldOf()
  publishByHand(world)
  const { code, written } = await run(world, [], confirm, json)
  expect([code, world.writes]).toEqual([11, []])
  expect(written.at(-1)).toContain(
    `${opening} 0.2.0 is released, and its version bump is still owed: finish with mise release --publish ${HEAD} --next <version>.`
  )
})

it('asks again where an item joins those deferred after approval', async () => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  const args = await approvalOf(world, ['--defer-open'])
  world.items.push({ number: 6, title: 'Later' })
  expect([(await run(world, args)).code, world.writes]).toEqual([11, []])
})

it.each<[string, World['items'], number, string[]]>([
  ['moves the items approved', [], 0, [PUBLISHED, `${PATCHED}/issues/5 -F milestone=null`, CLOSED]],
  ['asks again where an item joins those deferred', [{ number: 6, title: 'Later' }], 11, [PUBLISHED]]
])('%s after publishing', async (_, joined, exit, writes) => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  world.lands = false
  const args = await approvalOf(world, ['--defer-open'])
  await run(world, args)
  world.tags['0.2.0'] = { sha: HEAD, type: 'commit' }
  world.items.push(...joined)
  expect([(await run(world, args)).code, world.writes]).toEqual([exit, writes])
})

it('sends nothing in a rehearsal after publishing', async () => {
  const world = worldOf()
  publishByHand(world)
  expect([(await run(world, ['--dry-run'])).code, world.writes]).toEqual([75, []])
})

it('closes the milestone of a published release once main names the next version', async () => {
  const world = worldOf()
  publishByHand(world, MOVED)
  world.releases.push(draftOf('0.3.0'))
  world.version = '0.3.0'
  const { lines } = await run(world, ['--publish', MOVED])
  expect(world.writes).toEqual([CLOSED])
  expect(lines.find((line) => line.step === 'bump')?.say).toContain('already names 0.3.0')
})

it.each<[string, string]>([
  ['git/ref/tags', 'confirm'],
  ['issues?milestone=2', 'rollover']
])('reports a failed %j read after publishing under the stage that made it', async (broken, stage) => {
  const world = worldOf()
  publishByHand(world)
  world.releases[0]!.target_commitish = HEAD
  world.broken = broken
  const { code, last } = await run(world, ['--publish', HEAD])
  expect([code, last.stage, last.state]).toEqual([13, stage, 'fail'])
})

it('moves no item that joins while the release publishes', async () => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  const args = await approvalOf(world, ['--defer-open'])
  world.project = { releases: onceOut(() => joinOneItem(world)) }
  const { code, last } = await run(world, args)
  expect([code, last.state, world.writes]).toEqual([10, 'block', [PUBLISHED]])
  expect(last.say).toContain('its version bump is still owed')
  expect(last.show?.[0]?.markdown).toBe('- #5 Left\n- #6 Later')
})

it('reports a lock file it cannot create', async () => {
  const root = await scratchOf('release-')
  await writeFile(join(root, '.cache'), '')
  const written: string[] = []
  const gh = ghOf(worldOf())
  const code = await release.release(['--json'], gh, gh, (text) => written.push(text), PROJECT, root)
  const lines: release.Line[] = written.map((text) => JSON.parse(text))
  const ends = lines.map(({ exit, stage, state }) => [exit, stage, state])
  expect([code, ends]).toEqual([1, [[1, 'init', 'fail']]])
})

it('reads the latest run of each workflow', async () => {
  const world = worldOf()
  world.ci = [runOf('Warm'), runOf('Warm', 'failure')]
  expect((await run(world)).code).toBe(11)
})

it('tags, finds, and closes a release under the tag prefix', async () => {
  const world = worldOf()
  world.project = { tagPrefix: 'v' }
  world.releases = [draftOf('v0.2.0'), { ...draftOf('10.2.0'), draft: false }]
  expect((await released(world)).code).toBe(0)
  world.milestones[0]!.state = 'open'
  world.releases.push(draftOf('v0.3.0'))
  world.version = '0.3.0'
  expect((await run(world, ['--publish', HEAD])).code).toBe(0)
  expect(world.writes).toEqual([pressOf('v0.2.0'), CLOSED, CLOSED])
})

it.each<[string, (world: World) => void]>([
  ['No draft of 0.2.0 exists, so run the Cut workflow.', (world) => (world.releases = [])],
  ['The Cut workflow has not finished on aaaaaaa.', (world) => (world.drafting = [])],
  ['The Cut workflow passed on aaaaaaa.', () => {}],
  ['The Cut workflow failed on aaaaaaa.', (world) => (world.drafting = [runOf('Draft', 'failure')])],
  ['Waiting for the Cut workflow on aaaaaaa.', (world) => (world.drafting = [runOf('Draft', '', 'queued')])]
])('calls the draft workflow by its name: %s', async (say, change) => {
  const world = worldOf()
  world.project = { draftName: 'Cut' }
  change(world)
  expect((await run(world)).lines.map((line) => line.say)).toContain(say)
})

it('reads no alert where the repository keeps none', async () => {
  const world = worldOf()
  world.project = { readsAlerts: false }
  world.alerts = [{}]
  world.broken = 'dependabot'
  const { code, lines } = await released(world)
  expect([code, lines.filter((line) => line.step === 'alerts')]).toEqual([0, []])
})

it('blocks a version outside the form the repository sets', async () => {
  const world = worldOf()
  world.project = { versionForm: /^\d+\.\d+$/u }
  const { code, lines } = await run(world)
  expect([code, held(lines)]).toEqual([10, ['version', 'checks']])
})

it.each<[string, World['milestones'], string]>([
  ['out of every milestone', [], 'milestone=null'],
  ['out of every milestone where the next is closed', [{ number: 3, state: 'closed', title: '0.3' }], 'milestone=null'],
  ['to the next open milestone', [{ number: 3, state: 'open', title: '0.3' }], 'milestone=3']
])('moves each open item %s under --defer-open', async (_, later, field) => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  world.milestones.push(...later)
  expect((await released(world, ['--defer-open'])).code).toBe(0)
  expect(world.writes).toEqual([PUBLISHED, `${PATCHED}/issues/5 -F ${field}`, CLOSED])
})

it('offers --defer-open for an item opened after publishing', async () => {
  const world = worldOf()
  publishByHand(world)
  world.items = [{ number: 5, title: 'Left' }]
  const digest = (await run(world, ['--defer-open'])).last.approval![1]
  const { code, last } = await run(world)
  expect([code, last.offers?.[0]?.args, last.show?.[0]?.markdown, world.writes]).toEqual([10, ['--defer-open'], '- #5 Left', []])
  const finishing = `--publish ${HEAD} --approve-notes ${digest} --next <version> --defer-open`
  expect(last.say).toContain(`finish with mise release ${finishing}.`)
  const named = finishing.replace('<version>', '0.2.1').split(' ')
  expect([(await run(world, named)).code, world.items]).toEqual([0, []])
})

it.each<[string, (world: World) => void, number]>([
  ['every check passes', () => {}, 75],
  ['a check blocks', (world) => (world.alerts = [{}]), 10],
  ['the account cannot write', (world) => (world.push = false), 10],
  ['the draft workflow has not run', (world) => (world.drafting = []), 75]
])('shows the notes and sends nothing in a rehearsal where %s', async (_, change, exit) => {
  const world = worldOf()
  change(world)
  const { code, lines } = await run(world, ['--dry-run'])
  const notes = lines.find((line) => line.stage === 'review')
  expect([code, notes?.show?.[0]?.markdown, notes?.approval, world.writes]).toEqual([exit, 'Notes', undefined, []])
})

it.each<[string[], string]>([
  [['--yes'], "Unknown option '--yes'."],
  [['--dry-run', '--publish', HEAD], '--dry-run takes no --publish.'],
  [['--publish', 'abc'], '--publish takes a full commit SHA.'],
  [['--publish', '--dry-run'], "Option '--publish' argument is ambiguous."]
])('exits 2 on %j', async (args, say) => {
  const { code, last } = await run(worldOf(), args)
  expect([code, last.exit, last.step, last.say]).toEqual([2, 2, 'arguments', say])
})

it.each<[string, boolean[], number, string[]]>([
  ['both questions', [true, true], 0, [PUBLISHED, CLOSED]],
  ['only the notes', [true, false], 11, []],
  ['neither', [false], 11, []]
])('publishes at a terminal only on two yeses, given a yes to %s', async (_, answers, exit, writes) => {
  const world = worldOf()
  const confirm = vi.fn<release.Confirm>(() => Promise.resolve(answers.shift()!))
  expect((await run(world, [], confirm, false)).code).toBe(exit)
  expect(world.writes).toEqual(writes)
})

it('never asks under --json', async () => {
  const confirm = vi.fn<release.Confirm>().mockResolvedValue(true)
  expect((await run(worldOf(), [], confirm)).code).toBe(11)
  expect(confirm).not.toHaveBeenCalled()
})

it('prints the notes, each offer, and each approval for a person', async () => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  const blocked = await run(world, [], undefined, false)
  expect(blocked.written.join('\n')).toContain('Pass --defer-open.')
  const asked = (await run(world, ['--defer-open'], undefined, false)).written.at(-1)
  expect(asked).toContain('## Release notes\n\nNotes')
  expect(asked).toContain('## Open items deferred\n\n- #5 Left')
  expect(asked).toContain('Approve with --approve-notes ')
})

it.each<[string, (world: World) => void]>([
  [
    'A patch has no milestone to close.',
    (world) => {
      world.releases = [draftOf('0.2.1')]
      world.version = '0.2.1'
    }
  ],
  ['No milestone 0.2 exists, so none closes.', (world) => (world.milestones = [])]
])('publishes without closing a milestone: %s', async (say, change) => {
  const world = worldOf()
  change(world)
  const { code, lines } = await released(world)
  expect([code, world.writes]).toEqual([0, [pressOf(world.version)]])
  expect(lines.map((line) => line.say)).toContain(say)
})

it('rehearses closing no milestone where none is open', async () => {
  const world = worldOf()
  world.milestones = []
  expect((await run(world, ['--dry-run'])).lines.map((line) => line.say)).toContain('After publishing, no milestone would close.')
})

it('offers to defer to the next open milestone', async () => {
  const world = worldOf()
  world.items = [{ number: 5, title: 'Left' }]
  world.milestones.push({ number: 3, state: 'open', title: '0.3' })
  const { lines } = await run(world)
  expect(lines.find((line) => line.offers)?.offers?.[0]?.say).toBe('Defer 1 open item to 0.3.')
})

it('waits for the tag of a release published at a branch', async () => {
  const world = worldOf()
  world.releases[0]!.draft = false
  const { code, last } = await run(world)
  expect([code, last.stage, last.step]).toEqual([75, 'confirm', 'tag'])
})

it('fails where GitHub still shows a draft after publishing', async () => {
  const world = worldOf()
  world.project = { releases: () => Promise.resolve([draftOf()]) }
  const { code, last } = await released(world)
  expect([code, last.step, last.say]).toEqual([1, 'press', 'GitHub still shows 0.2.0 as a draft.'])
})

it('names the signal and the output of a call that printed no error', async () => {
  const world = worldOf()
  world.broken = 'milestones?state=all'
  world.failure = github.answer(137, 'half a page', '')
  const { code, last } = await run(world)
  expect([code, last.step, last.say]).toEqual([
    1,
    'error',
    `gh api --paginate --slurp ${API}/milestones?state=all was ended by signal 9: half a page`
  ])
})

it('waits while another run holds the lock', async () => {
  const root = await scratchOf('release-')
  const free = release.lockOf(join(root, release.LOCK))!
  const written: string[] = []
  const world = worldOf()
  const gh = ghOf(world)
  const code = await release.release(['--json'], gh, gh, (text) => written.push(text), PROJECT, root)
  free()
  expect([code, JSON.parse(written[0]!).step]).toEqual([75, 'lock'])
})

it('holds the rollover until each step confirming the release passes', async () => {
  const world = worldOf()
  const verdicts: Record<string, release.Verdict> = {
    built: { state: 'done' },
    attested: { for: 'the Attest workflow', state: 'waiting' },
    listed: { state: 'failed', why: 'No wheel is listed\nfor it' }
  }
  world.project = { confirms: confirmsOf(verdicts) }
  const finishing = `mise release --publish ${HEAD} --next <version>`
  const waiting = await run(world, await approvalOf(world, ['--no-wait']))
  expect([waiting.code, waiting.last.step, waiting.last.say, world.writes]).toEqual([
    75,
    'attested',
    `0.2.0 is released, and the attested step waits for the Attest workflow. Finish with ${finishing}.`,
    [PUBLISHED]
  ])
  verdicts.attested = { state: 'done' }
  const failed = await run(world, ['--publish', HEAD])
  expect([failed.code, failed.last.step, failed.last.say, world.writes]).toEqual([
    13,
    'listed',
    `0.2.0 is released, but the listed step failed: No wheel is listed; for it. Once it can pass, finish with ${finishing}.`,
    [PUBLISHED]
  ])
  verdicts.listed = { state: 'done' }
  const { code, lines } = await run(world, ['--publish', HEAD])
  const confirmed = lines.filter((line) => line.stage === 'confirm').map(({ state, step }) => `${state} ${step}`)
  expect([code, confirmed, world.writes]).toEqual([
    0,
    ['pass tag', 'run built', 'pass built', 'run attested', 'pass attested', 'run listed', 'pass listed'],
    [PUBLISHED, CLOSED]
  ])
})

const done: release.Verdict = { state: 'done' }
const attest = 'https://github.com/runs/Attest'
const awaited: release.Verdict = { for: 'the Attest workflow', state: 'waiting', url: attest }
const running: release.Verdict = { ...awaited, runId: 7 }

/**
 * A release published by hand whose one confirming step answers `verdicts` in
 * turn.
 */
const attesting = (verdicts: release.Verdict[]) => {
  const world = worldOf()
  publishByHand(world)
  world.milestones = []
  const verdict = () => Promise.resolve(verdicts.shift()!)
  world.project = { confirms: [{ pass: 'Attested.', step: 'attested', verdict }] }
  return world
}

it.each<[string, release.Verdict[], string[], boolean, release.Confirm | undefined, number, number]>([
  ['passes once the run it watched ends', [running, done], [], false, undefined, 0, 1],
  ['watches each run once', [running, running], [], false, undefined, 75, 1],
  ['watches under --json at a terminal', [running, done], [], true, yes, 0, 1],
  ['watches nothing under --no-wait', [running], ['--no-wait'], false, undefined, 75, 0],
  ['watches nothing under --json with no terminal', [running], [], true, undefined, 75, 0],
  ['watches nothing where no run has started', [awaited], [], false, undefined, 75, 0],
  ['asks nothing under --json at a terminal', [awaited], [], true, yes, 75, 0]
])('%s, for a step that waits', async (_, verdicts, args, json, confirm, exit, watches) => {
  const world = attesting(verdicts)
  const { code } = await run(world, args, confirm, json)
  expect([code, world.watches]).toEqual([exit, watches])
})

it.each<[string, release.Verdict[], number, number]>([
  ['passes on a yes', [awaited, done], 1, 0],
  ['asks again after each yes', [awaited, awaited, done], 2, 0],
  ['watches a run that starts after a yes', [awaited, running, done], 1, 1],
  ['asks about a run it has watched', [running, running, done], 1, 1]
])('%s, for a step that waits at a terminal', async (_, verdicts, asked, watches) => {
  const confirm = vi.fn<release.Confirm>(yes)
  const world = attesting(verdicts)
  const { code } = await run(world, [], confirm, false)
  expect([code, confirm.mock.calls, world.watches]).toEqual([0, Array.from({ length: asked }, () => ['Look again?']), watches])
})

it.each<[string, Mock<release.Confirm> | undefined, string[], string[], string[][] | undefined]>([
  ['on a no', vi.fn<release.Confirm>(no), [], ['Waiting for the Attest workflow.'], [['Look again?']]],
  ['with no terminal', undefined, [], [], undefined],
  ['under --no-wait', vi.fn<release.Confirm>(no), ['--no-wait'], [], []]
])('names the finishing command %s', async (_, confirm, args, printed, questions) => {
  const { code, written } = await run(attesting([awaited]), args, confirm, false)
  const owed =
    '0.2.0 is released, and the attested step waits for the Attest workflow. ' +
    `Finish with mise release --publish ${HEAD} --next <version>.`
  const last = ['Running the attested step.', ...printed, owed]
  expect([code, written.slice(-last.length), confirm?.mock.calls]).toEqual([75, last, questions])
})

it('asks nothing in a rehearsal', async () => {
  const confirm = vi.fn<release.Confirm>(yes)
  const { code } = await run(attesting([awaited]), ['--dry-run'], confirm, false)
  expect([code, confirm.mock.calls]).toEqual([75, []])
})

it('links the run a step waits for, while watching it and on the line it stops on', async () => {
  const world = worldOf()
  publishByHand(world)
  world.milestones = []
  world.project = { confirms: confirmsOf({ attested: running }) }
  const { lines } = await run(world, [], yes)
  expect(lines.filter((line) => line.state === 'wait').map((line) => [line.exit, line.url])).toEqual([
    [undefined, attest],
    [75, attest]
  ])
})

it.each<[string, (world: World) => ReturnType<typeof run>]>([
  ['the task', released],
  [
    'hand',
    (world) => {
      publishByHand(world)
      return run(world)
    }
  ]
])('finishes the steps of a release by %s the release branch has moved past', async (_, publish) => {
  const world = worldOf()
  world.releases = [draftOf('0.2.1')]
  world.version = '0.2.1'
  const verdicts: Record<string, release.Verdict> = { attested: awaited }
  world.project = { confirms: confirmsOf(verdicts) }
  const waiting = await publish(world)
  world.releases.push(draftOf('0.2.2'))
  Object.assign(world, { head: MOVED, version: '0.2.2' })
  const named = /mise release (?<flags>.+)\.$/u.exec(waiting.last.say)!.groups!.flags!.replace('<version>', '0.2.2').split(' ')
  const still = await run(world, named)
  expect([still.code, still.last.step]).toEqual([75, 'attested'])
  verdicts.attested = done
  const { code, last } = await run(world, named)
  expect([code, last.say]).toEqual([0, '0.2.1 is released. To release 0.2.2, run mise release.'])
})

it.each<[string, string, World['tags'], number, string]>([
  [
    'its tag',
    'main',
    { '0.2.1': { sha: HEAD, type: 'commit' } },
    0,
    '0.2.1 is released. To finish 0.2.2, which is released too, run mise release.'
  ],
  [
    'its target while its tag is unread',
    HEAD,
    {},
    75,
    `The tag 0.2.1 can't be read yet, so run again. 0.2.1 is released: finish with mise release --publish ${HEAD}.`
  ]
])('finds a release behind a later one by %s', async (_, target, tags, exit, say) => {
  const world = worldOf()
  const later = { ...draftOf('0.2.2'), draft: false }
  world.releases = [later, { ...draftOf('0.2.1'), draft: false, target_commitish: target }]
  world.tags = { '0.2.2': { sha: MOVED, type: 'commit' }, ...tags }
  world.project = { releases: () => Promise.resolve(world.releases) }
  Object.assign(world, { head: MOVED, version: '0.2.2' })
  const { code, last } = await run(world, ['--publish', HEAD])
  expect([code, last.say, world.writes]).toEqual([exit, say, []])
})

it('names the command finishing an earlier release that holds an open item', async () => {
  const world = worldOf()
  publishByHand(world)
  world.releases.push(draftOf('0.3.0'))
  Object.assign(world, { items: [{ number: 5, title: 'Left' }], version: '0.3.0' })
  const asked = await run(world, ['--defer-open'])
  const digest = asked.last.approval![1]
  expect((await run(world)).last.say).toBe(
    'Milestone 0.2 holds 1 open item. 0.2.0 is released: ' +
      `finish with mise release --publish ${HEAD} --approve-notes ${digest} --defer-open.`
  )
  expect([(await run(world, asked.last.approval)).code, world.writes]).toEqual([0, [`${PATCHED}/issues/5 -F milestone=null`, CLOSED]])
})

it.each<[string, Answer, (shipped: release.Shipped) => Promise<unknown>, string]>([
  [
    'the command that failed',
    github.answer(1, '', 'gh: Bad Gateway (HTTP 502)'),
    async (shipped) => outputOf(await shipped.run(['curl', 'wheel']), ['curl', 'wheel']),
    'curl wheel exited with status 1: gh: Bad Gateway (HTTP 502).'
  ],
  [
    'its own error after a command failed without a word',
    github.answer(22, '', ''),
    async (shipped) => {
      await shipped.run(['curl', 'wheel'])
      throw new Error('No wheel is listed.')
    },
    'No wheel is listed.'
  ]
])('fails a step that throws, naming %s', async (_, failure, act, why) => {
  const world = worldOf()
  publishByHand(world)
  Object.assign(world, { broken: 'curl', failure })
  const verdict = async (shipped: release.Shipped) => {
    await act(shipped)
    return done
  }
  world.project = { confirms: [{ pass: 'Listed.', step: 'listed', verdict }] }
  const { code, last } = await run(world)
  expect([code, last.say.split(' Once ')[0]]).toEqual([13, `0.2.0 is released, but the listed step failed: ${why}`])
})

it('hands a step the release, and a folder of its own that it removes', async () => {
  const world = worldOf()
  publishByHand(world)
  world.milestones = []
  const seen: unknown[] = []
  const verdict = async (shipped: release.Shipped) => {
    seen.push(shipped.commit, shipped.tag, shipped.version)
    await shipped.run(['pip', 'download'])
    await shipped.run(['pip', 'check'])
    seen.push(existsSync(world.folders[0]!))
    return done
  }
  world.project = { confirms: [{ pass: 'Listed.', step: 'listed', verdict }] }
  expect((await run(world)).code).toBe(0)
  const [first, second] = world.folders
  const folders = [first === second, existsSync(first!)]
  expect([seen, folders]).toEqual([
    [HEAD, '0.2.0', '0.2.0', true],
    [true, false]
  ])
})

it.each<[string, (world: World) => void]>([
  ['before', () => {}],
  ['after', publishByHand]
])('names each step and takes none in a rehearsal %s publishing', async (_, change) => {
  const world = worldOf()
  change(world)
  const verdict = vi.fn<release.Confirmation['verdict']>()
  world.project = { confirms: [{ pass: 'Listed.', step: 'listed', verdict }] }
  const { lines } = await run(world, ['--dry-run'])
  expect(lines.find((line) => line.step === 'listed')?.say).toBe('Would run the listed step once the tag is read back.')
  expect(verdict).not.toHaveBeenCalled()
})

it.each<[string, (world: World) => void, string[], string[], string]>([
  ['no --next', () => {}, [], [], '. To release 0.2.1, run mise release.'],
  [
    'a --next above the waiting version',
    () => {},
    ['--next', '0.2.2'],
    ['--next', '0.2.2'],
    '. To release 0.2.1, run mise release --next 0.2.2.'
  ],
  ['the --next the branch already names', () => {}, ['--next', '0.2.1'], ['--next', '0.2.1'], '. To release 0.2.1, run mise release.'],
  [
    'a version already out',
    (world) => {
      world.releases = [{ ...draftOf('0.2.1'), draft: false }, world.releases[1]!]
      world.project = { releases: () => Promise.resolve(world.releases) }
    },
    [],
    [],
    '. To finish 0.2.1, which is released too, run mise release.'
  ]
])('finishes an earlier release, given %s', async (_, change, args, carried, ending) => {
  const world = worldOf()
  world.releases = [draftOf('0.2.1'), { ...draftOf(), draft: false }]
  world.tags['0.2.0'] = { sha: MOVED, type: 'commit' }
  world.version = '0.2.1'
  change(world)
  const asked = await run(world, args)
  expect([asked.code, asked.last.approval]).toEqual([11, ['--publish', MOVED, ...carried]])
  const { code, last } = await run(world, asked.last.approval)
  expect([code, last.say, world.writes]).toEqual([0, `0.2.0 is released${ending}`, [CLOSED]])
})

it('releases the waiting version on the run it names', async () => {
  const world = worldOf()
  world.releases = [draftOf('0.2.1'), { ...draftOf(), draft: false }]
  world.tags['0.2.0'] = { sha: MOVED, type: 'commit' }
  world.version = '0.2.1'
  await run(world, ['--publish', MOVED])
  expect([(await released(world)).code, world.writes]).toEqual([0, [CLOSED, pressOf('0.2.1')]])
})

it('files the issue, opens the pull request, turns on auto-merge, and writes nothing twice', async () => {
  const world = worldOf()
  const { code, lines } = await released(world, NEXT)
  expect([code, world.writes]).toEqual([0, [PUBLISHED, CLOSED, ...BUMP_WRITES]])
  expect(said(lines)).toEqual([
    `Filed the issue at ${ISSUE_URL}.`,
    `Opened the pull request at ${PULL_URL}.`,
    `Auto-merge is on for ${PULL_URL}.`,
    `GitHub merges ${PULL_URL} once its checks pass, and the Draft workflow then drafts 0.2.1. ` +
      'Should another pull request merge first, run mise release --next 0.2.1 ' +
      'to bring main into its branch.'
  ])
  const [issue, pull, patch] = world.sent
  expect(issue).toEqual({
    assignees: ['releaser'],
    body: PROJECT.bump.body('0.2.1'),
    labels: ['🗜️ build'],
    title: 'Number the next release `0.2.1`'
  })
  expect(pull).toMatchObject({ base: 'main', head: BRANCH, title: '[12] Number the next release `0.2.1`' })
  expect(pull!.body).toContain('### ♟️ Quick Summary\n\nNumbers the next release `0.2.1`')
  expect(pull!.body).toContain('### ⏱️ Key Changes\n\n- `pyproject.toml` and `uv.lock` name `0.2.1`')
  expect(pull!.body).toContain('### 🧵 Related Issues\n\n- Closes #12\n')
  expect(pull!.body).not.toContain('<!--')
  expect(patch).toEqual({ assignees: ['releaser'], labels: ['🗜️ build'] })
  expect((await run(world, NEXT)).code).toBe(0)
  expect(world.writes).toHaveLength(BUMP_WRITES.length + 2)
})

it.each<[string, number | undefined, object | null]>([
  ['open', 3, { number: 3 }],
  ['closed', undefined, null]
])('gives the milestone of a minor release, %s, as %s', async (state, number, grouped) => {
  const world = worldOf()
  world.milestones.push({ number: 3, state, title: '0.3' })
  await released(world, ['--next', '0.3.0'])
  expect([world.sent[0]!.milestone, world.pulls[0]!.milestone]).toEqual([number, grouped])
})

it.each<[string, string, string | undefined, number | undefined, object | null]>([
  ['the closed one it names for a patch', '0.2.1', '0.2', 2, { number: 2 }],
  ['the open one it names', '0.2.1', '0.3', 3, { number: 3 }],
  ['none where it names none, though one is open for the line', '0.3.0', undefined, undefined, null]
])('gives the bump %s, under bump.milestoneOf', async (_, next, title, number, grouped) => {
  const world = worldOf()
  world.milestones.push({ number: 3, state: 'open', title: '0.3' })
  world.project = { bump: { ...PROJECT.bump, milestoneOf: () => title } }
  const { code } = await released(world, ['--next', next])
  const { milestone } = world.sent[0]!
  expect([code, milestone, world.pulls[0]!.milestone]).toEqual([0, number, grouped])
})

describe.each<[string, string[]]>([
  ['run', []],
  ['rehearsal', ['--dry-run']]
])('in a %s', (_, flags) => {
  it.each<[string, Partial<release.Bump>, string[]]>([
    [
      'says so where bump.milestoneOf names a milestone that does not exist',
      { milestoneOf: () => '0.9' },
      ['No milestone 0.9 exists, so the version bump takes none.']
    ],
    ['says nothing of it where bump.milestoneOf names none', { milestoneOf: vi.fn<NonNullable<release.Bump['milestoneOf']>>() }, []],
    ['says nothing of it where the line of the next version has no milestone', {}, []]
  ])('%s', async (_name, overrides, says) => {
    const world = worldOf()
    publishByHand(world)
    world.milestones = []
    world.project = { bump: { ...PROJECT.bump, ...overrides } }
    const { lines } = await run(world, ['--next', '0.3.0', ...flags])
    expect(lines.map((line) => line.say).filter((say) => say.endsWith('takes none.'))).toEqual(says)
  })
})

it('names the milestone bump.milestoneOf gives in a rehearsal', async () => {
  const world = worldOf()
  world.project = { bump: { ...PROJECT.bump, milestoneOf: () => '0.2' } }
  const { lines } = await run(world, [...NEXT, '--dry-run'])
  expect(lines.find((line) => line.step === 'issue')?.say).toContain('in milestone 0.2')
})

it.each<[string, string, object]>([
  ['an older version, still open', '0.1.9', {}],
  ['a higher version, closed', '0.3.0', { state: 'closed' }],
  ['a higher version, as a pull request', '0.3.0', { pull_request: {} }],
  ['this version, as a pull request', '0.2.1', { pull_request: {} }]
])('files its own issue beside one naming %s', async (_, version, overrides) => {
  const world = worldOf()
  const title = `Number the next release \`${version}\``
  world.issues = [{ ...issueOf(), number: 4, title, ...overrides }]
  const { code } = await released(world, NEXT)
  expect([code, writesOf(world)]).toEqual([0, BUMP_WRITES])
})

it('takes the open issue over a closed one of the same version', async () => {
  const world = worldOf()
  world.issues = [{ ...issueOf('closed'), number: 4 }, issueOf()]
  const { code } = await released(world, NEXT)
  expect([code, writesOf(world)]).toEqual([0, BUMP_WRITES.slice(1)])
})

it('fails where GitHub shows auto-merge off after turning it on', async () => {
  const world = worldOf()
  world.arms = false
  const { code, last } = await released(world, NEXT)
  expect([code, last.step]).toEqual([13, 'auto-merge'])
  expect(last.say).toContain(`GitHub shows auto-merge off on ${PULL_URL}.`)
})

it.each<[string, (world: World) => void, RegExp]>([
  [
    'lacks a heading',
    (world) => (world.project = { bump: { ...PROJECT.bump, sections: () => ({ Nowhere: 'Text' }) } }),
    /^The pull request template has no Nowhere heading\.$/u
  ],
  ['is not at its path', (world) => (world.templated = false), /^ENOENT.*\.$/u]
])('blocks a rehearsal where the pull request template %s', async (_, change, say) => {
  const world = worldOf()
  change(world)
  const { code, lines } = await run(world, [...NEXT, '--dry-run'])
  expect([code, held(lines), world.writes]).toEqual([10, ['pull-request', 'press'], []])
  expect(lines.find((line) => line.step === 'pull-request')!.say).toMatch(say)
})

it('prints each address for a person', async () => {
  const world = worldOf()
  const { written } = await run(world, await approvalOf(world, NEXT), undefined, false)
  expect(written.join('\n')).toContain(`Filed the issue at ${ISSUE_URL}.`)
})

it.each([
  'api user',
  '/issues --input',
  'git fetch',
  'mise run bump',
  'git commit',
  'git push',
  '/pulls --input',
  'issues/13 --input',
  'pr merge'
])('says only the bump is owed where %s fails, and finishes on a rerun', async (broken) => {
  const world = worldOf()
  const args = await approvalOf(world, NEXT)
  world.broken = broken
  const { code, last } = await run(world, args)
  expect([code, last.exit, last.state]).toEqual([13, 13, 'fail'])
  expect(last.say).toMatch(/^0\.2\.0 is released, and only the version bump is owed: /u)
  expect(last.say).toContain('Finish it with mise release --next 0.2.1.')
  world.broken = ''
  expect((await run(world, NEXT)).code).toBe(0)
  expect(writesOf(world).filter((write) => write !== 'mise run bump 0.2.1')).toEqual(
    BUMP_WRITES.filter((write) => write !== 'mise run bump 0.2.1')
  )
})

it.each<[string, string, (world: World) => void, string]>([
  ['is no version', 'soon', () => {}, 'soon is not in the form a version takes here.'],
  ['has a leading zero', '0.2.01', () => {}, '0.2.01 is not in the form a version takes here.'],
  ['is lower', '0.1.0', () => {}, '0.1.0 is not above 0.2.0.'],
  ['is the one releasing', '0.2.0', () => {}, '0.2.0 is not above 0.2.0.'],
  ['has a release', '0.2.1', (world) => world.releases.push({ ...draftOf('0.2.1'), draft: false }), 'A release of 0.2.1 already exists.'],
  ['has a tag', '0.2.1', (world) => (world.tags['0.2.1'] = { sha: MOVED, type: 'commit' }), 'The tag 0.2.1 already exists.']
])('refuses a next version that %s before publishing', async (_, next, change, why) => {
  const world = worldOf()
  change(world)
  const { code, last } = await run(world, ['--next', next])
  expect([code, last.step, last.say, world.writes]).toEqual([10, 'next', `${why} Nothing was written.`, []])
})

it.each<[string, string, string]>([
  ['the one releasing', '0.2.0', ' --next <version>'],
  ['a later one', '0.3.0', '']
])('refuses a bad next version of a published release as later steps owed, main naming %s', async (_, version, numbering) => {
  const world = worldOf()
  publishByHand(world)
  world.releases.push(draftOf('0.3.0'))
  world.version = version
  const { code, last } = await run(world, ['--next', '0.1.0'])
  expect([code, last.say, world.writes]).toEqual([
    13,
    `0.2.0 is released, and later steps are owed: 0.1.0 is not above 0.2.0. Finish them with mise release --publish ${HEAD}${numbering}.`,
    []
  ])
})

it('leaves the pull request open where the repository refuses auto-merge', async () => {
  const world = worldOf()
  world.autoMerges = false
  const { code, last } = await released(world, NEXT)
  expect([code, last.step]).toEqual([13, 'auto-merge'])
  expect(last.say).toContain('Auto merge is not allowed for this repository')
  expect(writesOf(world)).toEqual(BUMP_WRITES.slice(0, -1))
})

it('stops at the open pull request where the project waits for a review', async () => {
  const world = worldOf()
  world.project = { bump: { ...PROJECT.bump, auto: false } }
  const { code, last, lines } = await released(world, NEXT)
  expect([code, writesOf(world)]).toEqual([0, BUMP_WRITES.slice(0, -1)])
  expect(said(lines).at(-1)).toBe(`Auto-merge stays off here, so ${PULL_URL} waits for a review.`)
  expect(last.say).toContain('waits for a review')
})

it('merges main into the branch where another pull request merged first', async () => {
  const world = worldOf()
  await released(world, NEXT)
  world.writes = []
  world.branch!.behind = 1
  expect((await run(world, NEXT)).code).toBe(0)
  expect(world.writes).toEqual(['merge main', `push ${BRANCH}`])
})

it('writes nothing once the bump has merged and main names the next version', async () => {
  const world = worldOf()
  await released(world, NEXT)
  Object.assign(world, { releases: [...world.releases, draftOf('0.2.1')], version: '0.2.1', writes: [] })
  world.issues[0]!.state = 'closed'
  Object.assign(world.pulls[0]!, { merged_at: '2026-01-01T00:00:00Z', state: 'closed' })
  const { code, last } = await run(world, NEXT)
  expect([code, last.stage, world.writes]).toEqual([0, 'done', []])
})

it.each<[string, ReturnType<typeof pullOf>[]]>([
  ['alone', []],
  ['after a closed one', [pullOf({ state: 'closed' })]]
])('opens no second pull request where one merged since main was read, %s', async (_, closed) => {
  const world = worldOf()
  publishByHand(world)
  world.issues = [issueOf('closed')]
  world.pulls = [...closed, pullOf({ merged_at: '2026-01-01T00:00:00Z', state: 'closed' })]
  const { code, lines } = await run(world, [...NEXT, '--publish', HEAD])
  expect([code, writesOf(world)]).toEqual([0, []])
  expect(said(lines).at(-1)).toBe(`${PULL_URL} is merged, so main names 0.2.1.`)
})

it.each<[string, (world: World) => void, string]>([
  ['its issue was closed', (world) => (world.issues = [issueOf('closed')]), 'so reopen it'],
  [
    'its pull request was closed',
    (world) => Object.assign(world, { issues: [issueOf()], pulls: [pullOf({ state: 'closed' })] }),
    `${PULL_URL} is closed`
  ],
  ['its pull request is a draft', (world) => Object.assign(world, { issues: [issueOf()], pulls: [pullOf({ draft: true })] }), 'is a draft'],
  ['the bump command changes nothing', (world) => (world.bumps = false), 'changed no tracked file'],
  [
    'the template lacks a heading',
    (world) => (world.project = { bump: { ...PROJECT.bump, sections: () => ({ Missing: 'x' }) } }),
    'no Missing heading'
  ]
])('stops where %s', async (_, change, why) => {
  const world = worldOf()
  change(world)
  const { code, last } = await released(world, NEXT)
  expect(code).toBe(13)
  expect(last.say).toContain(why)
  expect(world.writes).not.toContain(MERGE)
})

it('refuses a pushed bump naming another version', async () => {
  const world = worldOf()
  world.project = { bump: { ...PROJECT.bump, command: () => ['mise', 'run', 'bump', 'patch'] } }
  const { code, last } = await released(world, NEXT)
  expect(code).toBe(13)
  expect(last.say).toContain('names patch rather than 0.2.1')
  expect(world.writes).not.toContain(`push ${BRANCH}`)
})

it.each<[number, string]>([
  [0, '0.2.1'],
  [1, '0.2.1'],
  [0, '0.2.0']
])('writes nothing to a branch holding another commit, %i behind, naming %s', async (behind, version) => {
  const world = worldOf()
  await released(world, NEXT)
  Object.assign(world, { writes: [] })
  Object.assign(world.branch!, { behind, beside: 'fix: something else', version })
  world.pulls[0]!.auto_merge = null
  const { code, last } = await run(world, NEXT)
  expect([code, world.writes]).toEqual([13, []])
  expect(last.say).toContain(`${PULL_URL} holds commits beside the bump, so merge it by hand.`)
  expect(last.say).toContain(`turn it off with gh pr merge ${PULL_URL} --disable-auto.`)
})

it('names no auto-merge where no pull request is open from such a branch', async () => {
  const world = worldOf()
  world.issues = [issueOf()]
  world.branch = { behind: 0, beside: 'fix: something else', sha: BUMPED, version: '0.2.1' }
  const { last } = await released(world, NEXT)
  expect(last.say).toContain(`${BRANCH} holds commits beside the bump, so merge it by hand.`)
  expect(last.say).not.toContain('--disable-auto')
})

it('reports the merge where the checks had already passed', async () => {
  const world = worldOf()
  world.passes = true
  const { code, last, lines } = await released(world, NEXT)
  expect([code, last.say]).toEqual([0, '0.2.0 is released, and 0.2.1 is numbered.'])
  expect(said(lines)).toContain(`GitHub merged ${PULL_URL} at once, its checks having passed.`)
})

it('bumps in a checkout made from the remote main, merging it into a branch behind', async () => {
  const world = worldOf()
  const removed = expect.stringMatching('^worktree remove --force \\S+/tree$')
  const checkout = () => world.git.filter((line) => /^(fetch|worktree|merge) /u.test(line))
  await released(world, NEXT)
  expect(checkout()).toEqual(['fetch origin main', addedAt(MOVED), removed])
  Object.assign(world, { git: [] })
  world.branch!.behind = 1
  await run(world, NEXT)
  expect(checkout()).toEqual([
    'fetch origin main',
    `fetch origin ${BRANCH}`,
    addedAt(BUMPED),
    `merge --no-ff -m Merge branch 'main' into ${BRANCH} ${MOVED}`,
    removed
  ])
})

it('removes the checkout after a failed bump', async () => {
  const world = worldOf()
  const args = await approvalOf(world, NEXT)
  world.broken = 'mise run bump'
  await run(world, args)
  expect(world.git.at(-1)).toMatch(/^worktree remove --force \S+\/tree$/u)
})

it('reads the pull request template at the path the project names', async () => {
  const world = worldOf()
  world.project = { bump: { ...PROJECT.bump, template: 'docs/PULL_REQUEST_TEMPLATE.md' } }
  expect((await released(world, NEXT)).code).toBe(0)
})

it('keeps the assignee and labels already on the pull request', async () => {
  const world = worldOf()
  const pull = pullOf({ assignees: [{ login: 'someone' }], labels: [{ name: 'triage' }] })
  Object.assign(world, { issues: [issueOf()], pulls: [pull] })
  await released(world, NEXT)
  expect(world.sent).toEqual([{ labels: ['triage', PROJECT.bump.label] }])
})

it.each<[string, (world: World) => void, number, string]>([
  ['published', (world) => publishByHand(world), 13, `Finish them with mise release --publish ${HEAD} --next 0.2.1.`],
  ['a draft', (world) => (world.releases[0]!.draft = true), 10, 'Nothing was written.']
])('refuses another next version while one is open, the release %s', async (_, arrange, exit, ending) => {
  const world = worldOf()
  arrange(world)
  world.issues = [issueOf()]
  const { code, last } = await run(world, ['--next', '0.3.0'])
  expect([code, world.writes]).toEqual([exit, []])
  expect(last.say).toContain(`${ISSUE_URL} is open to number 0.2.1, so pass --next 0.2.1 or close it. ${ending}`)
})

it('offers the version of the open issue at a terminal', async () => {
  const world = worldOf()
  world.issues = [{ ...issueOf(), title: 'Number the next release `0.2.5`' }]
  const ask = vi.fn<release.Ask>().mockResolvedValue('')
  await run(world, [], () => Promise.resolve(false), false, ask)
  expect(ask.mock.calls).toEqual([['What will the next version be? [0.2.5]']])
})

it.each<[string, (world: World) => void, number, string]>([
  ['behind main', (world) => (world.branch!.behind = 1), 75, `Would merge main into ${BRANCH} and push it.`],
  ['unlabeled', (world) => (world.pulls[0]!.labels = []), 75, "Would set the pull request's labels, assignee, and milestone."],
  ['a draft', (world) => (world.pulls[0]!.draft = true), 10, `${PULL_URL} is a draft, so mark it ready.`],
  ['closed', (world) => (world.pulls[0]!.state = 'closed'), 10, `${PULL_URL} is closed, so reopen it.`],
  [
    'left by a closed issue',
    (world) => (world.issues[0]!.state = 'closed'),
    10,
    `${ISSUE_URL} is closed with no merged pull request, so reopen it.`
  ],
  [
    'holding another commit',
    (world) => (world.branch!.beside = 'fix: something else'),
    10,
    `${PULL_URL} holds commits beside the bump, so merge it by hand. Auto-merge from an earlier run ` +
      `may still be on, so turn it off with gh pr merge ${PULL_URL} --disable-auto.`
  ]
])('rehearses a pull request %s', async (_, change, exit, say) => {
  const world = worldOf()
  await released(world, NEXT)
  Object.assign(world, { writes: [] })
  change(world)
  const { code, lines } = await run(world, [...NEXT, '--dry-run'])
  expect([code, world.writes]).toEqual([exit, []])
  expect(said(lines)).toContain(say)
  expect(said(lines).join()).not.toContain('Would turn on auto-merge')
})

it.each([
  ['', '0.2.1'],
  ['0.3.0', '0.3.0']
])('asks at a terminal for the next version, taking %j as %s', async (typed, next) => {
  const world = worldOf()
  const ask = vi.fn<release.Ask>().mockResolvedValue(typed)
  const { code } = await run(world, [], yes, false, ask)
  expect([code, ask.mock.calls]).toEqual([0, [['What will the next version be? [0.2.1]']]])
  expect(world.writes).toContain(`mise run bump ${next}`)
})

it.each([
  ['without a terminal', [], undefined],
  ['under --json', [], () => Promise.resolve('0.2.1')]
])('names the bump still owed %s', async (_, args, ask) => {
  const world = worldOf()
  const approval = await approvalOf(world, args)
  const { code, last } = await run(world, approval, undefined, true, ask)
  expect([code, writesOf(world)]).toEqual([0, []])
  expect(last.say).toBe('0.2.0 is released. The version bump is still owed: run mise release --next <version>.')
})

it('names every write of a rehearsal and sends none', async () => {
  const world = worldOf()
  const { code, lines } = await run(world, [...NEXT, '--dry-run'])
  expect([code, world.writes]).toEqual([75, []])
  expect(lines.filter((line) => line.state === 'skip').map((line) => line.step)).toEqual([
    'draft',
    'milestone',
    'issue',
    'branch',
    'pull-request',
    'auto-merge',
    'next-release',
    'press'
  ])
})

it('names what exists in a rehearsal after publishing, and blocks on a refused auto-merge', async () => {
  const world = worldOf()
  await released(world, NEXT)
  Object.assign(world, { autoMerges: false, writes: [] })
  world.pulls[0]!.auto_merge = null
  const { code, lines } = await run(world, [...NEXT, '--dry-run'])
  expect([code, world.writes]).toEqual([10, []])
  expect(said(lines)).toContain(`The issue is filed at ${ISSUE_URL}.`)
  expect(said(lines)).toContain(`The pull request is at ${PULL_URL}.`)
})

it('names a review in a rehearsal where auto-merge stays off', async () => {
  const world = worldOf()
  world.project = { bump: { ...PROJECT.bump, auto: false } }
  const { lines } = await run(world, [...NEXT, '--dry-run'])
  expect(said(lines).at(-1)).toContain('waits for a review')
})

describe('shellOf', () => {
  it('runs a command in the folder, trusting its mise config', async () => {
    const folder = await scratchOf('shell-')
    const { stdout } = await release.shellOf(['sh', '-c', 'echo "$MISE_TRUSTED_CONFIG_PATHS"'], folder)
    expect(stdout).toBe(`${folder}\n`)
  })
})

describe('confirmOf', () => {
  it('returns nothing where the input is no terminal', () => {
    const input = new PassThrough()
    input.end('y\n')
    expect(release.confirmOf(input, Object.assign(new PassThrough(), { isTTY: true }))).toBeUndefined()
  })

  it.each([
    ['yes\n', true],
    ['\n', false]
  ])('reads %j from a terminal as %s', async (typed, answer) => {
    const input = Object.assign(new PassThrough(), { isTTY: true })
    const confirm = release.confirmOf(input, Object.assign(new PassThrough(), { isTTY: true }))!
    const asked = confirm('Publish?')
    input.write(typed)
    expect(await asked).toBe(answer)
  })
})

describe('PROJECT.releases', () => {
  it('returns to no release a later one followed, though its milestone is open', async () => {
    const world = worldOf()
    Object.assign(world, { version: '0.2.2', releases: [draftOf('0.2.2'), draftOf('0.2.1'), draftOf('0.2.0')] })
    for (const older of world.releases.slice(1)) Object.assign(older, { draft: false, target_commitish: HEAD })
    const { code, lines } = await run(world, ['--dry-run', '--json'])
    expect(lines[0]).toMatchObject({ state: 'pass', version: '0.2.2' })
    expect(lines.find((line) => line.stage === 'rollover')).toMatchObject({
      say: 'After publishing, no milestone would close.',
      state: 'skip'
    })
    expect([code, world.writes]).toEqual([75, []])
  })
})

describe('gitOf', () => {
  it('reads git in the folder it is given', async () => {
    expect((await release.gitOf(join(ROOT, 'tests'))(['rev-parse', '--show-prefix'])).stdout).toBe('tests/\n')
  })
})
