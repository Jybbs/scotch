import { defineConfig } from 'vitest/config'

import { cacheDir, repoRoot } from '../lib/site/paths.ts'

/** The suite of the scripts under `.github/scripts/`, which runs under Bun. */
export default defineConfig({
  cacheDir: cacheDir(import.meta.url, 'vitest-scripts'),
  test: {
    allowOnly: false,
    dir: repoRoot(import.meta.url),
    expect: { requireAssertions: true },
    include: ['tests/scripts/**/*.test.ts'],
    pool: 'threads',
    restoreMocks: true,
    unstubEnvs: true,
    unstubGlobals: true
  }
})
