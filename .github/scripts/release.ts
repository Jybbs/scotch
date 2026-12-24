/**
 * Runs the release of the version a project's manifest names on its release
 * branch, one reported step at a time, from the checks ahead of publishing its
 * draft to the writes that follow. Every GitHub read and write goes through
 * `gh`, and a run walks the stages from the first, reading from GitHub what an
 * earlier run finished. The draft publishes only where a person approves its
 * notes and its commit, at a terminal or through `--approve-notes` and
 * `--publish`. Once the tag is read back, the run takes the project's own steps
 * confirming the release. Given the next version, it then files the issue that
 * numbers it, opens the pull request that closes it from a checkout of its own,
 * and turns on auto-merge where the project allows it, asking before each write
 * whether an earlier run made it. What one repository sets for itself arrives
 * as a `Project`.
 */
import { closeSync, mkdirSync, openSync } from 'node:fs'
import { mkdtemp, realpath, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { createInterface } from 'node:readline/promises'
import { parseArgs } from 'node:util'
import { dlopen } from 'bun:ffi'

import { $ } from 'bun'

import { type Answer, type Gh, answerOf, jsonOf, notFound, outputOf, stdoutOf } from './gh.ts'

/**
 * Puts `question` to the person at the terminal and returns what they typed.
 */
export type Ask = (question: string) => Promise<string>

/**
 * What one repository sets for the pull request numbering its next release,
 * whose version each call takes as `next`.
 */
export interface Bump {
  /**
   * Whether the pull request merges on its own once its checks pass.
   */
  auto: boolean
  /**
   * The body of the issue: what it is for, then its requirements.
   */
  body: (next: string) => string
  /**
   * The command moving every manifest and lockfile to exactly `next`.
   */
  command: (next: string) => string[]
  commit: (next: string) => string
  /**
   * The label of the issue and of the pull request.
   */
  label: string
  /**
   * The text under each heading of the pull request template, by heading.
   */
  sections: (next: string) => Record<string, string>
  /**
   * The path of the pull request template.
   */
  template: string
  /**
   * The title of the milestone, open or closed, that the issue and the pull
   * request numbering `next` take, or nothing where they take none. Left out,
   * they take the open milestone `lineOf` names for `next`.
   */
  milestoneOf?: (next: string) => string | undefined
}

/**
 * What GitHub's comparison of a branch with another answers.
 */
interface Comparison {
  behind_by: number
  commits: { commit: { message: string }; parents: object[] }[]
}

/**
 * A preflight check of the project's own, which passes where `problems`
 * returns none.
 */
interface Check {
  pass: string
  problems: (gh: Gh, root: string) => Promise<string[]>
  step: string
}

/**
 * Puts `question` to the person at the terminal and returns whether they said
 * yes.
 */
export type Confirm = (question: string) => Promise<boolean>

/**
 * A step of the project's own, taken once the tag is read back, which passes
 * where `verdict` answers done.
 */
export interface Confirmation {
  pass: string
  step: string
  verdict: (shipped: Shipped) => Promise<Verdict>
}

type End = Step & { exit: number }

interface Found {
  head: string
  named: string
  version: string
  published?: ListedRelease
  /**
   * Whether `named` has no published release, in a run about an earlier one.
   */
  unreleased?: boolean
}

/**
 * What a run reaches the person and other programs through, beside `gh` and
 * `git`.
 */
export interface Hands {
  ask?: Ask
  shell?: Shell
}

interface Issue {
  html_url: string
  number: number
  state: string
  title: string
  pull_request?: object
}

interface Item {
  number: number
  title: string
}

export type Line = Step & { v: 1 }

/**
 * A release as GitHub's list of releases answers it.
 */
export interface ListedRelease {
  body: string
  draft: boolean
  html_url: string
  tag_name: string
  target_commitish: string
}

interface Milestone {
  number: number
  state: string
  title: string
}

interface Offer {
  args: string[]
  say: string
}

interface Options {
  approveNotes?: string
  deferOpen?: boolean
  dryRun?: boolean
  json?: boolean
  next?: string
  noWait?: boolean
  publish?: string
}

/**
 * What one repository sets for its releases.
 */
export interface Project {
  branch: string
  bump: Bump
  checks: readonly Check[]
  /**
   * The steps taken in order once the tag is read back, before the rollover.
   */
  confirms: readonly Confirmation[]
  draftName: string
  draftWorkflow: string
  lineOf: (version: string) => string | undefined
  manifest: string
  nextLineOf: (version: string) => string
  readsAlerts: boolean
  releases: (gh: Gh) => Promise<ListedRelease[]>
  repository: string
  tagPrefix: string
  versionForm: RegExp
  /**
   * The version the text of the manifest names.
   */
  versionIn: (manifest: string) => string
}

interface Pull {
  assignees: { login: string }[]
  auto_merge: object | null
  draft: boolean
  html_url: string
  labels: { name: string }[]
  merged_at: string | null
  milestone: { number: number } | null
  number: number
  state: string
}

interface Run {
  conclusion: string
  databaseId: number
  status: string
  url: string
  workflowName: string
}

/**
 * Runs `command` in `folder`.
 */
export type Shell = (command: string[], folder: string) => Promise<Answer>

/**
 * What the `verdict` of a `Confirmation` is handed: the release that is out,
 * `gh`, and `run`, which runs a command in a temporary folder that one call of
 * `verdict` keeps to itself.
 */
export interface Shipped {
  commit: string
  gh: Gh
  run: (command: string[]) => Promise<Answer>
  tag: string
  version: string
}

type Stage = 'init' | (typeof STAGES)[number] | 'done'

type State = 'run' | 'pass' | 'skip' | 'wait' | 'ask' | 'block' | 'fail'

interface Step {
  say: string
  stage: Stage
  state: State
  step: string
  approval?: string[]
  exit?: number
  head?: string
  offers?: Offer[]
  show?: { markdown: string; title: string }[]
  stages?: readonly string[]
  url?: string
  version?: string
}

/**
 * What a `Confirmation` answers. A `waiting` one names what it waits for, and
 * gives the `runId` of the workflow run to watch where one has started.
 */
export type Verdict =
  | { state: 'done' }
  | { state: 'failed'; why: string }
  | { state: 'waiting'; for: string; runId?: number; url?: string }

/**
 * The words ending the name of the branch a bump is made on, after its issue.
 */
const BUMP_SLUG = 'number-next-release'
/**
 * `owed` ends a run whose release is out where a later step failed or `--next`
 * was refused.
 */
const EXITS = {
  asking: 11,
  blocked: 10,
  done: 0,
  error: 1,
  moved: 12,
  owed: 13,
  usage: 2,
  waiting: 75
} as const
const LIBC = process.platform === 'darwin' ? 'libSystem.B.dylib' : 'libc.so.6'
/**
 * The lock one run holds on its checkout.
 */
export const LOCK = '.cache/release/lock'
/**
 * `LOCK_EX` and `LOCK_NB`, which `flock` takes together to take a lock without
 * waiting for it.
 */
const LOCK_NOW = 6
const PASSING = new Set(['neutral', 'skipped', 'success'])
const RUN_FIELDS = 'conclusion,databaseId,status,url,workflowName'
const SHA = /^[0-9a-f]{40}$/
/**
 * The stages a release walks between `init` and `done`.
 */
export const STAGES = ['preflight', 'review', 'publish', 'confirm', 'rollover'] as const

/**
 * The body of a pull request closing `issue`: each block of `template` whose
 * heading `sections` names, holding that text, and the block that closes an
 * issue, throwing where the template lacks a named heading.
 */
const bodyOf = (template: string, sections: Record<string, string>, issue: number) => {
  const unused = new Map(Object.entries(sections))
  const closes = `- Closes #${issue}`
  const blocks = template
    .replace(/<!--[\s\S]*?-->/g, '')
    .split(/^---$/m)
    .flatMap(block => {
      const heading = block.split('\n').find(line => line.startsWith('#'))
      if (block.includes('Closes #')) return [[heading, closes].filter(Boolean).join('\n\n')]
      const [name, text] = [...unused].find(([name]) => heading?.includes(name)) ?? []
      if (name === undefined) return []
      unused.delete(name)
      return [`${heading}\n\n${text}`]
    })
  if (unused.size) throw new Error(`The pull request template has no ${[...unused.keys()].join(', ')} heading.`)
  if (!blocks.some(block => block.includes(closes))) blocks.push(closes)
  return `${blocks.join('\n\n---\n\n')}\n`
}

const digestOf = (...approved: string[]) =>
  new Bun.CryptoHasher('sha256').update(JSON.stringify(approved)).digest('hex')

/**
 * The fields the bump's pull request lacks, keeping the labels and any assignee
 * it has, or nothing where it lacks none.
 */
const lackingOf = (label: string, login: string, pull: Pull, milestone?: Milestone) => {
  const labels = (pull.labels ?? []).map(({ name }) => name)
  const assigned = Boolean(pull.assignees?.length)
  const grouped = !milestone || pull.milestone?.number === milestone.number
  if (labels.includes(label) && assigned && grouped) return
  return {
    assignees: assigned ? undefined : [login],
    labels: [...new Set([...labels, label])],
    milestone: milestone?.number
  }
}

const listOf = (items: Item[]) => items.map(({ number, title }) => `- #${number} ${title}`).join('\n')

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

const oneLineOf = (text: string) => text.trim().replace(/\s*\n\s*/g, '; ')

/**
 * Reads the arguments of a run, throwing on one it does not take.
 */
const optionsOf = (args: string[]): Options => {
  const { values } = parseArgs({
    args,
    options: {
      'approve-notes': { type: 'string' },
      'defer-open': { type: 'boolean' },
      'dry-run': { type: 'boolean' },
      json: { type: 'boolean' },
      next: { type: 'string' },
      'no-wait': { type: 'boolean' },
      publish: { type: 'string' }
    }
  })
  if (values['dry-run'] && values.publish !== undefined) throw new Error('--dry-run takes no --publish')
  if (values.publish !== undefined && !SHA.test(values.publish)) {
    throw new Error('--publish takes a full commit SHA')
  }
  return {
    approveNotes: values['approve-notes'],
    deferOpen: values['defer-open'],
    dryRun: values['dry-run'],
    json: values.json,
    next: values.next,
    noWait: values['no-wait'],
    publish: values.publish
  }
}

/**
 * The patch release after `version`.
 */
const patchOf = (version: string) => version.replace(/\d+$/, patch => String(Number(patch) + 1))

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? '' : 's'}`

const shortOf = (sha: string) => sha.slice(0, 7)

const sentenceOf = (text: string) => (/[.!?]$/.test(text) ? text : `${text}.`)

/**
 * Why the bump cannot go on from its issue and pull request, or nothing where
 * it can.
 */
const stuckOf = (issue?: Issue, pull?: Pull) => {
  if (pull?.merged_at) return
  if (issue && issue.state !== 'open') {
    return `${issue.html_url} is closed with no merged pull request, so reopen it.`
  }
  if (pull && pull.state !== 'open') return `${pull.html_url} is closed, so reopen it.`
  if (pull?.draft) return `${pull.html_url} is a draft, so mark it ready.`
}

/**
 * The text a person reads for `line`.
 */
const textOf = ({ approval, offers = [], say, show = [] }: Line) =>
  [
    say,
    ...show.flatMap(({ markdown, title }) => ['', `## ${title}`, '', markdown, '']),
    ...offers.map(offer => `${offer.say} Pass ${offer.args.join(' ')}.`),
    ...(approval ? [`Approve with ${approval.join(' ')}.`] : [])
  ].join('\n')

/**
 * An `ask` writing through `output` and reading `input`, or none where either
 * is not a terminal, so piped text never answers.
 */
export const askOf = (
  input: NodeJS.ReadableStream & { isTTY?: boolean } = process.stdin,
  output: NodeJS.WritableStream & { isTTY?: boolean } = process.stdout
): Ask | undefined =>
  input.isTTY && output.isTTY
    ? async question => {
        const terminal = createInterface({ input, output })
        const answer = await terminal.question(`${question} `)
        terminal.close()
        return answer.trim()
      }
    : undefined

/**
 * A `confirm` asking a yes or no question as `askOf` does.
 */
export const confirmOf = (...terminal: Parameters<typeof askOf>): Confirm | undefined => {
  const ask = askOf(...terminal)
  return ask && (async question => /^y(es)?$/i.test(await ask(`${question} [y/N]`)))
}

/**
 * Runs `git` with `args` in the folder `root`, never throwing on a failed call.
 */
export const gitOf =
  (root: string): Gh =>
  async args =>
    answerOf(await $`git ${args}`.cwd(root).nothrow().quiet())

/**
 * Runs `command` in `folder`, never throwing on a failed call, and has mise
 * trust the config of that folder, a fresh checkout no one has trusted.
 */
export const shellOf: Shell = async ([program = '', ...args], folder) =>
  answerOf(
    await $`${program} ${args}`
      .cwd(folder)
      .env({ ...process.env, MISE_TRUSTED_CONFIG_PATHS: folder })
      .nothrow()
      .quiet()
  )

/**
 * Takes the lock at `path` for this process and returns the call that frees it,
 * or nothing where another run holds it. The kernel frees it when a process
 * ends however it ends, so no stopped run leaves it held.
 */
export const lockOf = (path: string) => {
  mkdirSync(dirname(path), { recursive: true })
  const file = openSync(path, 'a')
  const { symbols } = dlopen(LIBC, { flock: { args: ['i32', 'i32'], returns: 'i32' } })
  if (!symbols.flock(file, LOCK_NOW)) return () => closeSync(file)
  closeSync(file)
}

/**
 * One run of the release in the checkout at `root`, reporting each step through
 * `write`. It asks through `confirm` only in a run for a person that is no
 * rehearsal.
 */
class Release {
  private approved?: string
  private body = ''
  private deferred = ''
  private failed?: { say: string; stderr: string }
  private filing = false
  private next?: string
  private released?: { head: string; named: string; version: string }
  private running?: string
  private stage: Stage = 'init'

  constructor(
    readonly options: Options,
    readonly gh: Gh,
    readonly git: Gh,
    readonly write: (line: Line) => void,
    readonly project: Project,
    readonly root: string,
    readonly confirm?: Confirm,
    readonly hands: Hands = {}
  ) {}

  /**
   * Walks the release as far as it goes and returns the exit code of the last
   * line it writes.
   */
  async run(): Promise<number> {
    const end = await this.locked().catch(error => this.failure(error))
    this.emit(end)
    return end.exit
  }

  private get asks() {
    return this.options.json || this.options.dryRun ? undefined : this.confirm
  }

  private async alertsCheck(): Promise<Step> {
    const count = (await this.paged('dependabot/alerts?state=open')).length
    return count
      ? this.blocked('preflight', 'alerts', `Dependabot holds ${plural(count, 'open alert')}.`)
      : this.passed('preflight', 'alerts', 'No Dependabot alert is open.')
  }

  /**
   * Why a branch holding a commit of its own takes no bump, naming the pull
   * request at `url` where one is open from it.
   */
  private besideOf(branch: string, url?: string) {
    const why = `${url ?? branch} holds commits beside the bump, so merge it by hand.`
    if (!url) return why
    const off = `gh pr merge ${url} --disable-auto`
    return `${why} Auto-merge from an earlier run may still be on, so turn it off with ${off}.`
  }

  private blocked(stage: Stage, step: string, say: string): Step {
    return { say, stage, state: 'block', step }
  }

  private blockedEnd(stage: Stage, step: string, say: string): End {
    return { ...this.blocked(stage, step, say), exit: EXITS.blocked }
  }

  private async branchHead(branch: string): Promise<string | undefined> {
    const args = ['api', `${this.project.repository}/git/ref/heads/${branch}`]
    const answer = await this.called(args)
    if (answer.code && notFound(answer.stderr)) return
    return JSON.parse(outputOf(answer, ['gh', ...args])).object.sha
  }

  /**
   * The issue numbering `next`, an open one before a closed one.
   */
  private async bumpIssue(next: string): Promise<Issue | undefined> {
    const listed = await this.paged<Issue>('issues?state=all')
    const found = listed.filter(issue => !issue.pull_request && issue.title === this.titleOf(next))
    return found.find(issue => issue.state === 'open') ?? found[0]
  }

  /**
   * The pull request from `branch`, an open one before a merged one, and either
   * before a closed one.
   */
  private async bumpPull(branch: string): Promise<Pull | undefined> {
    const found = await this.paged<Pull>(`pulls?state=all&head={owner}:${branch}`)
    return found.find(pull => pull.state === 'open') ?? found.find(pull => pull.merged_at) ?? found[0]
  }

  /**
   * `gh`, recording a failed call so the line for it names the command, its
   * exit status, and its last lines.
   */
  private readonly called: Gh = async (args, input) => this.recorded('gh', args, await this.gh(args, input))

  /**
   * Runs each preflight check in turn, handing each result to `report` as it
   * comes, and returns their states.
   */
  private checks(found: Found, report: (step: Step) => void): Promise<State[]> {
    const preflight = [
      () => this.draftCheck(found),
      () => this.versionCheck(found),
      () => this.checkoutCheck(found),
      () => this.runsCheck(found, 'ci'),
      () => this.runsCheck(found, 'draft-workflow'),
      ...(this.project.readsAlerts ? [() => this.alertsCheck()] : []),
      ...this.project.checks.map(check => () => this.ownCheck(check)),
      () => this.milestoneCheck(found)
    ]
    return Array.fromAsync(preflight, async check => {
      const step = await check()
      report(step)
      return step.state
    })
  }

  private async checkoutCheck({ head }: Found): Promise<Step> {
    const read = async (...args: string[]) =>
      outputOf(this.recorded('git', args, await this.git(args)), ['git', ...args]).trim()
    const [local, changed] = await Promise.all([
      read('rev-parse', 'HEAD'),
      read('status', '--porcelain', '--untracked-files=no')
    ])
    if (local !== head) {
      const { branch } = this.project
      const say = `The checkout is at ${shortOf(local)} rather than ${shortOf(head)} on ${branch}, so pull ${branch}.`
      return this.blocked('preflight', 'checkout', say)
    }
    return changed
      ? this.blocked('preflight', 'checkout', 'The checkout holds uncommitted changes to tracked files.')
      : this.passed('preflight', 'checkout', `The checkout is clean at ${shortOf(head)}.`)
  }

  /**
   * The commit the tag of `version` names, or nothing where no such tag exists.
   */
  private async commitOf(version: string): Promise<string | undefined> {
    const args = ['api', `${this.project.repository}/git/ref/tags/${this.tagFor(version)}`]
    const answer = await this.called(args)
    if (answer.code && notFound(answer.stderr)) return
    const { object } = JSON.parse(outputOf(answer, ['gh', ...args]))
    if (object.type !== 'tag') return object.sha
    const tag = await jsonOf<{ object: { sha: string } }>(this.called, [
      'api',
      `${this.project.repository}/git/tags/${object.sha}`
    ])
    return tag.object.sha
  }

  private async draftCheck({ version }: Found): Promise<Step> {
    const drafts = await this.drafts(version)
    if (drafts.length === 1) {
      const step = this.passed('preflight', 'draft', `The draft of ${version} is open.`)
      return { ...step, url: drafts[0]!.html_url }
    }
    const say = drafts.length
      ? `${drafts.length} drafts carry ${version}, so delete all but one.`
      : `No draft of ${version} exists, so run the ${this.project.draftName} workflow.`
    return this.blocked('preflight', 'draft', say)
  }

  private async drafts(version: string) {
    const releases = await this.project.releases(this.called)
    return releases.filter(release => release.draft && release.tag_name === this.tagFor(version))
  }

  private emit(step: Step) {
    this.running = step.state === 'run' || step.state === 'wait' ? step.step : undefined
    this.stage = step.stage
    this.write({ v: 1, ...step })
  }

  private failure(error: unknown): End {
    const cause = this.causeOf(error)
    const { filing, next, released } = this
    return {
      exit: released ? EXITS.owed : EXITS.error,
      say: !released
        ? cause
        : filing
          ? this.owed(released.version, cause, next!)
          : this.later(released.version, cause),
      stage: this.stage,
      state: 'fail',
      step: this.running ?? 'error'
    }
  }

  /**
   * Files the issue numbering `next`, pushes the bump, opens the pull request
   * closing the issue, and turns on its auto-merge, leaving out each write an
   * earlier run made.
   */
  private async file(version: string, next: string): Promise<End> {
    const { bump, repository } = this.project
    const title = this.titleOf(next)
    const milestone = await this.bumpMilestone(next)

    this.running = 'issue'
    this.filing = true
    let issue = await this.bumpIssue(next)
    const filed = !issue
    const login = await stdoutOf(this.called, ['api', 'user', '--jq', '.login'])
    issue ??= await this.send<Issue>('POST', 'issues', {
      assignees: [login],
      body: bump.body(next),
      labels: [bump.label],
      milestone: milestone?.number,
      title
    })
    const branch = `${issue.number}/${BUMP_SLUG}`
    let pull = await this.bumpPull(branch)
    const stuck = stuckOf(issue, pull)
    if (stuck) throw new Error(stuck)
    const verb = filed ? 'Filed' : 'Found'
    this.emit({
      ...this.passed('rollover', 'issue', `${verb} the issue at ${issue.html_url}.`),
      url: issue.html_url
    })
    if (pull?.merged_at) return this.numbered(version, next, pull)

    this.running = 'branch'
    const head = await this.pushed(branch, next, pull?.html_url)

    this.running = 'pull-request'
    const opened = !pull
    pull ??= await this.send<Pull>('POST', 'pulls', {
      base: this.project.branch,
      body: await this.pullBody(next, issue.number),
      head: branch,
      title: `[${issue.number}] ${title}`
    })
    const lacking = lackingOf(bump.label, login, pull, milestone)
    if (lacking) await this.send('PATCH', `issues/${pull.number}`, lacking)
    const url = pull.html_url
    const did = opened ? 'Opened' : 'Found'
    this.emit({ ...this.passed('rollover', 'pull-request', `${did} the pull request at ${url}.`), url })

    this.running = 'auto-merge'
    if (!bump.auto) {
      const say = `Auto-merge stays off here, so ${url} waits for a review.`
      this.emit({ say, stage: 'rollover', state: 'skip', step: 'auto-merge', url })
      return this.done(`${version} is released, and ${url} waits for a review before ${next} is numbered.`)
    }
    if (!pull.auto_merge) {
      const args = ['pr', 'merge', String(pull.number), '--auto', '--squash', '--match-head-commit', head]
      outputOf(await this.called(args), ['gh', ...args])
      const read = await jsonOf<Pull>(this.called, ['api', `${repository}/pulls/${pull.number}`])
      if (read.merged_at) {
        const merged = `GitHub merged ${url} at once, its checks having passed.`
        this.emit({ ...this.passed('rollover', 'auto-merge', merged), url })
        const drafting = `The ${this.project.draftName} workflow now drafts ${next}.`
        this.emit({ ...this.passed('rollover', 'next-release', drafting), url })
        return this.done(`${version} is released, and ${next} is numbered.`)
      }
      if (!read.auto_merge) throw new Error(`GitHub shows auto-merge off on ${url}.`)
    }
    this.emit({ ...this.passed('rollover', 'auto-merge', `Auto-merge is on for ${url}.`), url })
    const say =
      `GitHub merges ${url} once its checks pass, and the ${this.project.draftName} workflow ` +
      `then drafts ${next}. Should another pull request merge first, run mise release --next ${next} ` +
      `to bring ${this.project.branch} into its branch.`
    this.emit({ ...this.passed('rollover', 'next-release', say), url })
    return this.done(`${version} is released, and ${next} is numbered once ${url} merges.`)
  }

  private done(say: string): End {
    return { ...this.passed('done', 'release', say), exit: EXITS.done }
  }

  /**
   * Finds the release this run is about, which is a published one whose
   * milestone is still open, or else one published at the commit `--publish`
   * names where the release branch has moved from it, or else the version the
   * manifest names on the release branch.
   */
  private async find(): Promise<Found> {
    const [releases, head, milestones] = await Promise.all([
      this.project.releases(this.called),
      this.head(),
      this.milestones()
    ])
    const named = await this.versionAt(head)
    const { publish } = this.options
    const { tagPrefix } = this.project
    const versionOf = (tag: string) => tag.slice(tagPrefix.length)
    const shipped = releases.filter(release => !release.draft && release.tag_name.startsWith(tagPrefix))
    const current = shipped.find(release => release.tag_name === this.tagFor(named))
    const published =
      shipped.find(({ tag_name }) => {
        const line = this.project.lineOf(versionOf(tag_name))
        return milestones.some(({ state, title }) => state === 'open' && title === line)
      }) ??
      (publish && publish !== head ? await this.shippedAt(publish, shipped) : undefined) ??
      current
    if (!published) return { head, named, version: named }
    const { tag_name, target_commitish: target } = published
    const version = versionOf(tag_name)
    const commit = SHA.test(target) ? target : ((await this.commitOf(version)) ?? head)
    return { head: commit, named, published, unreleased: !current, version }
  }

  /**
   * Reads the tag back, takes the steps confirming the release, and makes the
   * writes that follow publishing. Where the release branch names a later
   * version, the last line names the command releasing or finishing it.
   */
  private async finish(found: Found): Promise<End> {
    const { head, named, published, unreleased, version } = found
    const tag = this.tagFor(version)
    this.stage = 'confirm'
    const tagged = await this.commitOf(version)
    if (!tagged) {
      const say = `The tag ${tag} can't be read yet, so run again.`
      return this.waiting('confirm', 'tag', this.bumpOwing(say, named, version))
    }
    const target = published?.target_commitish ?? head
    const expected = SHA.test(target) ? target : tagged
    if (tagged !== expected) {
      const astray = `the tag ${tag} is at ${shortOf(tagged)} rather than ${shortOf(expected)}`
      return this.blockedEnd('confirm', 'tag', `${version} is released, but ${astray}.`)
    }
    this.emit(this.passed('confirm', 'tag', `The tag ${tag} is at ${shortOf(tagged)}.`))
    const held = (await this.confirmed(tagged, version)) ?? (await this.rollover(found))
    if (held) return held
    const { next } = this
    const { dryRun } = this.options
    if (named !== version) {
      const say = `${this.project.branch} already names ${named}, so no version bump is owed.`
      this.emit(this.passed('rollover', 'bump', say))
    } else if (next) {
      this.stage = 'rollover'
      return dryRun ? this.rehearsed(await this.planned(next)) : this.file(version, next)
    } else {
      const say = 'The version bump is still owed: run mise release --next <version>.'
      this.emit(this.passed('rollover', 'bump', say))
      if (!dryRun) return this.done(`${version} is released. ${say}`)
    }
    if (dryRun) return this.rehearsed([])
    const numbering = next && Bun.semver.order(next, named) > 0 ? ` --next ${next}` : ''
    const later = unreleased ? `To release ${named}` : `To finish ${named}, which is released too`
    return this.done(`${version} is released. ${later}, run mise release${numbering}.`)
  }

  private head() {
    const { branch, repository } = this.project
    return stdoutOf(this.called, ['api', `${repository}/commits/${branch}`, '--jq', '.sha'])
  }

  /**
   * Walks the release under the lock of the checkout, or returns the wait line
   * where another run holds it.
   */
  private async locked(): Promise<End> {
    const free = lockOf(join(this.root, LOCK))
    return free
      ? this.walk().finally(free)
      : this.waiting('init', 'lock', 'Another release run holds the lock of this checkout.')
  }

  private async milestoneCheck({ version }: Found): Promise<Step> {
    const line = this.project.lineOf(version)
    const count = (await this.openItems(version)).length
    if (!count) {
      return this.passed('preflight', 'milestone', `No open item holds back ${version}.`)
    }
    const items = plural(count, 'open item')
    if (this.options.deferOpen) {
      return this.passed('preflight', 'milestone', `Publishing defers ${items} from milestone ${line}.`)
    }
    const next = await this.nextMilestone(version)
    const say = next
      ? `Defer ${items} to ${next.title}.`
      : `Defer ${items} from ${line}, leaving no milestone on each.`
    return {
      ...this.blocked('preflight', 'milestone', `Milestone ${line} holds ${items}.`),
      offers: [{ args: ['--defer-open'], say }]
    }
  }

  private async milestoneOf(title: string | undefined) {
    return (await this.milestones()).find(milestone => milestone.title === title)
  }

  private milestones() {
    return this.paged<Milestone>('milestones?state=all')
  }

  private moved(from: string, to: string): End {
    const say =
      `${this.project.branch} moved from ${shortOf(from)} to ${shortOf(to)}, ` +
      'so run again and approve the new commit.'
    return { ...this.blocked('publish', 'press', say), exit: EXITS.moved }
  }

  /**
   * The end of a run whose bump an earlier run saw merged.
   */
  private numbered(version: string, next: string, pull: Pull): End {
    const say = `${pull.html_url} is merged, so ${this.project.branch} names ${next}.`
    this.emit({ ...this.passed('rollover', 'next-release', say), url: pull.html_url })
    return this.done(`${version} is released and nothing is left to do.`)
  }

  /**
   * Names in one line why `error` was thrown, by the last failed call where
   * `outputOf` threw `error` for it.
   */
  private causeOf(error: unknown) {
    const message = messageOf(error)
    const threw = this.failed && message.endsWith(` failed with ${this.failed.stderr}`)
    return oneLineOf(threw ? this.failed!.say : message)
  }

  /**
   * Takes each step of `confirms` in order, or only names each in a rehearsal,
   * and returns the line a run stops on.
   */
  private async confirmed(commit: string, version: string): Promise<End | undefined> {
    if (this.options.dryRun) {
      this.skipConfirms()
      return
    }
    for (const confirmation of this.project.confirms) {
      const held = await this.taken(confirmation, commit, version)
      if (held) return held
    }
  }

  /**
   * The milestone the issue numbering `next` takes, which is the one
   * `bump.milestoneOf` names, open or closed, or else the open one of its line.
   * A line says so where `bump.milestoneOf` names one that does not exist.
   */
  private async bumpMilestone(next: string) {
    const own = this.project.bump.milestoneOf
    const title = own ? own(next) : this.project.lineOf(next)
    const milestone = title ? await this.milestoneOf(title) : undefined
    if (own && title && !milestone) {
      const say = `No milestone ${title} exists, so the version bump takes none.`
      this.emit({ say, stage: 'rollover', state: 'skip', step: 'issue' })
    }
    return own || milestone?.state === 'open' ? milestone : undefined
  }

  private later(version: string, why: string) {
    return (
      `${version} is released, and later steps are owed: ${sentenceOf(why)} ` +
      `Finish them with ${this.command()}.`
    )
  }

  private owed(version: string, why: string, next: string) {
    return (
      `${version} is released, and only the version bump is owed: ${sentenceOf(why)} ` +
      `Finish it with mise release --next ${next}.`
    )
  }

  /**
   * The command finishing what follows publishing, with `flags` added.
   */
  private command(flags: string[] = []) {
    const { approved, next, options, released } = this
    const { head, named, version } = released!
    const numbering = next ?? (named === version ? '<version>' : undefined)
    const given = [
      '--publish',
      head,
      ...(options.deferOpen ? ['--defer-open'] : []),
      ...(approved ? ['--approve-notes', approved] : []),
      ...(numbering ? ['--next', numbering] : []),
      ...flags
    ]
    return `mise release ${given.join(' ')}`
  }

  /**
   * `say`, adding the command that finishes the release, and that the bump is
   * owed where the release branch still names `version`.
   */
  private bumpOwing(say: string, named: string, version: string, flags?: string[]) {
    const bump = named === version ? ', and its version bump is still owed' : ''
    return `${say} ${version} is released${bump}: finish with ${this.command(flags)}.`
  }

  /**
   * The open issue numbering a release above `version`, and the version it
   * names.
   */
  private async openBump(version: string) {
    const listed = await this.paged<Issue>('issues?state=all')
    const [before = '', after = ''] = this.titleOf('\n').split('\n')
    for (const { html_url: url, pull_request, state, title } of listed) {
      const next = title.slice(before.length, -after.length)
      if (pull_request || state !== 'open' || title !== this.titleOf(next)) continue
      if (this.project.versionForm.test(next) && Bun.semver.order(next, version) > 0) return { next, url }
    }
  }

  /**
   * The open milestone of the minor line after the one `version` opens.
   */
  private async nextMilestone(version: string) {
    const next = await this.milestoneOf(this.project.nextLineOf(version))
    return next?.state === 'open' ? next : undefined
  }

  /**
   * The notes of the draft beside the items deferred with them, and the digest
   * an approval names them by.
   */
  private async notes(version: string) {
    const [draft] = await this.drafts(version)
    if (!draft) throw new Error(`No draft of ${version} exists.`)
    const { body } = draft
    const listed = listOf(this.options.deferOpen ? await this.openItems(version) : [])
    return {
      body,
      digest: digestOf(version, body, listed),
      listed,
      show: [
        { markdown: body, title: 'Release notes' },
        ...(listed ? [{ markdown: listed, title: 'Open items deferred' }] : [])
      ]
    }
  }

  /**
   * The open issues and pull requests of the milestone publishing `version`
   * closes.
   */
  private async openItems(version: string): Promise<Item[]> {
    const milestone = await this.milestoneOf(this.project.lineOf(version))
    if (milestone?.state !== 'open') return []
    return this.paged<Item>(`issues?milestone=${milestone.number}&state=open`)
  }

  private async ownCheck({ pass, problems, step }: Check): Promise<Step> {
    const found = await problems(this.called, this.root)
    return found.length
      ? this.blocked('preflight', step, `${found.join(', and ')}.`)
      : this.passed('preflight', step, pass)
  }

  /**
   * Reads every page of the list at `path` under the repository.
   */
  private async paged<T>(path: string) {
    const args = ['api', '--paginate', '--slurp', `${this.project.repository}/${path}`]
    return (await jsonOf<T[][]>(this.called, args)).flat()
  }

  private passed(stage: Stage, step: string, say: string): Step {
    return { say, stage, state: 'pass', step }
  }

  /**
   * Names each write numbering `next` would send, sending none, and returns the
   * states of what it read.
   */
  private async planned(next: string): Promise<State[]> {
    const { bump, draftName, repository } = this.project
    const skipped = (step: string, say: string) => this.emit({ say, stage: 'rollover', state: 'skip', step })
    const issue = await this.bumpIssue(next)
    const branch = `${issue?.number ?? '<N>'}/${BUMP_SLUG}`
    const pull = issue && (await this.bumpPull(branch))
    const milestone = await this.bumpMilestone(next)
    const carrying = `labeled ${bump.label}${milestone ? ` in milestone ${milestone.title}` : ''}`
    skipped(
      'issue',
      issue
        ? `The issue is filed at ${issue.html_url}.`
        : `Would file the issue "${this.titleOf(next)}", ${carrying}, assigned to you.`
    )
    const block = (step: string, say: string): State[] => {
      const line = this.blocked('rollover', step, say)
      this.emit(line)
      return [line.state]
    }
    const stuck = stuckOf(issue, pull)
    if (stuck) return block(pull ? 'pull-request' : 'issue', stuck)
    if (pull?.merged_at) {
      skipped('pull-request', `${pull.html_url} is merged, so nothing more is written.`)
      return []
    }
    const { behind, beside, head } = issue ? await this.standing(branch, next) : { behind: 0, beside: false }
    if (beside) {
      return block('branch', this.besideOf(branch, pull?.html_url))
    }
    const numbered = head !== undefined && (await this.versionAt(head)) === next
    const bumping = `${bump.command(next).join(' ')}`
    if (behind) {
      const also = numbered ? '' : `, add ${bumping},`
      skipped('branch', `Would merge ${this.project.branch} into ${branch}${also} and push it.`)
    } else if (numbered) {
      skipped('branch', `The branch ${branch} is pushed.`)
    } else {
      skipped('branch', `Would push ${branch} from ${this.project.branch}, holding ${bumping}.`)
    }
    if (!pull) {
      const unbuilt = await this.pullBody(next, issue?.number ?? 0).then(() => undefined, messageOf)
      if (unbuilt) return block('pull-request', sentenceOf(unbuilt))
      const title = `[${issue?.number ?? 'N'}] ${this.titleOf(next)}`
      const say = `Would open the pull request "${title}", closing the issue, ${carrying}, assigned to you.`
      skipped('pull-request', say)
    } else {
      skipped('pull-request', `The pull request is at ${pull.html_url}.`)
      if (lackingOf(bump.label, 'you', pull, milestone)) {
        skipped('pull-request', "Would set the pull request's labels, assignee, and milestone.")
      }
    }
    if (pull?.auto_merge) {
      skipped('next-release', `Its merge would have the ${draftName} workflow draft ${next}.`)
      return []
    }
    if (!bump.auto) {
      skipped('auto-merge', 'Would leave auto-merge off, so the pull request waits for a review.')
      return []
    }
    const args = ['api', repository, '--jq', '.allow_auto_merge']
    if ((await stdoutOf(this.called, args)) !== 'true') {
      return block('auto-merge', 'The repository does not allow auto-merge.')
    }
    skipped('auto-merge', 'Would turn on auto-merge for that pull request and no other.')
    skipped('next-release', `Its merge would have the ${draftName} workflow draft ${next}.`)
    return []
  }

  /**
   * The body of the pull request numbering `next`, filled into the template.
   */
  private async pullBody(next: string, issue: number) {
    const { sections, template } = this.project.bump
    return bodyOf(await Bun.file(join(this.root, template)).text(), sections(next), issue)
  }

  /**
   * The head of `branch`, how far it trails the release branch, and whether it
   * holds a commit of its own that is not the bump's.
   */
  private async standing(branch: string, next: string) {
    const head = await this.branchHead(branch)
    if (!head) return { behind: 0, beside: false, head }
    const { bump, repository } = this.project
    const compare = `${repository}/compare/${this.project.branch}...${branch}`
    const { behind_by: behind, commits } = await jsonOf<Comparison>(this.called, ['api', compare])
    const subjectOf = (message: string) => message.split('\n')[0]
    const subject = subjectOf(bump.commit(next))
    const beside = commits.some(
      ({ commit, parents }) => parents.length === 1 && subjectOf(commit.message) !== subject
    )
    return { behind, beside, head }
  }

  private versionAt(ref: string) {
    const { manifest, repository } = this.project
    const address = `${repository}/contents/${manifest}?ref=${ref}`
    const args = ['api', '-H', 'Accept: application/vnd.github.raw+json', address]
    return stdoutOf(this.called, args).then(this.project.versionIn)
  }

  /**
   * Brings `branch` to hold the bump to `next` atop the release branch and
   * returns its commit. The work happens in a checkout made for it and removed
   * after, so the folder the run started in is left as it was.
   */
  private async pushed(branch: string, next: string, url?: string): Promise<string> {
    const { bump } = this.project
    const { behind, beside, head: held } = await this.standing(branch, next)
    if (beside) throw new Error(this.besideOf(branch, url))
    const numbered = held !== undefined && (await this.versionAt(held)) === next
    if (numbered && !behind) return held

    await this.ran(['fetch', 'origin', this.project.branch])
    const main = await this.ran(['rev-parse', 'FETCH_HEAD'])
    if (held) await this.ran(['fetch', 'origin', branch])
    const folder = await realpath(await mkdtemp(join(tmpdir(), 'release-bump-')))
    const tree = join(folder, 'tree')
    const inside = (...args: string[]) => this.ran(['-C', tree, ...args])
    try {
      await this.ran(['worktree', 'add', '--detach', tree, held ?? main])
      if (behind) {
        const message = `Merge branch '${this.project.branch}' into ${branch}`
        await inside('merge', '--no-ff', '-m', message, main)
      }
      if (!numbered) {
        const command = bump.command(next)
        const [program = '', ...args] = command
        const shell = this.hands.shell ?? shellOf
        outputOf(this.recorded(program, args, await shell(command, tree)), command)
        if (!(await inside('status', '--porcelain', '--untracked-files=no'))) {
          throw new Error(`${command.join(' ')} changed no tracked file.`)
        }
        await inside('add', '--update')
        await inside('commit', '-m', bump.commit(next))
      }
      const named = this.project.versionIn(await inside('show', `HEAD:${this.project.manifest}`))
      if (named !== next) throw new Error(`The bump on ${branch} names ${named} rather than ${next}.`)
      await inside('push', 'origin', `HEAD:refs/heads/${branch}`)
      return await inside('rev-parse', 'HEAD')
    } finally {
      await this.git(['worktree', 'remove', '--force', tree])
      await rm(folder, { force: true, recursive: true })
    }
  }

  /**
   * Runs `git` with `args`, returning its trimmed output and throwing where it
   * fails.
   */
  private async ran(args: string[]) {
    return outputOf(this.recorded('git', args, await this.git(args)), ['git', ...args]).trim()
  }

  /**
   * Why `next` cannot number the release after `version`, where the release
   * branch names `named`, or nothing where it can.
   */
  private async refusal(next: string, version: string, named: string): Promise<string | undefined> {
    if (!this.project.versionForm.test(next)) {
      return `${next} is not in the form a version takes here.`
    }
    if (Bun.semver.order(next, version) <= 0) return `${next} is not above ${version}.`
    if (next === named) return
    const releases = await this.project.releases(this.called)
    if (releases.some(release => release.tag_name === this.tagFor(next))) {
      return `A release of ${next} already exists.`
    }
    if (await this.commitOf(next)) return `The tag ${this.tagFor(next)} already exists.`
  }

  private patch(path: string, flag: '-F' | '-f', field: string) {
    const address = `${this.project.repository}/${path}`
    return stdoutOf(this.called, ['api', '--method', 'PATCH', address, flag, field])
  }

  /**
   * Runs the checks, shows the notes, and publishes the draft at the checked
   * commit once both are approved, returning the line a run stops on.
   */
  private async prepare(found: Found): Promise<End | undefined> {
    const { head, version } = found
    const states = await this.checks(found, step => this.emit(step))
    const held = this.stopped(states, version)
    if (held && (!this.options.dryRun || (await this.drafts(version)).length !== 1)) return held
    const { digest, show } = await this.notes(version)
    const review: Step = {
      say: `Read the notes of ${version}, then approve them.`,
      show,
      stage: 'review',
      state: 'ask',
      step: 'notes'
    }
    if (this.options.dryRun) {
      this.emit(review)
      return this.rehearse(found, states)
    }
    const approval = ['--approve-notes', digest]
    if (this.options.approveNotes !== digest) {
      const refused = await this.refused({ ...review, approval }, 'Approve these notes?')
      if (refused) return refused
    }
    this.emit(this.passed('review', 'notes', `The notes of ${version} are approved.`))
    if (this.options.publish !== head) {
      const refused = await this.refused(
        {
          approval: ['--publish', head],
          say: `Publish ${version} at ${shortOf(head)}.`,
          stage: 'publish',
          state: 'ask',
          step: 'press'
        },
        `Publish ${version} at ${shortOf(head)}?`
      )
      if (refused) return refused
    }
    return this.publish(found, digest)
  }

  private pressed(head: string, url: string, version: string): Step {
    return { ...this.passed('publish', 'press', `${version} is published at ${shortOf(head)}.`), url }
  }

  /**
   * Reads everything again, then publishes the draft at `head` with the
   * approved notes as its body.
   */
  private async publish(found: Found, approved: string): Promise<End | undefined> {
    const { head, version } = found
    const states = await this.checks(
      found,
      step => (step.state === 'pass' && step.step !== this.running) || this.emit(step)
    )
    const moved = await this.head()
    if (moved !== head) return this.moved(head, moved)
    const held = this.stopped(states, version)
    if (held) return held
    const { body, digest, listed, show } = await this.notes(version)
    if (digest !== approved) {
      return {
        approval: ['--approve-notes', digest],
        exit: EXITS.asking,
        say: `The notes of ${version} changed, so read and approve them again.`,
        show,
        stage: 'review',
        state: 'ask',
        step: 'notes'
      }
    }
    this.deferred = listed
    this.emit({ say: `Publishing ${version}.`, stage: 'publish', state: 'run', step: 'press' })
    const tag = this.tagFor(version)
    const args = ['release', 'edit', tag, '--draft=false', '--target', head, '--notes-file', '-']
    outputOf(await this.called(args, body), ['gh', ...args])
    this.released = { head, named: found.named, version }
    this.body = body
    this.approved = listed ? approved : undefined
    const published = (await this.project.releases(this.called)).find(
      release => !release.draft && release.tag_name === tag
    )
    if (!published) {
      this.released = undefined
      throw new Error(`GitHub still shows ${version} as a draft.`)
    }
    this.emit(this.pressed(head, published.html_url, version))
  }

  private recorded(command: string, args: string[], answer: Answer) {
    const { code, stderr, stdout } = answer
    if (code && !notFound(stderr)) {
      const how = code > 128 ? `was ended by signal ${code - 128}` : `exited with status ${code}`
      const last = (stderr || stdout).trim().split('\n').slice(-5).join('; ')
      this.failed = { say: `${[command, ...args].join(' ')} ${how}: ${last}`, stderr: stderr.trim() }
    }
    return answer
  }

  /**
   * Returns nothing where the person says yes to `question`, or else the line
   * that asks, ending the run.
   */
  private async refused(ask: Step, question: string): Promise<End | undefined> {
    if (!this.asks) return { ...ask, exit: EXITS.asking }
    this.emit(ask)
    if (await this.asks(question)) return
    return { ...ask, exit: EXITS.asking, say: 'Nothing is written without a yes.', show: undefined }
  }

  /**
   * Checks each later write it can without sending it, and ends a rehearsal.
   */
  private async rehearse({ head, named, version }: Found, states: readonly State[]): Promise<End> {
    const pushes = await stdoutOf(this.called, ['api', this.project.repository, '--jq', '.permissions.push'])
    const allowed =
      pushes === 'true'
        ? this.passed('publish', 'permission', 'The signed-in account may write releases and milestones.')
        : this.blocked('publish', 'permission', 'The signed-in account may not write to the repository.')
    this.emit(allowed)
    const publishing = `Would publish the draft of ${version} at ${shortOf(head)}.`
    this.emit({ say: publishing, stage: 'publish', state: 'skip', step: 'draft' })
    this.skipConfirms()
    const line = this.project.lineOf(version)
    const milestone = await this.milestoneOf(line)
    const items = this.options.deferOpen ? (await this.openItems(version)).length : 0
    const moving = items ? `${plural(items, 'open item')} would move and ` : ''
    const say =
      milestone?.state === 'open'
        ? `After publishing, ${moving}milestone ${line} would close.`
        : 'After publishing, no milestone would close.'
    this.skipMilestone(say)
    let planned: State[] = []
    if (named !== version) {
      const owed = `${this.project.branch} already names ${named}, so no version bump is owed.`
      this.emit(this.passed('rollover', 'bump', owed))
    } else if (this.next) {
      planned = await this.planned(this.next)
    } else {
      const owed = 'The version bump would be owed: run mise release --next <version>.'
      this.emit({ say: owed, stage: 'rollover', state: 'skip', step: 'bump' })
    }
    return this.rehearsed([...states, allowed.state, ...planned])
  }

  private rehearsed(states: readonly State[]): End {
    const count = states.filter(state => state === 'block').length
    if (count) {
      const say = `The rehearsal found ${plural(count, 'block')} and sent nothing.`
      return this.blockedEnd('publish', 'press', say)
    }
    if (states.includes('wait')) {
      return this.waiting('publish', 'press', 'The rehearsal waits on GitHub, so run it again.')
    }
    return {
      exit: EXITS.waiting,
      say: 'The rehearsal passed and sent nothing.',
      stage: 'publish',
      state: 'skip',
      step: 'press'
    }
  }

  /**
   * Closes the milestone of a minor line's first release, moving its open items
   * first under `--defer-open`, and returns the line a run stops on. A release
   * found already published takes these writes only once a person says yes or
   * `--publish` names its commit, where moving items also takes
   * `--approve-notes` with the digest of its notes and those items. The run that
   * publishes moves no item where the open ones differ from those approved. A
   * line stopping on open items lists them, and the command it names carries
   * their digest.
   */
  private async rollover({ head, named, published, version }: Found): Promise<End | undefined> {
    const line = this.project.lineOf(version)
    this.stage = 'rollover'
    const milestone = await this.milestoneOf(line)
    if (!milestone) {
      const say = line ? `No milestone ${line} exists, so none closes.` : 'A patch has no milestone to close.'
      this.skipMilestone(say)
      return
    }
    if (milestone.state === 'closed') {
      this.emit(this.passed('rollover', 'milestone', `Milestone ${line} is closed.`))
      return
    }
    const items = await this.openItems(version)
    const next = await this.nextMilestone(version)
    const open = plural(items.length, 'open item')
    const listed = listOf(items)
    const digest = digestOf(version, published?.body ?? this.body, listed)
    const show = items.length ? [{ markdown: listed, title: 'Open items deferred' }] : undefined
    if (items.length) this.approved = digest
    if (items.length && !this.options.deferOpen) {
      return {
        ...this.blockedEnd(
          'rollover',
          'milestone',
          this.bumpOwing(`Milestone ${line} holds ${open}.`, named, version, ['--defer-open'])
        ),
        offers: [{ args: ['--defer-open'], say: `Defer ${open} from ${line}.` }],
        show
      }
    }
    if (this.options.dryRun) {
      this.skipMilestone(`Milestone ${line} would close.`)
      return
    }
    const target = next ? `to ${next.title}` : 'out of every milestone'
    if (!published && items.length && listed !== this.deferred) {
      const say = `The open items of milestone ${line} changed while ${version} published, so run again.`
      return { ...this.blockedEnd('rollover', 'milestone', this.bumpOwing(say, named, version)), show }
    }
    const unseen = items.length > 0 && this.options.approveNotes !== digest
    if (published && (this.options.publish !== head || unseen)) {
      const act = items.length ? `Move ${open} ${target} and close milestone ${line}` : `Close milestone ${line}`
      const refused = await this.refused(
        {
          approval: [
            ...(items.length ? ['--approve-notes', digest] : []),
            '--publish',
            head,
            ...(items.length ? ['--defer-open'] : []),
            ...(this.next ? ['--next', this.next] : [])
          ],
          say: `${act} for the published ${version}.`,
          show,
          stage: 'rollover',
          state: 'ask',
          step: 'milestone'
        },
        `${act}?`
      )
      if (refused) return { ...refused, say: this.bumpOwing(refused.say, named, version) }
    }
    if (items.length) {
      const say = `Moving ${open} ${target}.`
      this.emit({ say, stage: 'rollover', state: 'run', step: 'deferred' })
      const body = published?.body ?? this.body
      for (const [moved, { number }] of items.entries()) {
        this.approved = digestOf(version, body, listOf(items.slice(moved)))
        await this.patch(`issues/${number}`, '-F', `milestone=${next?.number ?? 'null'}`)
      }
      this.approved = undefined
      this.emit(this.passed('rollover', 'deferred', `Moved ${open} ${target}.`))
    }
    this.emit({ say: `Closing milestone ${line}.`, stage: 'rollover', state: 'run', step: 'milestone' })
    await this.patch(`milestones/${milestone.number}`, '-f', 'state=closed')
    this.emit(this.passed('rollover', 'milestone', `Milestone ${line} is closed.`))
  }

  private async runsCheck({ head }: Found, step: 'ci' | 'draft-workflow'): Promise<Step> {
    const subjectOf = (listed: Run[], article = 'The') =>
      step === 'ci'
        ? new Intl.ListFormat('en').format(listed.map(run => run.workflowName))
        : `${article} ${this.project.draftName} workflow`
    const short = shortOf(head)
    let runs = await this.runsOf(head, step)
    let pending = runs.filter(run => run.status !== 'completed')
    if (pending.length && !this.options.noWait) {
      const say = `Waiting for ${subjectOf(pending, 'the')} on ${short}.`
      this.emit({ say, stage: 'preflight', state: 'wait', step, url: pending[0]!.url })
      for (const { databaseId } of pending) {
        await this.gh(['run', 'watch', String(databaseId), '--exit-status'])
      }
      runs = await this.runsOf(head, step)
      pending = runs.filter(run => run.status !== 'completed')
    }
    const failed = runs.find(run => run.status === 'completed' && !PASSING.has(run.conclusion))
    if (failed) {
      const say = `${subjectOf([failed])} failed on ${short}.`
      return { ...this.blocked('preflight', step, say), url: failed.url }
    }
    if (pending.length || (step === 'draft-workflow' && !runs.length)) {
      const verb = step === 'ci' && pending.length > 1 ? 'have' : 'has'
      const say = `${subjectOf(pending)} ${verb} not finished on ${short}.`
      return { say, stage: 'preflight', state: 'wait', step, url: pending[0]?.url }
    }
    const say = runs.length ? `${subjectOf(runs)} passed on ${short}.` : `No other workflow ran on ${short}.`
    return this.passed('preflight', step, say)
  }

  /**
   * The latest run on `head` of the draft workflow, or of each other workflow.
   */
  private async runsOf(head: string, step: 'ci' | 'draft-workflow') {
    const list = async (...flags: string[]) => {
      const args = ['run', 'list', '--commit', head, '--limit', '100', '--json', RUN_FIELDS, ...flags]
      const runs = await jsonOf<Run[]>(this.called, args)
      return Array.from(Map.groupBy(runs, run => run.workflowName).values(), ([latest]) => latest!)
    }
    const drafting = await list('--workflow', this.project.draftWorkflow)
    if (step === 'draft-workflow') return drafting
    const names = new Set(drafting.map(run => run.workflowName))
    return (await list()).filter(run => !names.has(run.workflowName))
  }

  /**
   * Sends `body` to the list at `path` under the repository and returns what
   * GitHub answers.
   */
  private async send<T>(method: 'PATCH' | 'POST', path: string, body: object) {
    const args = ['api', '--method', method, `${this.project.repository}/${path}`, '--input', '-']
    const answer = await this.called(args, JSON.stringify(body))
    return JSON.parse(outputOf(answer, ['gh', ...args])) as T
  }

  /**
   * The one of `shipped` published at `commit`, which its tag names where it was
   * published at a branch.
   */
  private async shippedAt(commit: string, shipped: ListedRelease[]) {
    for (const release of shipped) {
      const version = release.tag_name.slice(this.project.tagPrefix.length)
      if (!this.project.versionForm.test(version)) continue
      const target = release.target_commitish
      if ((SHA.test(target) ? target : await this.commitOf(version)) === commit) return release
    }
  }

  private skipConfirms() {
    for (const { step } of this.project.confirms) {
      const say = `Would run the ${step} step once the tag is read back.`
      this.emit({ say, stage: 'confirm', state: 'skip', step })
    }
  }

  private skipMilestone(say: string) {
    this.emit({ say, stage: 'rollover', state: 'skip', step: 'milestone' })
  }

  /**
   * The line that ends a run whose checks hold it back.
   */
  private stopped(states: State[], version: string): End | undefined {
    const count = states.filter(state => state === 'block').length
    if (count) {
      const verb = count === 1 ? 'check blocks' : 'checks block'
      const say = `${count} ${verb} the release of ${version}.`
      return this.blockedEnd('preflight', 'checks', say)
    }
    if (states.includes('wait')) {
      return this.waiting('preflight', 'checks', `The release of ${version} waits on GitHub, so run again.`)
    }
  }

  /**
   * Takes one step confirming the release, watching each run it waits for at a
   * terminal or without `--json`, once each, then asking a person whether to
   * look again, and returns the line a run stops on.
   */
  private async taken(confirmation: Confirmation, commit: string, version: string): Promise<End | undefined> {
    const { pass, step } = confirmation
    const atOnce = this.options.noWait || (this.options.json && !this.confirm)
    const watched = new Set<number>()
    this.emit({ say: `Running the ${step} step.`, stage: 'confirm', state: 'run', step })
    for (;;) {
      const verdict = await this.verdictOf(confirmation, commit, version)
      if (verdict.state === 'done') {
        this.emit(this.passed('confirm', step, pass))
        return
      }
      if (verdict.state === 'failed') {
        const why = sentenceOf(oneLineOf(verdict.why))
        const say =
          `${version} is released, but the ${step} step failed: ${why} ` +
          `Once it can pass, finish with ${this.command()}.`
        return { exit: EXITS.owed, say, stage: 'confirm', state: 'fail', step }
      }
      const { for: awaited, runId, url } = verdict
      const unwatched = runId !== undefined && !watched.has(runId)
      if (!atOnce && (unwatched || this.asks)) {
        this.emit({ say: `Waiting for ${awaited}.`, stage: 'confirm', state: 'wait', step, url })
        if (unwatched) {
          watched.add(runId)
          await this.gh(['run', 'watch', String(runId), '--exit-status'])
          continue
        }
        if (await this.asks?.('Look again?')) continue
      }
      const owing = `${version} is released, and the ${step} step waits for ${awaited}.`
      const say = `${owing} Finish with ${this.command()}.`
      return { ...this.waiting('confirm', step, say), url }
    }
  }

  private tagFor(version: string) {
    return `${this.project.tagPrefix}${version}`
  }

  private titleOf(next: string) {
    return `Number the next release \`${next}\``
  }

  /**
   * Asks `confirmation` once, handing it a temporary folder of its own to run
   * commands in, and answers failed where it throws.
   */
  private async verdictOf({ verdict }: Confirmation, commit: string, version: string): Promise<Verdict> {
    const folder = await realpath(await mkdtemp(join(tmpdir(), 'release-confirm-')))
    const run = async (command: string[]) => {
      const [program = '', ...args] = command
      return this.recorded(program, args, await (this.hands.shell ?? shellOf)(command, folder))
    }
    try {
      return await verdict({ commit, gh: this.called, run, tag: this.tagFor(version), version })
    } catch (error) {
      return { state: 'failed', why: this.causeOf(error) }
    } finally {
      await rm(folder, { force: true, recursive: true })
    }
  }

  private async versionCheck({ head, version }: Found): Promise<Step> {
    const source = `${this.project.manifest} on ${this.project.branch}`
    if (!this.project.versionForm.test(version)) {
      const say = `${source} names ${version}, which is not in the form a version takes here.`
      return this.blocked('preflight', 'version', say)
    }
    const tag = this.tagFor(version)
    const drafts = (await this.project.releases(this.called)).filter(release => release.draft)
    if (drafts.length && !drafts.some(release => release.tag_name === tag)) {
      const say = `The draft is ${drafts[0]!.tag_name}, while ${source} names ${version}.`
      return this.blocked('preflight', 'version', say)
    }
    const tagged = await this.commitOf(version)
    return tagged && tagged !== head
      ? this.blocked('preflight', 'version', `The tag ${tag} already exists at ${shortOf(tagged)}.`)
      : this.passed('preflight', 'version', `${source} names ${version}.`)
  }

  private waiting(stage: Stage, step: string, say: string): End {
    return { exit: EXITS.waiting, say, stage, state: 'wait', step }
  }

  private async walk(): Promise<End> {
    const found = await this.find()
    const { head, named, published, version } = found
    this.emit({
      ...this.passed('init', 'plan', `Releasing ${version} at ${shortOf(head)}.`),
      head,
      stages: STAGES,
      version
    })
    const { next: given, publish } = this.options

    // A merged bump leaves the release branch naming `next`, with no release of it
    if (!published && given === named) {
      const issue = await this.bumpIssue(given)
      const pull = issue && (await this.bumpPull(`${issue.number}/${BUMP_SLUG}`))
      if (pull?.merged_at) {
        const say = `${pull.html_url} is merged, so ${this.project.branch} names ${given}.`
        this.emit({ ...this.passed('rollover', 'next-release', say), url: pull.html_url })
        return this.done(`Nothing is owed, and releasing ${given} takes a --next above it.`)
      }
    }
    this.next = given
    if (published) {
      this.released = { head, named, version }
      this.approved = this.options.approveNotes
    }
    const ask = this.options.json || this.options.dryRun ? undefined : this.hands.ask
    const bumping = named === version && (given !== undefined || ask !== undefined)
    const open = bumping ? await this.openBump(version) : undefined
    if (given === undefined && named === version && ask) {
      const offered = open?.next ?? patchOf(version)
      this.next = (await ask(`What will the next version be? [${offered}]`)) || offered
    }
    if (this.next !== undefined) {
      const second =
        open && open.next !== this.next
          ? `${open.url} is open to number ${open.next}, so pass --next ${open.next} or close it.`
          : undefined
      const why = (await this.refusal(this.next, version, named)) ?? second
      if (why) {
        this.next = second ? open!.next : undefined
        return published
          ? { ...this.blocked('preflight', 'next', this.later(version, why)), exit: EXITS.owed }
          : this.blockedEnd('preflight', 'next', `${why} Nothing was written.`)
      }
      this.emit(this.passed('preflight', 'next', `The next version is ${this.next}.`))
    }
    if (published) {
      if (publish && publish !== head) {
        const say = `${version} is published at ${shortOf(head)} rather than ${shortOf(publish)}.`
        return { ...this.blockedEnd('confirm', 'tag', say), url: published.html_url }
      }
      this.emit(this.passed('preflight', 'draft', `${version} is already published.`))
      this.emit(this.passed('review', 'notes', `The notes of ${version} are published.`))
      this.emit(this.pressed(head, published.html_url, version))
    } else {
      if (publish && publish !== head) return this.moved(publish, head)
      const held = await this.prepare(found)
      if (held) return held
    }
    return this.finish(found)
  }
}

/**
 * Runs one release from the command line's `args` and returns its exit code,
 * writing JSON Lines under `--json` and text for a person otherwise.
 */
export const release = async (
  args: string[],
  gh: Gh,
  git: Gh,
  log: (text: string) => void,
  project: Project,
  root: string,
  confirm?: Confirm,
  hands?: Hands
): Promise<number> => {
  const json = args.includes('--json')
  const write = (line: Line) => log(json ? JSON.stringify(line) : textOf(line))
  let options: Options
  try {
    options = optionsOf(args)
  } catch (error) {
    const say = `${messageOf(error).split(/\.\s/)[0]}.`
    write({ exit: EXITS.usage, say, stage: 'init', state: 'fail', step: 'arguments', v: 1 })
    return EXITS.usage
  }
  return new Release(options, gh, git, write, project, root, confirm, hands).run()
}
