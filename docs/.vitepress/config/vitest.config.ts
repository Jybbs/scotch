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
  // Each file mocks a module, which never reaches a module an earlier file in the worker already imported with the real one
  'tests/site/lib/front/drive.test.ts',
  'tests/site/theme/components/data/crowding.test.ts',
  'tests/site/theme/components/data/dated.test.ts',
  'tests/site/theme/components/data/decades.test.ts',
  'tests/site/theme/components/data/eras.test.ts',
  'tests/site/theme/components/data/files.test.ts',
  'tests/site/theme/components/data/floor.test.ts',
  'tests/site/theme/components/data/index.test.ts',
  'tests/site/theme/components/data/ledger.test.ts',
  'tests/site/theme/components/data/parting.test.ts',
  'tests/site/theme/components/data/partings.test.ts',
  'tests/site/theme/components/data/results.test.ts',
  'tests/site/theme/components/data/tie.test.ts',
  'tests/site/theme/components/front/index.test.ts',
  'tests/site/theme/components/front/layer.test.ts',
  'tests/site/theme/components/front/opening.test.ts',
  'tests/site/theme/components/front/prints.test.ts',
  'tests/site/theme/components/front/session.test.ts',
  'tests/site/theme/components/front/split.test.ts',
  'tests/site/theme/components/front/store.test.ts',
  'tests/site/theme/components/reference/faces.test.ts',
  'tests/site/theme/components/reference/marks.test.ts',
  'tests/site/theme/components/reference/palette.test.ts',
  'tests/site/theme/components/reference/roles.test.ts',
  'tests/site/theme/components/reference/series.test.ts',
  // Its playback steps time out in a shared worker, which carries the motion choice in session storage and the root's `data-motion` that an earlier file's toggle leaves set
  'tests/site/theme/components/data/sieve.test.ts',
  // Each file mocks a module the same way
  'tests/site/lib/readme/reel.test.ts',
  'tests/site/lib/viewer/matcher.test.ts',
  'tests/site/theme/components/figure.test.ts',
  'tests/site/theme/components/viewer/controls.test.ts',
  'tests/site/theme/index.test.ts',
  'tests/site/theme/layout.test.ts',
  // Each file imports a module again under a mock, which stays loaded against the mock for the next file once the case unmocks it
  'tests/site/lib/cards/draw.test.ts',
  'tests/site/lib/methods/passes.test.ts',
  'tests/site/lib/methods/stepping.test.ts',
  'tests/site/lib/motion/control.test.ts'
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
    setupFiles          : [path.join(root, 'tests/site/common/matchers.ts'), path.join(root, 'tests/site/common/unmount.ts')],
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
