import { configDefaults, defineConfig } from 'vitest/config'

import { cacheDir, repoRoot } from '../lib/site/paths.ts'

/**
 * The suite of the scripts under `.github/scripts/`, which runs under Bun.
 */
export default defineConfig({
  cacheDir: cacheDir(import.meta.url, 'vitest-scripts'),
  test: {
    allowOnly: false,
    dir: repoRoot(import.meta.url),
    expect: { requireAssertions: true },
    forceRerunTriggers: [
      ...configDefaults.forceRerunTriggers,
      '**/.github/PULL_REQUEST_TEMPLATE.md',
      '**/.github/labels.toml',
      '**/.github/workflows/draft.yml',
      '**/.mise/tasks/repo/release',
      '**/pyproject.toml',
      '**/tests/scripts/fixtures/**'
    ],
    include: ['tests/scripts/**/*.test.ts'],
    pool: 'threads',
    reporters: process.env.GITHUB_ACTIONS ? ['default', ['github-actions', { jobSummary: { enabled: false } }]] : ['default'],
    restoreMocks: true,
    sequence: { shuffle: true },
    unstubEnvs: true,
    unstubGlobals: true
  }
})
