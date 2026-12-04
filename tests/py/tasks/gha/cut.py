"""
Pins the path `gha:cut` takes for each release it finds carrying the
version, the commands it sends GitHub on each path, and the outputs it
writes for the gate's summary.

Each case loads the script in the test process and answers each command it
runs through pytest-subprocess, so no case reaches GitHub.
"""

from collections.abc import Callable
from common.tasks    import mirror
from contextlib      import nullcontext
from json            import dumps
from pathlib         import Path
from pytest          import CaptureFixture, Metafunc, MonkeyPatch, fixture, param, raises
from pytest_subprocess.fake_process import FakeProcess
from types import ModuleType


def pull(login: str, number: int, title: str, *labels: str) -> dict:
    """
    Builds the search result of a pull request with `title` by `login`,
    carrying `labels`.
    """
    return {
        "html_url" : f"https://example.test/pull/{number}",
        "labels"   : [{"name": label} for label in labels],
        "title"    : title,
        "user"     : {"login": login}
    }


@fixture
def searched(fp: FakeProcess, from_root: None, monkeypatch: MonkeyPatch) -> Callable:
    """
    Builds a registrar answering the read of the latest release with
    `published`, or a not-found error where it is `None`, and each page of
    the search for `merged` with the pages it is given, beside the total
    they report.
    """
    monkeypatch.setenv("GH_REPO", "owner/repo")

    def register(
        merged     : str,
        published  : str | None,
        *pages     : list[dict],
        total      : int,
        incomplete : int | None = None
    ):
        """
        Registers the latest release and the search pages, the page numbered
        `incomplete` reading `incomplete_results` true.
        """
        fp.register(
            [
                "gh", "api", "repos/{owner}/{repo}/releases/latest",
                "--jq", ".published_at"
            ],
            returncode = 0 if published else 1,
            stderr     = "" if published else "gh: Not Found (HTTP 404)",
            stdout     =
                f"{published}\n" if published else '{"message":"Not Found"}'
        )
        for number, items in enumerate(pages, 1):
            fp.register(
                [
                    "gh", "api", "search/issues", "--method", "GET", "--raw-field",
                    f"q=repo:owner/repo is:pr is:merged base:main{merged}",
                    "--raw-field", "sort=created", "--raw-field", "order=asc",
                    "--raw-field", "per_page=100", "--raw-field",
                    f"page={number}"
                ],
                stdout = dumps(
                    {
                        "incomplete_results" : number == incomplete,
                        "items"              : items,
                        "total_count"        : total
                    }
                )
            )

    return register


def pytest_generate_tests(metafunc: Metafunc):
    """
    Parametrizes every case taking `state` over the members of the script's
    `State`.
    """
    if "state" in metafunc.fixturenames:
        states = mirror(metafunc.config.rootpath, metafunc.definition.path).State
        metafunc.parametrize(
            "state",
            [param(state.value, id=state.value) for state in states]
        )


def test_a_draft_is_created_with_the_notes_targeting_main(
    created : list[str],
    fp      : FakeProcess,
    task    : ModuleType
):
    """
    Asserts that the draft is created with the notes it is given, titled
    with the bare version and targeting `main`, at the address `gh` prints.
    """
    assert task.Release.create("0.2.0", notes="Notes") == task.Release(
        draft  = True,
        target = "main",
        url    = "https://example.test/untagged-1"
    )
    assert list(fp.calls) == [
        [
            "gh", "release", "create", "0.2.0", "--draft", "--notes-file",
            "-", "--target", "main", "--title", "0.2.0"
        ]
    ]
    assert created == ["Notes"]


def test_a_draft_refreshed_takes_the_notes_it_is_given(
    fp        : FakeProcess,
    refreshed : list[str],
    task      : ModuleType
):
    """
    Asserts that a refresh sends the notes as the draft's notes and nothing
    else, and reads the address `gh release edit` prints.
    """
    draft = task.Release(draft=True, target="4f1c2e9", url="https://example.test/old")

    assert draft.refresh("0.2.0", notes="Fresh notes") == task.Release(
        draft  = True,
        target = "4f1c2e9",
        url    = "https://example.test/untagged-2"
    )
    assert list(fp.calls) == [["gh", "release", "edit", "0.2.0", "--notes-file", "-"]]
    assert refreshed == ["Fresh notes"]


def test_a_later_page_marked_incomplete_fails_naming_that_page(
    capsys   : CaptureFixture[str],
    searched : Callable,
    task     : ModuleType
):
    """
    Asserts that a search whose second page alone reads `incomplete_results`
    true ends the run nonzero on an error annotation naming that page.
    """
    searched(
        "",
        None,
        [pull("ada", 1, "Fix")] * 100,
        [pull("ada", 1, "Fix")],
        incomplete = 2,
        total      = 101
    )

    with raises(SystemExit) as exited:
        task.release_notes()

    assert exited.value.code == 1
    assert capsys.readouterr().out.startswith(
        "::error::Page 2 of the search `repo:owner/repo"
    )


def test_a_latest_release_read_failing_for_another_reason_stops_the_notes(
    fp   : FakeProcess,
    task : ModuleType
):
    """
    Asserts that reading the latest release failing for any reason but its
    absence ends the run on the message, since notes built from every merged
    pull request would list the work of earlier releases.
    """
    fp.register(
        [
            "gh", "api", "repos/{owner}/{repo}/releases/latest", "--jq", ".published_at"
        ],
        returncode = 1,
        stderr     = "HTTP 502: Bad Gateway"
    )

    with raises(SystemExit, match="HTTP 502"):
        task.release_notes()


def test_a_published_release_fails_the_run_naming_the_bump(
    capsys   : CaptureFixture[str],
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path,
    viewed   : Callable[..., None]
):
    """
    Asserts that a version a published release carries ends the run nonzero
    after writing its outputs, printing an error annotation naming the
    version and `mise bump` with its parts, and sends GitHub nothing past
    the read.
    """
    viewed(draft=False, url="https://example.test/0.2.0")
    outputs = tmp_path / "outputs"

    with raises(SystemExit) as exited:
        task.Outcome.cut("0.2.0").write(outputs)

    assert exited.value.code == 1
    assert "state=published\n" in outputs.read_text()
    assert capsys.readouterr().out == (
        "::error::The published release https://example.test/0.2.0 already "
        "carries 0.2.0, so run `mise bump` with `patch`, `minor`, or `major` "
        "to move `[project].version` to the next version\n"
    )
    assert len(fp.calls) == 1


def test_a_read_failing_for_another_reason_stops_the_cut(
    task   : ModuleType,
    viewed : Callable[..., None]
):
    """
    Asserts that `gh release view` failing for any reason but an absent
    release ends the run on its message, since a second create would leave
    two drafts for one version.
    """
    viewed(stderr="HTTP 502: Bad Gateway\n")

    with raises(SystemExit, match="HTTP 502"):
        task.Release.find("0.2.0")


def test_a_search_at_the_cap_reads_every_page(searched: Callable, task: ModuleType):
    """
    Asserts that a search reporting exactly as many results as the endpoint
    returns reads all ten pages rather than failing.
    """
    searched("", None, *[[pull("ada", 1, "Fix")] * 100] * 10, total=1000)

    assert len(task.release_notes().splitlines()) == 1001


def test_a_search_marked_incomplete_fails_with_an_annotation(
    capsys   : CaptureFixture[str],
    searched : Callable,
    task     : ModuleType
):
    """
    Asserts that a search whose page reads `incomplete_results` true ends
    the run nonzero on an error annotation, though its items match its
    total.
    """
    searched("", None, [pull("ada", 1, "Fix")], incomplete=1, total=1)

    with raises(SystemExit) as exited:
        task.release_notes()

    assert exited.value.code == 1
    assert capsys.readouterr().out.startswith(
        "::error::Page 1 of the search `repo:owner/repo"
    )


def test_a_search_past_the_cap_fails_with_an_annotation(
    capsys   : CaptureFixture[str],
    searched : Callable,
    task     : ModuleType
):
    """
    Asserts that a search reporting more results than the endpoint returns
    ends the run nonzero on an error annotation rather than writing partial
    notes.
    """
    searched("", None, [], total=1001)

    with raises(SystemExit) as exited:
        task.release_notes()

    assert exited.value.code == 1
    assert capsys.readouterr().out.startswith("::error::1001 pull requests")


def test_a_search_returning_fewer_items_than_its_total_fails(
    capsys   : CaptureFixture[str],
    searched : Callable,
    task     : ModuleType
):
    """
    Asserts that a search whose pages hold fewer items than the first page's
    `total_count` ends the run nonzero on an error annotation.
    """
    searched("", None, [pull("ada", 1, "Fix")] * 100, [], total=101)

    with raises(SystemExit) as exited:
        task.release_notes()

    assert exited.value.code == 1
    output = capsys.readouterr().out
    assert "`repo:owner/repo is:pr is:merged base:main`" in output
    assert "returned 100," in output


def test_a_search_returning_more_items_than_its_total_passes(
    searched : Callable,
    task     : ModuleType
):
    """
    Asserts that a pull request merged between two page reads, which leaves
    the pages holding more items than the first page's `total_count`, still
    builds the notes.
    """
    searched(
        "",
        None,
        [pull("ada", 1, "Fix")] * 100,
        [pull("ada", 1, "Fix")] * 2,
        total = 101
    )

    assert len(task.release_notes().splitlines()) == 103


def test_a_version_a_draft_carries_refreshes_its_notes(
    fp        : FakeProcess,
    refreshed : list[str],
    searched  : Callable,
    task      : ModuleType,
    viewed    : Callable[..., None]
):
    """
    Asserts that the cut of a version a draft carries refreshes that draft
    and creates none.
    """
    viewed(draft=True, target="4f1c2e9", url="https://example.test/old")
    searched("", None, [pull("ada", 1, "Fix", "🐞 bug")], total=1)

    assert task.Outcome.cut("0.2.0") == task.Outcome(
        release = task.Release(
            draft  = True,
            target = "4f1c2e9",
            url    = "https://example.test/untagged-2"
        ),
        state   = "refreshed",
        version = "0.2.0"
    )
    assert len(fp.calls) == 4
    assert refreshed == ["## 🐞 Bugs\n- Fix by @ada in https://example.test/pull/1"]


def test_a_version_no_release_carries_gets_a_draft(
    created  : list[str],
    searched : Callable,
    task     : ModuleType,
    viewed   : Callable[..., None]
):
    """
    Asserts that the cut of a version no release carries, which `gh` reports
    as not found, creates the draft and reports it.
    """
    viewed(stderr="release not found\n")
    searched("", None, [pull("ada", 1, "Fix", "🐞 bug")], total=1)

    assert task.Outcome.cut("0.2.0") == task.Outcome(
        release = task.Release(
            draft  = True,
            target = "main",
            url    = "https://example.test/untagged-1"
        ),
        state   = "created",
        version = "0.2.0"
    )
    assert created == ["## 🐞 Bugs\n- Fix by @ada in https://example.test/pull/1"]


def test_the_notes_group_the_pulls_merged_since_the_latest_release(
    searched : Callable,
    task     : ModuleType
):
    """
    Asserts that the search is bounded by the latest release's
    publication, that each pull request files under the first category of
    `.github/release.yml` whose label it carries, that unlabeled ones fall
    under the `*` category, that a category with none is left out, and that
    every page of results is read.
    """
    searched(
        " merged:>2026-11-01T12:00:00Z",
        "2026-11-01T12:00:00Z",
        [
            pull("ada", 1, "Both", "🗜️ build", "🐞 bug"),
            pull("bo", 2, "Plain"),
            *[pull("di", 4, "Same")] * 98
        ],
        [pull("cy", 3, "Docs", "📗 docs")],
        total = 101
    )

    assert task.release_notes() == "\n\n".join(
        [
            "## 🐞 Bugs\n- Both by @ada in https://example.test/pull/1",
            "## 📗 Documentation\n- Docs by @cy in https://example.test/pull/3",
            "## Other\n- Plain by @bo in https://example.test/pull/2\n"
            + "\n".join(["- Same by @di in https://example.test/pull/4"] * 98)
        ]
    )


def test_the_outputs_name_the_path_the_address_and_the_version(
    state    : str,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that each outcome appends its `state`, `url`, and `version`
    outputs after whatever the file already holds, whether or not the run
    then fails.
    """
    outputs = tmp_path / "outputs"
    outputs.write_text("earlier=1\n")
    release = task.Release(draft=True, target="main", url="https://example.test/0.2.0")
    outcome = task.Outcome(release=release, state=task.State(state), version="0.2.0")

    with raises(SystemExit) if state == "published" else nullcontext():
        outcome.write(outputs)

    assert outputs.read_text() == "\n".join(
        [
            "earlier=1",
            f"state={state}",
            "url=https://example.test/0.2.0", "version=0.2.0", ""
        ]
    )


def test_the_version_comes_from_the_manifest(task: ModuleType, tmp_path: Path):
    """
    Asserts that the cut reads `[project].version` out of the manifest it
    is given.
    """
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text('[project]\nname = "scotch"\nversion = "4.7.1"\n')

    assert task.version(manifest) == "4.7.1"
