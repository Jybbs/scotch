import path from 'node:path'

import { configDefaults, defineConfig } from 'vitest/config'

import { identityPlugin }     from '../lib/identity/sheet.ts'
import { projectFacts }       from '../lib/site/manifest.ts'
import { cacheDir, repoRoot } from '../lib/site/paths.ts'

const { gate } = projectFacts(import.meta.url)
const root     = repoRoot(import.meta.url)

/** Files whose mocks, fake timers, or mounted apps leak into the next file of a shared worker. */
const isolated = [
  'tests/site/lib/markdown/terms.test.ts',
  'tests/site/theme/components/data/**/*.test.ts',
  'tests/site/theme/components/viewer/tool/**/*.test.ts'
]

export default defineConfig({
  cacheDir : cacheDir(import.meta.url, 'vitest'),
  plugins  : [identityPlugin()],
  server   : { fs: { allow: [root] } },
  test     : {
    dir                 : root,
    expect              : { requireAssertions: true },
    forceRerunTriggers  : [
      ...configDefaults.forceRerunTriggers,
      '**/.github/README.md',
      '**/docs/assets/**',
      '**/docs/bun.lock',
      '**/docs/pages/**',
      '**/docs/public/**',
      '**/pyproject.toml',
      '**/rust/**',
      '**/src/scotch/sources/sources.toml',
      '**/tests/site/lib/games/fixtures/**',
      '**/tsconfig*.json'
    ],
    fsModuleCachePath   : cacheDir(import.meta.url, 'vitest/modules'),
    pool                : 'threads',
    projects            : [
      { extends: true, test: { include: ['tests/site/**/*.test.ts'], exclude: isolated, isolate: false, name: 'shared' } },
      { extends: true, test: { include: isolated, isolate: true, name: 'isolated' } }
    ],
    resolveSnapshotPath : (testPath, extension) => testPath + extension,
    restoreMocks        : true,
    sequence            : { shuffle: true },
    setupFiles          : [path.join(root, 'tests/site/common/matchers.ts')],
    unstubEnvs          : true,
    unstubGlobals       : true,

    coverage: {
      exclude          : ['**/*.data.ts', '.vitepress/lib/games/crate/**'],
      include          : ['.vitepress/lib/**/*.ts', '.vitepress/theme/**/*.ts'],
      provider         : 'v8',
      reportOnFailure  : true,
      reporter         : ['text', 'html'],
      reportsDirectory : cacheDir(import.meta.url, 'coverage/site'),
      thresholds       : { branches: gate, functions: gate, lines: gate, statements: gate }
    },

    reporters: process.env.GITHUB_ACTIONS
             ? ['default', ['github-actions', { jobSummary: { enabled: false } }]]
             : ['default']
  }
})
