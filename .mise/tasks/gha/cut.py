#!/usr/bin/env -S uv run --exact --locked --script
# MISE description = "Create or refresh the draft release of the version on `main`"
# /// script
# dependencies = ["pyyaml==6.0.3"]
# requires-python = ">=3.15"
#
# [tool.uv]
# build-constraint-dependencies = ["cython==3.3.1", "setuptools==84.2.1"]
# exclude-newer = "3 days"
# ///
"""
Holds one draft release for the `[project].version` that `pyproject.toml`
carries, creating it where no release carries the version, refreshing its
notes where a draft does, and failing where a published release does. The
notes list the pull requests merged into `main` since the latest published
release, grouped under the categories `.github/release.yml` declares, so
they hold every such pull request whatever happens to commit IDs. The script
writes the path it took to the job's outputs, which the gate's summary
reads.

The script reads the categories through pyyaml, which the inline metadata
above declares and `cut.py.lock` beside this script pins, and calls the `gh`
that `.mise/config.toml` pins.
"""

from dataclasses import dataclass, replace
from enum        import StrEnum, auto
from json        import loads as from_json
from math        import ceil
from os          import environ
from pathlib     import Path
from subprocess  import run
from tomllib     import loads
from typing      import Self
from yaml        import safe_load

PAGE_SIZE  = 100
SEARCH_CAP = 1000


class State(StrEnum):
    """
    The path a cut takes, each value the `state` output the gate's summary
    reads.
    """

    CREATED   = auto()
    PUBLISHED = auto()
    REFRESHED = auto()


@dataclass(frozen=True, kw_only=True)
class Release:
    """
    A release carrying the version, as `gh release view` reports it.
    """

    draft: bool
    """
    Whether the release is still a draft, which reserves no tag.
    """

    target: str
    """
    The branch or commit the release's tag is written at.
    """

    url: str
    """
    The release's address.
    """

    @classmethod
    def create(cls, version: str, *, notes: str) -> Self:
        """
        Creates a draft through `gh release create` carrying `notes`, titled
        with the bare version and recording `main` as the place its tag is
        written, so publishing writes the tag at whatever `main` holds at
        that moment.
        """
        url = gh(
            "release",
            "create",
            version,
            "--draft",
            "--notes-file",
            "-",
            "--target",
            "main",
            "--title",
            version,
            stdin = notes
        )
        return cls(draft=True, target="main", url=url)

    @classmethod
    def find(cls, version: str) -> Self | None:
        """
        Looks the release carrying `version` up through `gh release view`.

        Returns:
            The release, or `None` where `gh` reports that none carries the
            version.

        Raises:
            SystemExit: Where `gh release view` fails for any other reason,
                        since a draft reserves no tag and a second create
                        would leave two drafts for one version.
        """
        view = run(
            ["gh", "release", "view", version, "--json", "isDraft,targetCommitish,url"],
            capture_output = True,
            check          = False,
            text           = True
        )

        if view.returncode == 0:
            release = from_json(view.stdout)
            return cls(
                draft  = release["isDraft"],
                target = release["targetCommitish"],
                url    = release["url"]
            )

        if "release not found" in view.stderr:
            return None

        raise SystemExit(view.stderr)

    def refresh(self, version: str, *, notes: str) -> Self:
        """
        Replaces the draft's notes with `notes`, leaving its title and
        target as they are.

        Returns:
            The draft at the address `gh release edit` prints, since GitHub
            writes a new `untagged-` address on each edit of a draft.
        """
        return replace(
            self,
            url = gh("release", "edit", version, "--notes-file", "-", stdin=notes)
        )


@dataclass(frozen=True, kw_only=True)
class Outcome:
    """
    The path a cut took, beside the release it created, refreshed, or found
    and the version it read.
    """

    release: Release
    """
    The release the cut created, refreshed, or found.
    """

    state: State
    """
    The path the cut took.
    """

    version: str
    """
    The `[project].version` the cut read.
    """

    @classmethod
    def cut(cls, version: str) -> Self:
        """
        Takes the cut for `version`, creating a draft where no release
        carries it, refreshing the notes of the draft that does, each with
        the notes `release_notes` builds, and keeping a published release
        carrying it as found.
        """
        match Release.find(version):
            case None:
                release, state = Release.create(
                    version,
                    notes = release_notes()
                ), State.CREATED
            case Release(draft=True) as found:
                release, state = found.refresh(
                    version,
                    notes = release_notes()
                ), State.REFRESHED
            case found: release, state = found, State.PUBLISHED

        return cls(release=release, state=state, version=version)

    def write(self, outputs: Path):
        """
        Appends the `state`, `url`, and `version` outputs to the file
        `outputs` names.

        Raises:
            SystemExit: Where a published release already carries the
                        version, after printing the error annotation GitHub
                        Actions shows, so the gate reports the failure.
        """
        with outputs.open("a") as file:
            file.write(
                f"state={self.state}\nurl={self.release.url}\nversion={self.version}\n"
            )

        if self.state is State.PUBLISHED:
            print(
                f"::error::The published release {self.release.url} already "
                f"carries {self.version}, so run `mise bump` with `patch`, "
                "`minor`, or `major` to move `[project].version` to the next version"
            )
            raise SystemExit(1)


def gh(*arguments: str, stdin: str | None = None) -> str:
    """
    Runs `gh` with `arguments`, sending `stdin` on its standard input where
    given, and reads what it prints, stripped.

    Raises:
        CalledProcessError: Where `gh` exits nonzero.
    """
    return run(
        ["gh", *arguments],
        capture_output = True,
        check          = True,
        input          = stdin,
        text           = True
    ).stdout.strip()


def merged_pulls(since: str | None) -> list[dict]:
    """
    Reads every pull request merged into `main` after the instant `since`,
    or every one merged where `since` is `None`, through the search endpoint
    at 100 a page.

    Raises:
        SystemExit: After printing an error annotation, where the search
                    finds more results than the endpoint returns, where
                    any page reads `incomplete_results` true, or where
                    the items returned number fewer than the first page's
                    `total_count`, since notes built from them would leave
                    pull requests out.
    """
    query = f"repo:{environ['GH_REPO']} is:pr is:merged base:main"
    if since:
        query += f" merged:>{since}"

    def page(number: int) -> dict:
        """
        Reads page `number` of the search.
        """
        return from_json(
            gh(
                "api",
                "search/issues",
                "--method",
                "GET",
                "--raw-field",
                f"q={query}",
                "--raw-field",
                "sort=created",
                "--raw-field",
                "order=asc",
                "--raw-field",
                f"per_page={PAGE_SIZE}",
                "--raw-field",
                f"page={number}"
            )
        )

    first = page(1)
    if first["total_count"] > SEARCH_CAP:
        print(
            f"::error::{first['total_count']} pull requests merged after "
            f"{since or 'the first commit'}, past the {SEARCH_CAP} results the "
            "search endpoint returns, so the notes would leave some out"
        )
        raise SystemExit(1)

    pages = [
        first,
        *(
            page(number)
            for number in range(2, ceil(first["total_count"] / PAGE_SIZE) + 1)
        )
    ]

    for number, result in enumerate(pages, 1):
        if result["incomplete_results"]:
            print(
                f"::error::Page {number} of the search `{query}` timed out "
                "before it finished, so the notes would leave some pull "
                "requests out"
            )
            raise SystemExit(1)

    items = [item for result in pages for item in result["items"]]

    if len(items) < first["total_count"]:
        print(
            f"::error::The search `{query}` reports {first['total_count']} "
            f"pull requests but its pages returned {len(items)}, so the notes "
            "would leave some out"
        )
        raise SystemExit(1)

    return items


def release_notes() -> str:
    """
    Builds the notes of the pull requests merged since the latest published
    release, under the categories of `.github/release.yml` in their order.
    Each pull request lands in the first category whose label it carries,
    the `*` category takes the rest, and a category with none is left out.
    Each line holds a pull request's title, author, and link.
    """
    latest = run(
        ["gh", "api", "repos/{owner}/{repo}/releases/latest", "--jq", ".published_at"],
        capture_output = True,
        check          = False,
        text           = True
    )
    if latest.returncode and "HTTP 404" not in latest.stderr:
        raise SystemExit(latest.stderr)

    pulls    = merged_pulls(latest.stdout.strip() if latest.returncode == 0 else None)
    sections = []

    for category in safe_load(Path(".github/release.yml").read_text())["changelog"][
        "categories"
    ]:
        labels = set(category["labels"])
        taken  = [
            pull
            for pull in pulls
            if "*" in labels or labels & {label["name"] for label in pull["labels"]}
        ]
        pulls = [pull for pull in pulls if pull not in taken]
        if taken:
            sections.append(
                "\n".join(
                    [
                        f"## {category['title']}",
                        *(
                            f"- {pull['title']} by @{pull['user']['login']} "
                            f"in {pull['html_url']}"
                            for pull in taken
                        )
                    ]
                )
            )

    return "\n\n".join(sections)


def version(manifest: Path) -> str:
    """
    Reads the `[project].version` that the manifest at `manifest` carries.
    """
    return loads(manifest.read_text())["project"]["version"]


if __name__ == "__main__":
    Outcome.cut(version(Path("pyproject.toml"))).write(Path(environ["GITHUB_OUTPUT"]))
