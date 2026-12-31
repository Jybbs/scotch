# Tasks

Every task the repository declares sits below beside its alias and its description, written from what `mise tasks` reports, so a task added under `.mise/tasks/` reaches this page through the next `mise run docs:render`. The tasks a user runs to build the store come first, and every other task, each one a contributor runs to check, build, or publish *Scotch*, follows under its group.

<!-- tasks -->
## Tasks a User Runs

| **Task** | **Alias** | **Description** |
|---|---|---|
| `data:fetch` |  | Download each file sources.toml declares into a folder named for its host under .cache/data/downloads |
| `data:index` |  | Build the index under .cache/data/index from the files data:fetch downloaded |

## Tasks a Contributor Runs

### `data`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `data:publish` |  | Write the store the site matches against under .cache/data/store from the index data:index built |

### `docs`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `docs:render` |  | Write each file a declaration in the repository renders into, and each one the index renders into where one has been built |

### `gha`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `gha:cut` |  | Create or refresh the draft release of the version on `main` |
| `gha:order` |  | Decide a `♟️ Deploy` run's commit and whether it builds the store |
| `gha:prune` |  | Delete each cache a newer one replaced |
| `gha:retire` |  | Delete each store file R2 holds past the newest earlier ones |
| `gha:reuse` |  | Copy the coverage total `♟️ CI` attached for the tree on `main` |
| `gha:scope` |  | Choose the jobs of `♟️ CI` a pull request's files call for |
| `gha:scoresheet` |  | Write the workflow run's summary and exit with its verdict |
| `gha:total` |  | Write the total the package's suite covered as a whole number into `coverage.json` in the folder given, creating the folder where missing, which the published site serves |

### `lock`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `lock:audit` |  | Fail where an advisory database cannot be reached, on any advisory published for a package `uv.lock`, a task script's lockfile, or `rust/Cargo.lock` resolves, on any `bun audit` reports for a package `docs/bun.lock` resolves, other than one whose `GHSA-` id `AUDIT_IGNORE` lists while no release fixes it, on any `mise audit` reports for a tool `.mise/config.toml` pins, other than one `AUDIT_IGNORE` lists for a contributor to check by hand while `mise audit` names no fixed release, or on a crate whose license, version, or source breaks a rule of `rust/.cargo/deny.toml`, and name each tool `mise audit` lists as unchecked |
| `lock:check` | `lockfile` | Verify every lockfile is in sync with its manifest |
| `lock:lift` | `lift` | List every pin lagging its newest release, try the lift in a scratch clone under `--try`, and write it as one diff under `--write` |
| `lock:sync` | `relock` | Re-resolve every lockfile against its manifest |

### `py`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `py:affected` | `affected` | Run the tests a change reaches under pytest-testmon, beside each test that failed on its last run, after `py:full` reruns the whole suite where a file testmon cannot trace, or a file under `src/scotch/cli/` whose docstrings the help snapshots read, changed since the last run that passed or failed its tests, and passing any further arguments to pytest |
| `py:check` | `check` | Report every formatting rewrite and lint finding, as annotations under GitHub Actions, passing any further arguments to the formatter |
| `py:coverage` | `coverage` | Run the test suite under coverage, failing below `fail_under`, writing the HTML report, and passing any further arguments to pytest |
| `py:format` | `format` | Rewrite the Python source to the house style, passing any further arguments to the formatter |
| `py:full` |  | Run every test under pytest-testmon, exiting zero where tests fail so `py:affected` reruns them, and skipping the run while no file testmon cannot trace, and no file under `src/scotch/cli/` whose docstrings the help snapshots read, has changed since the last run that passed or failed its tests |
| `py:test` | `test` | Run the test suite, passing any further arguments to pytest |
| `py:wheel` |  | Build the wheel, install it with only runtime dependencies and no checkout in reach, and check the extension, public commands, declared dependencies, absence of repository and site tooling, citations, index builds with cached batches, and match exports |

### `repo`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `repo:audit` |  | Report every place the repository's configuration drifts from itself, as annotations under GitHub Actions |
| `repo:bump` | `bump` | Move `[project].version` to its next patch, minor, or major version, or to the version given, and relock `uv.lock` |
| `repo:ci` | `ci` | Run every check a pull request runs, from the lockfiles to the site's links |
| `repo:labels` | `labels` | Create or update every label `.github/labels.toml` declares on GitHub, listing each live label it omits |
| `repo:lint` |  | Check TOML syntax and formatting with Taplo through hk and audit workflows and actions with zizmor, online wherever a GitHub token is set |
| `repo:release` | `release` | Release the version `pyproject.toml` names on `main`, checking it, showing the draft's notes, and publishing only on a person's approval, then numbering the next release under `--next`, or rehearsing under `--dry-run`, with each step as JSON Lines under `--json` |
| `repo:rulesets` | `rulesets` | Apply the rulesets under `.github/rulesets/` and send every setting `.github/settings.toml` declares, listing each live ruleset no file names |
| `repo:toml` |  | Format each TOML file its arguments name, or report each formatting difference under `--check --diff` |

### `rs`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `rs:check` |  | Report every rewrite rustfmt would make to the crate and every lint Clippy finds in it under each feature, passing any further arguments to Clippy |
| `rs:coverage` |  | Run the crate's tests and the Python suite under cargo-llvm-cov, write one LCOV report to `rust/target/lcov.info`, and print a summary per file |
| `rs:format` |  | Rewrite the crate in the form rustfmt sets, passing any further arguments to `cargo fmt` |
| `rs:mutants` |  | Report the crate's mutants no test catches, grouped by file, passing any further arguments to `cargo mutants` |
| `rs:test` |  | Run the crate's tests with cargo-nextest and its doctests with Cargo, passing any further arguments to nextest |
| `rs:wasm` |  | Build the crate to WebAssembly and write its wasm-bindgen module, shrunk by `wasm-opt`, into `docs/.vitepress/lib/games/crate` for the site |

### `site`

| **Task** | **Alias** | **Description** |
|---|---|---|
| `site:affected` |  | Run the site's and the scripts' tests a change since the branch left `origin/main` reaches, or a whole suite where the change reaches a file its Vitest config names in `forceRerunTriggers`, passing any further arguments to Vitest |
| `site:coverage` |  | Run the site's suite under coverage and then the scripts' suite, failing where the site's statements, branches, functions, or lines fall below the `fail_under` that `pyproject.toml` sets, writing the HTML report, and passing any further arguments to Vitest |
| `site:cruft` | `cruft` | Report an unused file, export, or dependency in the site and its suite, and an import cycle, passing any further arguments to knip |
| `site:draw` | `draw` | Draw the README's preview of the Viewer and its Where to Start cards from the site's own drawings into `docs/assets/readme` |
| `site:install` |  | Install the site's packages from `docs/bun.lock`, pruning any it no longer names, remove a root `node_modules` or `package.json` link an earlier install made, leaving a real file or folder there in place, and link `tests/node_modules` to `docs/node_modules`, so the suite under `tests/site/` resolves them, skipping all of it where `docs/bun.lock` and `docs/package.json` hold the contents of the last install and both `docs/node_modules` and the `tests/node_modules` link stand |
| `site:links` | `links` | Check every link, asset, and heading fragment in the site `site:press` built, the README, and the contributor guide with no network, passing any further arguments to lychee |
| `site:lint` | `lint` | Check TypeScript formatting with Oxfmt through hk and lint with Oxlint, passing any further arguments to Oxlint |
| `site:press` | `press` | Build the site and a card per page into `docs/.vitepress/dist`, failing on a link between pages that leads nowhere, and passing any further arguments to VitePress |
| `site:serve` | `serve` | Serve the site locally, reloading a page as it is edited, and passing any further arguments to VitePress |
| `site:test` |  | Run the site's and the scripts' suites, passing any further arguments to Vitest |
| `site:typecheck` | `typecheck` | Type-check the TypeScript of the site, the scripts, and their tests, failing on a single-file component `tsc` cannot read, and passing any further arguments to `tsc` |
<!-- /tasks -->
