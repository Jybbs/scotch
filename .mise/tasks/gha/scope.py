#!/usr/bin/env python3
# MISE description = "Choose the jobs of `♟️ CI` a pull request's files call for"
"""
Chooses which jobs of a `♟️ CI` run check the change, writing each name
`.github/filters.toml` lists to the outputs of the `🧭 Scope` job as `true`
or `false`.

The job runs this script on the runner's own `python3`, so it imports the
standard library alone, and calls the `gh` that `.mise/config.toml` pins.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses     import dataclass
from os              import environ
from pathlib         import Path, PurePosixPath
from subprocess      import run
from tomllib         import loads
from typing          import Self

LISTED = 3000
"""
The most files the endpoint listing a pull request's files reports.
"""


@dataclass(frozen=True, kw_only=True)
class Scope:
    """
    The `♟️ CI` run the scope job opens.
    """

    filters: Mapping[str, Sequence[str]]
    """
    The patterns of each job, as `.github/filters.toml` lists them.
    """

    number: str
    """
    The number of the pull request the run checks, empty on a dispatch.
    """

    @property
    def files(self) -> tuple[str, ...] | None:
        """
        Lists each file the pull request changes, a renamed one under both
        its names. A lookup that fails raises `CalledProcessError`.

        Returns:
            The files, or `None` where the run has no pull request or the
            list may be cut short.
        """
        if not self.number:
            return None

        listed = tuple(
            run(
                [
                    "gh", "api",
                    f"repos/{{owner}}/{{repo}}/pulls/{self.number}/files",
                    "--jq", ".[] | .filename, (.previous_filename // empty)",
                    "--paginate"
                ],
                capture_output = True,
                check          = True,
                text           = True
            ).stdout.splitlines()
        )

        return None if len(listed) >= LISTED else listed

    @classmethod
    def from_environ(cls, variables: Mapping[str, str]) -> Self:
        """
        Reads the run out of `PULL_REQUEST`, which the scope job's step
        sets, and the filters of the checkout.
        """
        return cls(
            filters = loads(Path(".github/filters.toml").read_text(encoding="utf-8")),
            number  = variables["PULL_REQUEST"]
        )

    def write(self, outputs: Path):
        """
        Appends a line for each name to the file `outputs` names, `true`
        where a changed file fires the name's patterns or the run has no
        list of files to read.
        """
        files = self.files

        with outputs.open("a") as file:
            for name, patterns in self.filters.items():
                called = files is None or any(fires(path, patterns) for path in files)
                file.write(f"{name}={'true' if called else 'false'}\n")


def fires(path: str, patterns: Iterable[str]) -> bool:
    """
    Reads whether `path` fires `patterns` as GitHub reads a `paths` filter,
    the last pattern matching it deciding, and one opening on `!` leaving
    it out.
    """
    last = next(
        (
            pattern
            for pattern in reversed(tuple(patterns))
            if PurePosixPath(path).full_match(pattern.removeprefix("!"))
        ),
        "!"
    )
    return not last.startswith("!")


if __name__ == "__main__":
    Scope.from_environ(environ).write(Path(environ["GITHUB_OUTPUT"]))
