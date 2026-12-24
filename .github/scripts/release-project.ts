/**
 * What this repository sets for `release.ts`, whose run it starts: the version
 * `pyproject.toml` names on `main`, the form a version takes and the prefix its
 * tag carries, the draft workflow and its name, whether Dependabot alerts are
 * read, the milestone each minor line closes, and the releases a run reads.
 */
import { ghOf, jsonOf, stdoutOf } from './gh.ts'
import * as release from './release.ts'

/**
 * The repository as `gh api` addresses it.
 */
const REPOSITORY = 'repos/{owner}/{repo}'

export const PROJECT: release.Project = {
  branch: 'main',
  checks: [],
  draftName: 'Draft',
  draftWorkflow: 'draft.yml',
  manifest: 'pyproject.toml',
  readsAlerts: true,
  repository: REPOSITORY,
  tagPrefix: '',
  versionForm: /^\d+\.\d+\.\d+$/,

  bumpNote: version =>
    `Move the version past ${version} with mise bump patch, minor, or major on the next issue branch.`,

  lineOf: version => {
    const [major, minor, patch] = partsOf(version)
    return patch === 0 ? `${major}.${minor}` : undefined
  },

  nextLineOf: version => {
    const [major, minor] = partsOf(version)
    return `${major}.${minor + 1}`
  },

  // A published release that a later one followed is finished, so only the newest is read.
  releases: async gh => {
    const args = ['api', '--paginate', '--slurp', `${REPOSITORY}/releases`]
    const listed = (await jsonOf<release.ListedRelease[][]>(gh, args)).flat()
    const newest = listed.find(each => !each.draft)
    return listed.filter(each => each.draft || each === newest)
  },

  version: async (gh, ref) => {
    const args = [
      'api',
      '-H',
      'Accept: application/vnd.github.raw+json',
      `${REPOSITORY}/contents/pyproject.toml?ref=${ref}`
    ]
    return (Bun.TOML.parse(await stdoutOf(gh, args)) as { project: { version: string } }).project.version
  }
}

/**
 * The major, minor, and patch numbers of `version`.
 */
const partsOf = (version: string) => version.split('.').map(Number) as [number, number, number]

if (import.meta.main) {
  process.exitCode = await release.release(
    process.argv.slice(2),
    ghOf,
    release.gitOf('.'),
    console.log,
    PROJECT,
    '.',
    release.confirmOf()
  )
}
