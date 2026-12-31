# Contributing to *Scotch*

Every change to *Scotch* starts from an issue, lands on a branch named for that issue, and reaches `main` through a pull request that squash-merges into one commit. This guide follows that path from a fresh clone to a merged pull request, then sets out the form the Python takes and the checks every pull request runs.

## ♟️ Setting Up the Clone

1. Clone the repository and install its tools through the commands the **[Guide](https://scotch.fyi/guide/)** gives, which install every tool `.mise/config.toml` pins at the checksum `.mise/mise.lock` records
2. Run `mise doctor project`, which names each condition the clone still lacks beside the command that supplies it

Bun and uv share downloads across worktrees through their default caches. Each worktree has its own `docs/node_modules`, `tests/node_modules` link, and `.venv`. Run `mise run site:install` before the first browser test.

The canvas tests start a muted Chrome session with a fresh profile. Set `AGENT_BROWSER_EXECUTABLE_PATH` if Chrome is outside the usual search path. The tests ignore other browser settings. CI installs the system libraries and fonts and verifies the pinned Chrome headless shell even on a cache hit. `mise lift` updates the archive version and SHA-256 digest together when Chrome for Testing publishes a newer stable release.

`hk.pkl` uses the `hk:/Config.pkl` and `hk:/Builtins.pkl` modules embedded in `hk`, so both follow the version pinned in `.mise/config.toml`.

An existing `rust/target` directory can keep its contents under the pinned compiler cache. Run `mise x -- mbx adopt --dry-run rust` to preview the move and `mise x -- mbx adopt rust` to make it. The project enables mbx through mise, so no global setup is needed.

The crate under `rust/` builds on Apple silicon, Linux, and WSL 2, since `mbx` ships no build for an Intel Mac.

## 🧵 Making a Change

1. Open an issue through the [spec or bug template](https://github.com/Jybbs/scotch/issues/new/choose), naming what is wrong and what has to change. Anyone holding [triage access](https://docs.github.com/en/issues/using-labels-and-milestones-to-track-work/managing-labels) labels it with each domain its work touches from `.github/labels.toml`, beside the `🐞 bug` the bug template applies on its own
2. Branch from `main` as `<issue>/<slug>`, the issue's number followed by at most three words from its title (*`7/registries`*)
3. Write the change beside the tests that pin it, rerunning the tests it reaches through `mise affected` for the package and `mise run site:affected` for the site, whereas `mise test` and `mise run site:test` run every test. Then run `mise format` and `mise ci` until it passes, since every row of `♟️ CI` and `♟️ Site` runs the full suite. After editing `pyproject.toml`, `rust/Cargo.toml`, `.cargo/config.toml`, `.mise/config.toml`, or `docs/package.json`, run `mise relock`, so the lockfile it rewrites lands in the same commit
4. Commit in the form `type(scope): description`, its type one of `feat`, `fix`, `refactor`, `chore`, `docs`, or `test` and its scope one of `parser`, `position`, `matcher`, `index`, `storage`, `viewer`, `cli`, `docs`, `build`, or `ci`, left out where the change spans several, with a body of hyphenated bullets each opening on a verb
5. Open a pull request titled `[<issue>] <the issue's title>`, filling in the sections its template carries, whose Related Issues line closes the issue once the pull request merges

A pull request squash-merges into one commit on `main` that takes the pull request's title and body, which is why the title rather than any commit on the branch carries the issue's number.

A change to `.github/labels.toml`, a ruleset under `.github/rulesets/`, or `.github/settings.toml` reaches GitHub once it merges and `mise labels` or `mise rulesets` sends it, each a task run by hand that prompts for confirmation before it writes.

## 📯 Releasing

The repository holds one draft release for the version `pyproject.toml` names. Each push to `main` runs `♟️ Draft`, which creates the draft or writes the notes of the pull requests merged since the latest release onto it. A release is a tag with notes and carries no files.

`mise release` runs the release from a checkout of `main`. It checks the draft, the version, the checkout, the workflow runs on the commit, the Dependabot alerts, and the milestone of a minor release, then shows the draft's notes, publishes the draft at the checked commit, reads the tag back, and closes a minor release's milestone. No push to `main` runs `♟️ CI` or `♟️ Site`, so the run check reads every other run on the commit, `♟️ Deploy` and `♟️ Warm` among them. It publishes only once a person answers yes at a terminal, or where `--approve-notes <digest>` and `--publish <commit>` name the notes and the commit shown.

Each rerun picks up where the last one stopped. A rerun that finds the newest release already published moves no item and closes no milestone until a person answers yes or `--publish <commit>` names its commit, where moving items also takes `--approve-notes <digest>`. It never returns to a release a later one followed. `--defer-open` moves the milestone's open items to the next minor line's milestone, or out of every milestone where none is open, `--no-wait` exits rather than waiting on a workflow run, and `--dry-run` rehearses, sending nothing.

`--next <version>` numbers the next release once this one is out, and at a terminal a run without it asks, offering the version an open issue already numbers, or else the next patch. A version that is not above the one releasing, or that a release or tag already holds, is refused before anything publishes. The run then files the issue that numbers the release, assigned to whoever `gh` is signed in as, pushes a branch holding `mise bump <version>` from a temporary checkout of `main`, opens the pull request that closes the issue, and turns on [auto-merge](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/automatically-merging-a-pull-request) for it, so it merges once its checks pass and the next draft opens. A rerun with the same `--next` makes only the writes that are missing, and merges `main` into the branch where it has fallen behind. Without `--next` and with no terminal, the run ends with `0` once the release is out, naming the bump still owed.

`--json` writes [JSON Lines](https://jsonlines.org/) for each step. The exit code is `0` when done, including a run with no `--next` and no terminal that names the bump still owed, `1` on an error, `2` on bad usage, `10` when blocked, `11` awaiting approval, `12` when `main` moved, `13` only when a later step fails after the release is out, or a `--next` is refused for a published release, and `75` while waiting or after a rehearsal that passes.

## 🪻 Code Style

[*Prose*](https://pypi.org/project/prose-formatter/) settles the form of the Python under `.mise/tasks`, `src`, and `tests/py` from the `[tool.prose]` table in `pyproject.toml`. `mise format` rewrites the source to that form, and `mise check` reports every rewrite the formatter would make beside every lint finding. A lint finding is fixed in the source, or set aside for the whole repository where its rule does not fit the codebase, through a `[tool.prose.rules.<rule>]` table that turns the rule off or narrows what it reports. No comment in a tracked Python file carries a marker silencing *Prose*, and `mise run repo:audit` fails at the file and line of each comment that does. A *Prose* directive passes only where its comment, or the comment on the line above it, carries the URL of the issue filed on *Prose* for a case no shape of the code clears.

[rustfmt](https://rust-lang.github.io/rustfmt/) settles the form of the crate under `rust/` from its defaults. `mise run rs:format` rewrites the crate to that form, and `mise run rs:check` reports every rewrite rustfmt would make beside every lint [Clippy](https://doc.rust-lang.org/clippy/) reports under each of the crate's features, its pedantic group included. A lint is turned off in the `[lints]` table of `rust/Cargo.toml`, never by an `allow` or `expect` attribute in the source, and `mise run repo:audit` fails at the line of each such attribute.

After `mise run site:install`, run `mise x -- hk install` to check staged files before each commit. The hook checks for conflict markers and large files, checks TOML syntax and formatting with `taplo`, checks Python with Prose, and checks TypeScript with Oxfmt and Oxlint. Run `mise x -- hk check --all` to check every tracked file. To format TOML, run `mise x -- hk fix --all --step taplo --no-stage`. To format TypeScript, run `mise x -- hk fix --all --step oxfmt --no-stage`.

No TypeScript or Vue file under `.github/scripts/`, `docs/.vitepress/`, `tests/scripts/`, or `tests/site/` carries an `eslint-disable` or `oxlint-disable` comment or a `@ts-ignore`, `@ts-expect-error`, or `@ts-nocheck` directive, and `mise run repo:audit` fails at the line of each one, whereas a lint rule is set aside for all of them in `docs/.vitepress/config/.oxlintrc.json` and a compiler check for the site in `docs/.vitepress/tsconfig.json`.

## ⏱️ Checks

Every pull request runs `♟️ CI`, whose `🧭 Scope` job chooses the checks by the changed files under `.github/filters.toml`. The package's checks run wherever a file outside the site's pages, its public files, its suite under `tests/site/`, and `docs/.vitepress/` changes, and the site's checks, which `♟️ CI` calls from `♟️ Site`, run wherever a file the site is built or checked from changes, so a change to the crate, the composite action, or the toolchain's pins runs both. A draft pull request runs no job until it is marked ready for review, and marking it ready runs the checks its changed files call for, on the head the branch holds at that moment. Each row runs one task, so the command beside each check below runs the same task on a laptop:

| **Check** | **Runs Locally** | **Fails When** |
|---|---|---|
| `♟️ CI / 🩺 Advisories` | `mise run lock:audit` | A package `uv.lock`, a task script's lockfile, or `rust/Cargo.lock` resolves carries a published advisory, `bun audit` reports an advisory for a package `docs/bun.lock` resolves, other than one whose `GHSA-` id `AUDIT_IGNORE` lists while no release fixes it, `mise audit` reports an advisory for a tool `.mise/config.toml` pins, other than one `AUDIT_IGNORE` lists for a contributor to check by hand while `mise audit` names no fixed release, a crate breaks a rule of `rust/.cargo/deny.toml` on its license, its version, or its source, or an advisory database cannot be reached, whereas `lock:audit` names each tool the `mise audit` report lists as unchecked, such as the Rust toolchain, without failing on it |
| `♟️ CI / 🔐 Lockfiles` | `mise lockfile` | `uv.lock`, `.mise/mise.lock`, `rust/Cargo.lock`, `docs/bun.lock`, or the lockfile beside a task script drifts from its manifest |
| `♟️ CI / 🪻 Prose` | `mise check` | *Prose* reports a rewrite or a lint finding, each shown as an annotation on the line it concerns |
| `♟️ CI / ☂️ Coverage` | `mise coverage` | A test fails under coverage, or the suite covers less than 95% of the package |
| `♟️ CI / 📦 Wheel` | `mise run py:wheel` | A clean install lacks the native reader or a command, includes development dependencies or site files, fails to cite a source, build the index, or reuse and replace cached batches, or exports different matches as JSON and as a Viewer link |
| `♟️ CI / 📋 Audit` | `mise run repo:audit` | A check under `src/scotch/repo/` finds an inline suppression in a tracked file, such as a comment in the Python silencing *Prose* or an `allow` attribute in the crate, a file stating a fact otherwise than its source does, such as a pin, a label, a ruleset's required check, or a row of this table, or a task alias that a command or a command alias of the pinned mise also takes, where `mise <alias>` would run that command rather than the task |
| `♟️ CI / 🔦 Workflows` | `mise run repo:lint` | `taplo` reports a syntax or formatting error in a TOML file, or [`zizmor`](https://docs.zizmor.sh/) reports a finding in a workflow or in the composite action |
| `♟️ CI / 📎 Clippy` | `mise run rs:check` | rustfmt reports a rewrite in the crate under `rust/`, or [Clippy](https://doc.rust-lang.org/clippy/) reports a lint under any of its features |
| `♟️ CI / 🦀 Crate` | `mise run rs:test` | A test under cargo-nextest or a doctest under `cargo test --doc` fails |
| `♟️ CI / 🌐 Site / 📰 Press` | `mise press` | VitePress fails to build a page, or a link between pages leads nowhere |
| `♟️ CI / 🌐 Site / 🔗 Links` | `mise links` | A link, an asset, or a heading fragment in the site the `📰 Press` row built, the README, or this guide names nothing the build wrote |
| `♟️ CI / 🌐 Site / ☂️ Coverage` | `mise run site:coverage` | A test under `tests/site/` or `tests/scripts/` fails, or the site's coverage falls below 95% on statements, branches, functions, or lines |
| `♟️ CI / 🌐 Site / 📋 Audit` | `mise run repo:audit` | The same checks the `♟️ CI` row runs, among them the regions and footnotes of each page under `docs/pages/` |
| `♟️ CI / 🌐 Site / ✂️ Knip` | `mise cruft` | knip reports an unused file, export, or dependency in the site and its suite, or an import cycle |
| `♟️ CI / 🌐 Site / ⚓ Oxlint` | `mise lint` | Oxfmt would reformat a TypeScript file or Oxlint reports a finding in the TypeScript of the site, `.github/scripts/`, or `tests/scripts/` |
| `♟️ CI / 🌐 Site / 🧷 Types` | `mise typecheck` | `tsc` reports a type error in the TypeScript of the site, the scripts, or their tests, or a single-file component appears that `tsc` cannot read |

`♟️ CI` ends on one `🖋️ Scoresheet` gate that waits on the package's and the site's checks, counts a check the changed files left out as passed, and fails where any check or `🧭 Scope` fails or is canceled. The ruleset on `main` requires that one check, on a branch up to date with `main`, so a pull request merges once every check it ran has passed. On a laptop, `mise ci` runs the task of every check in one go.
