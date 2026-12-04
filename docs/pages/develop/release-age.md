# Holding a New Release

Which release of a dependency does a lockfile accept, and how is the hold lifted for a security fix? Each resolver the repository runs keeps a release out of its lockfile until the release is three days old, so a compromised or broken release that its registry or its authors withdraw within that time never reaches `uv.lock`, `docs/bun.lock`, or `rust/Cargo.lock`.

## The Window

The window is three days in each resolver, written in the unit the resolver reads:

| **Resolver** | **Setting** | **File** | **Value** |
|---|---|---|---|
| uv | `exclude-newer` | `pyproject.toml`, and the inline metadata of each task script | `"3 days"` |
| bun | `--minimum-release-age` | each command that resolves or reports versions | `259200` seconds |
| Cargo | `global-min-publish-age` | `.cargo/config.toml` | `"3 days"` |
| mise | `minimum_release_age` | `.mise/config.toml` | `"3d"` |

uv records the span in its lockfile and never a date, so `uv lock --check` keeps passing on an unchanged lock as the window moves. Bun takes the window as an argument and keeps no file for it, so a `bun install --frozen-lockfile`, which resolves nothing, carries none. Cargo reads its configuration from every directory a task runs it in up to the repository root, so the file at the root covers a task started in `rust/` as well.

`mise run repo:audit` fails where `pyproject.toml` sets a window other than three days, where a resolver's setting is missing or disagrees with it, and where a task, a workflow step, or an action step runs a Bun command that resolves or reports versions without `--minimum-release-age=259200`.

## Lifting a Pin

`mise run lock:lift` lists every pin lagging its newest release. A release younger than the window stays out of `--try` and `--write`, and the `Clears` column holds the instant the window ends. Each tool mise pins lifts through `mise lock`, after `mise outdated` holds its newest release to `minimum_release_age`.

A release that clears an advisory the table names lifts at once, by exempting that package alone:

| **Resolver** | **Exemption** |
|---|---|
| uv | `exclude-newer-package`, naming the package with the instant one second after the release's last upload, written beside the pin |
| bun | `--minimum-release-age-excludes` naming `name@version`, on the one `bun install --lockfile-only` and `bun update --lockfile-only` that move the package, never written to a file |
| Cargo | `resolver.incompatible-publish-age="allow"` on the one `cargo update --precise` that moves the crate, never written to a file |

`mise run repo:audit` fails on a uv exemption whose release has aged past the window, or that exempts more than the one release, so an exemption does not outlast the need for it. Bun and Cargo write theirs nowhere, so none outlasts the command that took it.
