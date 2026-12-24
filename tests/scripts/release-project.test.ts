import { join } from 'node:path'

import { describe, expect, it, vi } from 'vitest'

import type { Gh }     from '../../.github/scripts/gh.ts'
import { PROJECT }     from '../../.github/scripts/release-project.ts'
import type * as release from '../../.github/scripts/release.ts'
import * as github     from './common/github.ts'
import { ROOT }        from './common/root.ts'

const textOf = (path: string) => Bun.file(join(ROOT, path)).text()

const listedOf = (tag_name: string, draft = true) => ({ draft, tag_name }) as release.ListedRelease

describe('the record', () => {
  it.each<[keyof release.Project, unknown]>([
    ['branch', 'main'],
    ['checks', []],
    ['confirms', []],
    ['draftName', 'Draft'],
    ['draftWorkflow', 'draft.yml'],
    ['manifest', 'pyproject.toml'],
    ['readsAlerts', true],
    ['repository', 'repos/{owner}/{repo}'],
    ['tagPrefix', '']
  ])('sets %s', (field, value) => {
    expect(PROJECT[field]).toEqual(value)
  })

  it('names a draft workflow the repository holds under the name it prints', async () => {
    expect(await textOf(`.github/workflows/${PROJECT.draftWorkflow}`)).toContain(`\nname: ♟️ ${PROJECT.draftName}\n`)
  })

  it('reads the version of the project table of the tracked manifest', async () => {
    expect(PROJECT.versionIn('[tool.other]\nversion = "9.9.9"\n\n[project]\nversion = "0.2.1"\n')).toBe('0.2.1')
    expect(PROJECT.versionIn(await textOf(PROJECT.manifest))).toMatch(PROJECT.versionForm)
  })

  it.each([
    ['0.2.1', true],
    ['10.0.0', true],
    ['0.2.01', false],
    ['01.2.0', false],
    ['1.02.0', false],
    ['v0.2.1', false],
    ['0.2', false],
    ['0.2.1-rc.1', false]
  ])('takes %s as a version: %s', (version, taken) => {
    expect(PROJECT.versionForm.test(version)).toBe(taken)
  })

  it.each([
    ['0.2.0', '0.2', '0.3'],
    ['1.4.1', undefined, '1.5']
  ])('reads the milestone lines of %s', (version, line, next) => {
    expect([PROJECT.lineOf(version), PROJECT.nextLineOf(version)]).toEqual([line, next])
  })

  it('reads each draft beside the newest published release alone', async () => {
    const releases = [listedOf('0.3.0'), listedOf('0.2.1', false), listedOf('0.2.2'), listedOf('0.2.0', false)]
    const gh = vi.fn<Gh>(() => Promise.resolve(github.found([releases.slice(0, 2), releases.slice(2)])))
    const listed = await PROJECT.releases(gh)
    expect(listed.map((each) => each.tag_name)).toEqual(['0.3.0', '0.2.1', '0.2.2'])
    expect(gh.mock.calls).toEqual([[['api', '--paginate', '--slurp', 'repos/{owner}/{repo}/releases']]])
  })
})

describe('the bump', () => {
  it('merges on its own', () => {
    expect(PROJECT.bump.auto).toBe(true)
  })

  it('moves the version through the bump task', () => {
    expect(PROJECT.bump.command('0.2.1')).toEqual(['mise', 'run', 'bump', '0.2.1'])
  })

  it('takes the milestone of its line, so a patch takes none', () => {
    expect(PROJECT.bump.milestoneOf).toBeUndefined()
  })

  it('labels the issue with a label the registry declares', async () => {
    expect(PROJECT.bump.label).toBe('🗜️ build')
    const { labels } = Bun.TOML.parse(await textOf('.github/labels.toml')) as { labels: { name: string }[] }
    expect(labels.map((each) => each.name)).toContain(PROJECT.bump.label)
  })

  it('writes each section under a heading the pull request template has', async () => {
    expect(PROJECT.bump.template).toBe('.github/PULL_REQUEST_TEMPLATE.md')
    const template = await textOf(PROJECT.bump.template)
    for (const heading of Object.keys(PROJECT.bump.sections('0.2.1'))) expect(template).toContain(` ${heading}\n`)
  })

  it('opens the issue on two sentences over its requirements', () => {
    expect(PROJECT.bump.body('0.2.1').split('\n')).toEqual([
      'The version `main` names has published, so the `♟️ Draft` workflow fails on every push. ' +
        'Moving the version to `0.2.1` lets it open the next draft.',
      '',
      '### Requirements',
      '',
      '1. Move `[project].version` in `pyproject.toml`, then in `uv.lock`, to `0.2.1`',
      '2. Change nothing else'
    ])
  })

  it('commits under the build scope, naming the files moved', () => {
    expect(PROJECT.bump.commit('0.2.1')).toBe(
      'chore(build): bump version to 0.2.1\n\n- Move the version in `pyproject.toml` and `uv.lock` to 0.2.1'
    )
  })

  it('fills the sections of the pull request with the next version', () => {
    expect(PROJECT.bump.sections('0.2.1')).toEqual({
      'Key Changes': '- `pyproject.toml` and `uv.lock` name `0.2.1`, so the next draft release carries that version.',
      'Quick Summary': 'Numbers the next release `0.2.1`, so no change lands under a version already published.'
    })
  })
})
