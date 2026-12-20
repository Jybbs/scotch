import path from 'node:path'

import { playwright } from '@vitest/browser-playwright'
import { configDefaults, defineConfig } from 'vitest/config'

import { identityPlugin } from '../lib/identity/sheet.ts'
import { projectFacts } from '../lib/site/manifest.ts'
import { cacheDir, repoRoot } from '../lib/site/paths.ts'

const { gate } = projectFacts(import.meta.url)
const root = repoRoot(import.meta.url)

/** Files that draw on a canvas, which run in Chromium so each reads what the browser's canvas holds. */
const canvas = [
  'tests/site/lib/front/layer.test.ts',
  'tests/site/lib/front/sprites.test.ts',
  'tests/site/lib/viewer/track.test.ts',
  'tests/site/theme/components/viewer/track.test.ts'
]

export default defineConfig({
  cacheDir: cacheDir(import.meta.url, 'vitest'),
  plugins: [identityPlugin()],
  server: { fs: { allow: [root] } },
  test: {
    clearMocks: true,
    dir: root,
    expect: { requireAssertions: true },
    forceRerunTriggers: [
      ...configDefaults.forceRerunTriggers,
      '**/.github/README.md',
      '**/docs/.vitepress/theme/layout.ts',
      '**/docs/.vitepress/theme/styles/page.css',
      '**/docs/.vitepress/theme/styles/tailwind.css',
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
    fsModuleCachePath: cacheDir(import.meta.url, 'vitest/modules'),
    pool: 'threads',
    projects: [
      { extends: true, test: { include: ['tests/site/**/*.test.ts'], exclude: canvas, isolate: true, name: 'site' } },
      {
        extends: true,
        test: {
          browser: {
            enabled: true,
            headless: true,
            instances: [{ browser: 'chromium' }],
            provider: playwright({ launchOptions: { args: ['--mute-audio'] } }),
            screenshotFailures: false
          },
          include: canvas,
          name: 'canvas'
        }
      }
    ],
    resolveSnapshotPath: (testPath, extension) => testPath + extension,
    restoreMocks: true,
    sequence: { shuffle: true },
    setupFiles: [path.join(root, 'tests/site/common/matchers.ts'), path.join(root, 'tests/site/common/cleanup.ts')],
    unstubEnvs: true,
    unstubGlobals: true,

    coverage: {
      exclude: ['**/*.data.ts', '.vitepress/lib/games/crate/**'],
      include: ['.vitepress/lib/**/*.ts', '.vitepress/theme/**/*.ts'],
      provider: 'v8',
      reportOnFailure: true,
      reporter: ['text', 'html'],
      reportsDirectory: cacheDir(import.meta.url, 'coverage/site'),
      thresholds: { branches: gate, functions: gate, lines: gate, statements: gate }
    },

    reporters: process.env.GITHUB_ACTIONS ? ['default', ['github-actions', { jobSummary: { enabled: false } }]] : ['default']
  }
})
