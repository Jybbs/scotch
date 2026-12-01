import path from 'node:path'

import { playwright }                    from '@vitest/browser-playwright'
import { configDefaults, defineConfig } from 'vitest/config'

import { identityPlugin }     from '../lib/identity/sheet.ts'
import { projectFacts }       from '../lib/site/manifest.ts'
import { cacheDir, repoRoot } from '../lib/site/paths.ts'

const { gate } = projectFacts(import.meta.url)
const root     = repoRoot(import.meta.url)

/** Files that draw on a canvas, which run in Chromium so each reads what the browser's canvas holds. */
const canvas = [
  'tests/site/lib/front/layer.test.ts',
  'tests/site/lib/front/sprites.test.ts',
  'tests/site/lib/viewer/track.test.ts',
  'tests/site/theme/components/viewer/track.test.ts'
]

/** Files that keep their own environment, each group beside the state a shared worker would carry between it and another file. */
const isolated = [
  // A renderer built with VitePress's markdown plugins keeps its rules and caches between files
  'tests/site/lib/markdown/**/*.test.ts',
  // The folder holds files that mock `@vueuse/core` or render pages, so a shared registry hands each the previous file's mock or renderer state
  'tests/site/theme/components/data/**/*.test.ts',
  // Each folder holds files that mock a module, which never reaches a module an earlier file in the worker already imported with the real one
  'tests/site/lib/front/**/*.test.ts',
  'tests/site/theme/components/front/**/*.test.ts',
  'tests/site/theme/components/reference/**/*.test.ts',
  // Each file mocks a module the same way
  'tests/site/lib/readme/reel.test.ts',
  'tests/site/lib/viewer/matcher.test.ts',
  'tests/site/theme/components/colophon.test.ts',
  'tests/site/theme/components/figure.test.ts',
  'tests/site/theme/components/viewer/controls.test.ts',
  'tests/site/theme/index.test.ts',
  'tests/site/theme/layout.test.ts',
  // Each file imports a module again under a mock, which stays loaded against the mock for the next file once the case unmocks it
  'tests/site/lib/cards/draw.test.ts',
  'tests/site/lib/methods/passes.test.ts',
  'tests/site/lib/methods/stepping.test.ts',
  'tests/site/lib/motion/control.test.ts',
  // Each file calls `enableAutoUnmount` through `clearAfterEach`, which `@vue/test-utils` allows once per module registry, so a shared worker fails the second file to call it
  'tests/site/theme/components/viewer/tool/address.test.ts',
  'tests/site/theme/components/viewer/tool/focus.test.ts',
  'tests/site/theme/components/viewer/tool/rendered.test.ts'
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
    fsModuleCachePath   : cacheDir(import.meta.url, 'vitest/modules'),
    pool                : 'threads',
    projects            : [
      { extends: true, test: { include: ['tests/site/**/*.test.ts'], exclude: [...isolated, ...canvas], isolate: false, name: 'shared' } },
      { extends: true, test: { include: isolated, exclude: canvas, isolate: true, name: 'isolated' } },
      {
        extends : true,
        test    : {
          browser : {
            enabled            : true,
            headless           : true,
            instances          : [{ browser: 'chromium' }],
            provider           : playwright({ launchOptions: { args: ['--mute-audio'] } }),
            screenshotFailures : false
          },
          include : canvas,
          name    : 'canvas'
        }
      }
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
