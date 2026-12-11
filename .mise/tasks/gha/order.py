#!/usr/bin/env python3
# MISE description = "Decide a `♟️ Deploy` run's commit and whether it builds the store"
"""
Decides which commit the `♟️ Deploy` run builds and whether its store jobs
run, writing `commit` and `store` to the outputs of the `⏳ Order` job.

The store jobs run where a file the store is built from changed between
`BASE` and the commit, and on a run with no `BASE`, which a dispatch with no
`base` input, a push finding no commit in the live store's manifest, and a
base sharing no ancestor with the commit all are. A dispatch, on `main` for a commit other than the one `main` points
at, builds the commit `main` points at instead, so an older commit cannot
publish over a newer one.

The job runs this script on the runner's own `python3`, so it imports the
standard library alone, and calls the `gh` that `.mise/config.toml` pins.
"""

from collections.abc import Mapping
from dataclasses     import dataclass
from enum            import StrEnum, auto
from os              import environ
from pathlib         import Path, PurePosixPath
from subprocess      import CalledProcessError, run
from typing          import Self

LISTED = 300
"""
The most files the compare endpoint lists for one comparison, all on its
first page.
"""

STORE = (
    ".github/actions/provision/action.yml", ".github/workflows/deploy.yml",
    ".mise/bin/**", ".mise/config.toml",
    ".mise/mise.lock", ".mise/tasks/data/**",
    "pyproject.toml", "rust/**",
    "src/scotch/cli/fetch.py", "src/scotch/cli/index.py",
    "src/scotch/cli/publish.py", "src/scotch/cli/settings.py",
    "src/scotch/games/**", "src/scotch/index/**",
    "src/scotch/sources/**", "uv.lock"
)


class Event(StrEnum):
    """
    The events that start a deploy run, each value the name GitHub gives it
    in `github.event_name`.
    """

    PUSH              = auto()
    WORKFLOW_DISPATCH = auto()


@dataclass(frozen=True, kw_only=True)
class Deploy:
    """
    The `♟️ Deploy` run the order job opens.
    """

    base: str
    """
    The commit the run reads the changed files against, the `base` input of
    a dispatch or, for a push, the commit the live store's manifest records,
    empty or all zeros where the run has none.
    """

    commit: str
    """
    The commit the run was started for, the `ref` input of a dispatch, or
    otherwise the commit the run started on.
    """

    event: Event
    """
    The event that started the run.
    """

    ref: str
    """
    The ref the run started on, `refs/heads/main` for every run that can
    publish.
    """

    @property
    def head(self) -> str | None:
        """
        Reads the commit `main` points at where the run was dispatched on
        `main` for another commit.

        Returns:
            The commit `main` points at, or `None` where the run is a push,
            was dispatched on another branch, or was started for that same
            commit.
        """
        if self.event is Event.PUSH or self.ref != "refs/heads/main":
            return None

        head = resolve("heads/main")
        return head if head != resolve(self.commit) else None

    @classmethod
    def from_environ(cls, variables: Mapping[str, str]) -> Self:
        """
        Reads the run out of the variables the order job's step sets,
        `BASE`, `COMMIT`, `EVENT`, and `REF`.
        """
        return cls(
            base   = variables["BASE"],
            commit = variables["COMMIT"],
            event  = Event(variables["EVENT"]),
            ref    = variables["REF"]
        )

    def order(self, outputs: Path):
        """
        Appends `commit` and `store` to the file `outputs` names, `commit`
        naming the commit `main` points at where `head` reads one and the
        commit the run started for otherwise, and `store` reading `true`
        where `stores` does for that commit.
        """
        commit = self.head or self.commit
        store  = self.stores(commit)

        with outputs.open("a") as file:
            file.write(f"commit={commit}\nstore={'true' if store else 'false'}\n")

    def stores(self, commit: str) -> bool:
        """
        Reads whether a file the store is built from changed between the
        base and `commit`, which holds for a run with no base to read the
        changes against and for one whose list may be cut short.
        """
        if not self.base.strip("0"):
            return True

        files = changed(self.base, commit)

        if files is None:
            return True

        return len(files) >= LISTED or any(
            PurePosixPath(file).full_match(pattern)
            for file in files
            for pattern in STORE
        )


def changed(base: str, commit: str) -> list[str] | None:
    """
    Lists the files that differ between `base` and `commit`, through the
    first page of the compare endpoint of GitHub's API, which lists `LISTED`
    files at most.

    Returns:
        The files, or `None` where the endpoint answers that the two commits
        share no ancestor, so no base exists to read the changes against.
        Every other failure raises `CalledProcessError`.
    """
    try:
        return printed(
            "api",
            f"repos/{{owner}}/{{repo}}/compare/{base}...{commit}",
            "--jq",
            ".files[].filename"
        ).splitlines()
    except CalledProcessError as error:
        if "No common ancestor" in error.stderr:
            return None
        raise


def printed(*arguments: str) -> str:
    """
    Runs `gh` with `arguments` and reads what it prints, stripped of its
    trailing newline, raising `CalledProcessError` where it exits nonzero,
    so a lookup that fails fails the job rather than deciding the publish.
    """
    return run(
        ["gh", *arguments],
        capture_output = True,
        check          = True,
        text           = True
    ).stdout.strip()


def resolve(ref: str) -> str:
    """
    Reads the full hash of the commit `ref` names, whether a hash, a
    short hash, or a branch written as `heads/<branch>`, through the
    `application/vnd.github.sha` media type of GitHub's commits API.
    """
    return printed(
        "api",
        f"repos/{{owner}}/{{repo}}/commits/{ref}",
        "--header",
        "Accept: application/vnd.github.sha"
    )


if __name__ == "__main__":
    Deploy.from_environ(environ).order(Path(environ["GITHUB_OUTPUT"]))
