/**
 * What this repository sets for `release.ts`, whose run it starts: the version
 * `pyproject.toml` names on `main`, the form a version takes and the prefix its
 * tag carries, the draft workflow and its name, whether Dependabot alerts are
 * read, the milestone each minor line closes, the releases a run reads, and the
 * words and command of the pull request that numbers the next release, which
 * merges on its own.
 */
import { ghOf, jsonOf } from './gh.ts'
import * as release from './release.ts'

/**
 * The repository as `gh api` addresses it.
 */
const REPOSITORY = 'repos/{owner}/{repo}'

export const PROJECT: release.Project = {
  branch: 'main',
  checks: [],
  confirms: [],
  draftName: 'Draft',
  draftWorkflow: 'draft.yml',
  manifest: 'pyproject.toml',
  readsAlerts: true,
  repository: REPOSITORY,
  tagPrefix: '',
  versionForm: /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/u,
  versionIn: (manifest) => (Bun.TOML.parse(manifest) as { project: { version: string } }).project.version,

  bump: {
    auto: true,
    command: (next) => ['mise', 'run', 'bump', next],
    label: '🗜️ build',
    template: '.github/PULL_REQUEST_TEMPLATE.md',

    body: (next) =>
      [
        'The version `main` names has published, so the `♟️ Draft` workflow fails on every push. ' +
          `Moving the version to \`${next}\` lets it open the next draft.`,
        '',
        '### Requirements',
        '',
        `1. Move \`[project].version\` in \`pyproject.toml\`, then in \`uv.lock\`, to \`${next}\``,
        '2. Change nothing else'
      ].join('\n'),

    commit: (next) => `chore(build): bump version to ${next}\n\n- Move the version in \`pyproject.toml\` and \`uv.lock\` to ${next}`,

    sections: (next) => ({
      'Quick Summary': `Numbers the next release \`${next}\`, so no change lands under a version already published.`,
      'Key Changes': `- \`pyproject.toml\` and \`uv.lock\` name \`${next}\`, so the next draft release carries that version.`
    })
  },

  lineOf: (version) => {
    const [major, minor, patch] = partsOf(version)
    return patch === 0 ? `${major}.${minor}` : undefined
  },

  nextLineOf: (version) => {
    const [major, minor] = partsOf(version)
    return `${major}.${minor + 1}`
  },

  // A published release that a later one followed is finished, so only the newest is read.
  releases: async (gh) => {
    const args = ['api', '--paginate', '--slurp', `${REPOSITORY}/releases`]
    const listed = (await jsonOf<release.ListedRelease[][]>(gh, args)).flat()
    const newest = listed.find((each) => !each.draft)
    return listed.filter((each) => each.draft || each === newest)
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
    release.confirmOf(),
    { ask: release.askOf() }
  )
}
