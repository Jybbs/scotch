/**
 * Runs the release of the version a project's manifest names on its release
 * branch, one reported step at a time, from the checks ahead of publishing its
 * draft to the writes that follow. Every GitHub read and write goes through
 * `gh`, and a run walks the stages from the first, reading from GitHub what an
 * earlier run finished. The draft publishes only where a person approves its
 * notes and its commit, at a terminal or through `--approve-notes` and
 * `--publish`. What one repository sets for itself arrives as a `Project`.
 */
import { closeSync, mkdirSync, openSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { createInterface } from 'node:readline/promises'
import { parseArgs } from 'node:util'
import { dlopen } from 'bun:ffi'

import { $ } from 'bun'

import { type Answer, type Gh, answerOf, jsonOf, notFound, outputOf, stdoutOf } from './gh.ts'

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

type End = Step & { exit: number }

interface Found {
  head: string
  named: string
  version: string
  published?: ListedRelease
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
  noWait?: boolean
  publish?: string
}

/**
 * What one repository sets for its releases.
 */
export interface Project {
  branch: string
  bumpNote: (version: string) => string
  checks: readonly Check[]
  draftName: string
  draftWorkflow: string
  lineOf: (version: string) => string | undefined
  manifest: string
  nextLineOf: (version: string) => string
  readsAlerts: boolean
  releases: (gh: Gh) => Promise<ListedRelease[]>
  repository: string
  tagPrefix: string
  version: (gh: Gh, ref: string) => Promise<string>
  versionForm: RegExp
}

interface Run {
  conclusion: string
  databaseId: number
  status: string
  url: string
  workflowName: string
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

const EXITS = {
  asking: 11,
  blocked: 10,
  done: 0,
  error: 1,
  moved: 12,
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

const digestOf = (...approved: string[]) =>
  new Bun.CryptoHasher('sha256').update(JSON.stringify(approved)).digest('hex')

const listOf = (items: Item[]) => items.map(({ number, title }) => `- #${number} ${title}`).join('\n')

const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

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
    noWait: values['no-wait'],
    publish: values.publish
  }
}

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? '' : 's'}`

const shortOf = (sha: string) => sha.slice(0, 7)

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
 * A `confirm` asking through `output` and reading `input`, or none where either
 * is not a terminal, so piped text never answers.
 */
export const confirmOf = (
  input: NodeJS.ReadableStream & { isTTY?: boolean } = process.stdin,
  output: NodeJS.WritableStream & { isTTY?: boolean } = process.stdout
): Confirm | undefined =>
  input.isTTY && output.isTTY
    ? async question => {
        const terminal = createInterface({ input, output })
        const answer = await terminal.question(`${question} [y/N] `)
        terminal.close()
        return /^y(es)?$/i.test(answer.trim())
      }
    : undefined

/**
 * Runs `git` with `args` in the folder `root`, never throwing on a failed call.
 */
export const gitOf =
  (root: string): Gh =>
  async args =>
    answerOf(await $`git ${args}`.cwd(root).nothrow().quiet())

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
  private deferred = ''
  private failed?: { say: string; stderr: string }
  private running?: string
  private stage: Stage = 'init'

  constructor(
    readonly options: Options,
    readonly gh: Gh,
    readonly git: Gh,
    readonly write: (line: Line) => void,
    readonly project: Project,
    readonly root: string,
    readonly confirm?: Confirm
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

  private blocked(stage: Stage, step: string, say: string): Step {
    return { say, stage, state: 'block', step }
  }

  private blockedEnd(stage: Stage, step: string, say: string): End {
    return { ...this.blocked(stage, step, say), exit: EXITS.blocked }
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
    const message = messageOf(error)
    const say = this.failed && message.includes(this.failed.stderr) ? this.failed.say : message
    return {
      exit: EXITS.error,
      say: say.trim().replace(/\s*\n\s*/g, '; '),
      stage: this.stage,
      state: 'fail',
      step: this.running ?? 'error'
    }
  }

  /**
   * Finds the release this run is about, which is a published one whose
   * milestone is still open, or else the version the manifest names on the
   * release branch.
   */
  private async find(): Promise<Found> {
    const [releases, head, milestones] = await Promise.all([
      this.project.releases(this.called),
      this.head(),
      this.milestones()
    ])
    const named = await this.project.version(this.called, head)
    const { tagPrefix } = this.project
    const versionOf = (tag: string) => tag.slice(tagPrefix.length)
    const shipped = releases.filter(release => !release.draft && release.tag_name.startsWith(tagPrefix))
    const published =
      shipped.find(({ tag_name }) => {
        const line = this.project.lineOf(versionOf(tag_name))
        return milestones.some(({ state, title }) => state === 'open' && title === line)
      }) ?? shipped.find(release => release.tag_name === this.tagFor(named))
    if (!published) return { head, named, version: named }
    const { tag_name, target_commitish: target } = published
    const version = versionOf(tag_name)
    const commit = SHA.test(target) ? target : ((await this.commitOf(version)) ?? head)
    return { head: commit, named, published, version }
  }

  /**
   * Reads the tag back and makes the writes that follow publishing.
   */
  private async finish(found: Found): Promise<End> {
    const { head, named, published, version } = found
    const tag = this.tagFor(version)
    this.stage = 'confirm'
    const tagged = await this.commitOf(version)
    if (!tagged) return this.waiting('confirm', 'tag', `The tag ${tag} can't be read yet, so run again.`)
    const target = published?.target_commitish ?? head
    const expected = SHA.test(target) ? target : tagged
    if (tagged !== expected) {
      const say = `The tag ${tag} is at ${shortOf(tagged)} rather than ${shortOf(expected)}.`
      return this.blockedEnd('confirm', 'tag', say)
    }
    this.emit(this.passed('confirm', 'tag', `The tag ${tag} is at ${shortOf(tagged)}.`))
    const held = await this.rollover(found)
    if (held) return held
    const bump =
      named === version
        ? this.project.bumpNote(version)
        : `${this.project.branch} already names ${named}, so no version bump is owed.`
    this.emit(this.passed('rollover', 'bump', bump))
    return this.options.dryRun
      ? this.rehearsed([])
      : {
          ...this.passed('done', 'release', `${version} is released and nothing is left to do.`),
          exit: EXITS.done
        }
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
    const published = (await this.project.releases(this.called)).find(
      release => !release.draft && release.tag_name === tag
    )
    if (!published) throw new Error(`GitHub still shows ${version} as a draft.`)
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
  private async rehearse({ version }: Found, states: readonly State[]): Promise<End> {
    const pushes = await stdoutOf(this.called, ['api', this.project.repository, '--jq', '.permissions.push'])
    const allowed =
      pushes === 'true'
        ? this.passed('publish', 'permission', 'The signed-in account may write releases and milestones.')
        : this.blocked('publish', 'permission', 'The signed-in account may not write to the repository.')
    this.emit(allowed)
    const line = this.project.lineOf(version)
    const milestone = await this.milestoneOf(line)
    const say =
      milestone?.state === 'open'
        ? `After publishing, milestone ${line} would close.`
        : 'After publishing, no milestone would close.'
    this.skipMilestone(say)
    return this.rehearsed([...states, allowed.state])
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
   * publishes moves no item where the open ones differ from those approved.
   */
  private async rollover({ head, published, version }: Found): Promise<End | undefined> {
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
    if (items.length && !this.options.deferOpen) {
      return {
        ...this.blockedEnd('rollover', 'milestone', `Milestone ${line} holds ${open}.`),
        offers: [{ args: ['--defer-open'], say: `Defer ${open} from ${line}.` }]
      }
    }
    if (this.options.dryRun) {
      this.skipMilestone(`Milestone ${line} would close.`)
      return
    }
    const target = next ? `to ${next.title}` : 'out of every milestone'
    const listed = listOf(items)
    if (!published && items.length && listed !== this.deferred) {
      const say = `The open items of milestone ${line} changed while ${version} published, so run again.`
      return this.blockedEnd('rollover', 'milestone', say)
    }
    const digest = published && digestOf(version, published.body, listed)
    const unseen = items.length > 0 && this.options.approveNotes !== digest
    if (digest && (this.options.publish !== head || unseen)) {
      const act = items.length ? `Move ${open} ${target} and close milestone ${line}` : `Close milestone ${line}`
      const refused = await this.refused(
        {
          approval: [...(items.length ? ['--approve-notes', digest] : []), '--publish', head],
          say: `${act} for the published ${version}.`,
          show: items.length ? [{ markdown: listed, title: 'Open items deferred' }] : undefined,
          stage: 'rollover',
          state: 'ask',
          step: 'milestone'
        },
        `${act}?`
      )
      if (refused) return refused
    }
    if (items.length) {
      const say = `Moving ${open} ${target}.`
      this.emit({ say, stage: 'rollover', state: 'run', step: 'deferred' })
      for (const { number } of items) {
        await this.patch(`issues/${number}`, '-F', `milestone=${next?.number ?? 'null'}`)
      }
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

  private tagFor(version: string) {
    return `${this.project.tagPrefix}${version}`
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
    const { head, published, version } = found
    this.emit({
      ...this.passed('init', 'plan', `Releasing ${version} at ${shortOf(head)}.`),
      head,
      stages: STAGES,
      version
    })
    const { publish } = this.options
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
  confirm?: Confirm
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
  return new Release(options, gh, git, write, project, root, confirm).run()
}
