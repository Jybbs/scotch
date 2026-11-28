"""
Pins how `gha:order` decides which commit a `♟️ Deploy` run builds and
whether it builds one, the commands it sends GitHub, and the outputs it
writes for the `⏳ Order` job.

Each case loads the script in the test process and answers each command it
runs through pytest-subprocess, so no case reaches GitHub.
"""

from pathlib import Path
from pytest  import mark, param, raises
from pytest_subprocess.fake_process import FakeProcess
from subprocess import CalledProcessError
from types      import ModuleType

HEAD = "9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c"


def register(answers: dict[str, str], fp: FakeProcess):
    """
    Answers the commits API's lookup of each ref in `answers` with the full
    hash it maps to.
    """
    for ref, answer in answers.items():
        fp.register(
            [
                "gh", "api",
                f"repos/{{owner}}/{{repo}}/commits/{ref}",
                "--header", "Accept: application/vnd.github.sha"
            ],
            stdout = answer
        )


@mark.parametrize("event", ["WORKFLOW_DISPATCH", "WORKFLOW_RUN"])
@mark.parametrize(
    ("commit", "resolved"),
    [
        param("a1b2c3d", "a1b2c3d4e5f60718293a4b5c6d7e8f9011223344", id="older"),
        param("b2c3d4e", "b2c3d4e5f60718293a4b5c6d7e8f901122334455", id="unmerged")
    ]
)
@mark.parametrize(
    ("count", "skip"),
    [param(0, "false", id="no-store"), param(1, "true", id="store-follows")]
)
def test_a_run_on_main_for_another_commit_builds_the_head_of_main(
    commit   : str,
    count    : int,
    event    : str,
    fp       : FakeProcess,
    resolved : str,
    skip     : str,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run dispatched on `main`, or started by `workflow_run`,
    for any commit other than the one `main` points at, older on `main` or
    on no branch `main` holds, builds the commit `main` points at in its place, and skips the build
    exactly where `gh run list` counts a `♟️ Store` push run on that commit,
    which starts a deploy of its own.
    """
    outputs = tmp_path / "outputs"

    register({"heads/main": HEAD, commit: resolved}, fp)
    fp.register(["gh", "run", "list", fp.any()], stdout=f"{count}\n")
    task.Deploy(
        commit = commit,
        event  = task.Event[event],
        ref    = "refs/heads/main"
    ).order(
        outputs
    )

    assert outputs.read_text() == f"commit={HEAD}\nskip={skip}\n"
    assert list(fp.calls)[-1] == [
        "gh", "run", "list", "--commit", HEAD, "--event", "push",
        "--jq", "length", "--json", "databaseId", "--workflow", "store.yml"
    ]


def test_a_dispatch_on_another_branch_builds_without_a_lookup(
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run dispatched on a branch other than `main` reads no
    commit and skips nothing, so it builds and checks that branch's site,
    which the deploy job then leaves unpublished.
    """
    outputs = tmp_path / "outputs"

    task.Deploy(
        commit = "a1b2c3d",
        event  = task.Event.WORKFLOW_DISPATCH,
        ref    = "refs/heads/50/x"
    ).order(
        outputs
    )

    assert outputs.read_text() == "commit=a1b2c3d\nskip=false\n"
    assert list(fp.calls) == []


@mark.parametrize(
    ("count", "skip"),
    [param(1, "true", id="store-follows"), param(0, "false", id="no-store")]
)
def test_a_push_leaves_the_publish_to_its_store_run(
    count    : int,
    fp       : FakeProcess,
    skip     : str,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a push builds its own commit and skips the build exactly
    where `gh run list` counts a `♟️ Store` push run on that commit, and
    never reads `main`.
    """
    outputs = tmp_path / "outputs"

    fp.register(["gh", "run", "list", fp.any()], stdout=f"{count}\n")
    (
        task.Deploy(commit=HEAD, event=task.Event.PUSH, ref="refs/heads/main")
            .order(outputs)
    )

    assert outputs.read_text() == f"commit={HEAD}\nskip={skip}\n"
    assert list(fp.calls) == [
        [
            "gh", "run", "list", "--commit", HEAD, "--event", "push",
            "--jq", "length", "--json", "databaseId", "--workflow", "store.yml"
        ]
    ]


@mark.parametrize(
    ("answers", "commit", "event", "failing"),
    [
        param({}, HEAD, "push", ("run", "list"), id="store-runs"),
        param({}, HEAD, "workflow_dispatch", ("api",), id="main"),
        param({}, HEAD, "workflow_run", ("api",), id="main-on-a-store-run"),
        param(
            {"a1b2c3d": "a1b2c3d" + "0" * 33, "heads/main": HEAD},
            "a1b2c3d",
            "workflow_dispatch",
            ("run", "list"),
            id = "store-runs-on-a-dispatch"
        ),
        param(
            {"heads/main": HEAD},
            "deadbee",
            "workflow_dispatch",
            ("api",),
            id = "ref-github-cannot-resolve"
        )
    ]
)
def test_a_failed_lookup_fails_the_job(
    answers  : dict[str, str],
    commit   : str,
    event    : str,
    failing  : tuple[str, ...],
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a failed `gh` lookup raises rather than deciding the
    publish, and writes no output. The lookup is of the store runs on a push
    or on a run dispatched for an older commit, of the commit `main` points
    at, or of the commit a dispatch's `ref` input names.
    """
    outputs = tmp_path / "outputs"

    register(answers, fp)
    fp.register(["gh", *failing, fp.any()], returncode=1, stdout="0\n")

    with raises(CalledProcessError):
        (
            task.Deploy(
                commit = commit,
                event  = task.Event(event),
                ref    = "refs/heads/main"
            )
                .order(outputs)
        )

    assert not outputs.exists()


@mark.parametrize("event", ["WORKFLOW_DISPATCH", "WORKFLOW_RUN"])
@mark.parametrize(
    "commit",
    [param(HEAD, id="current"), param(HEAD[:7], id="current-short")]
)
def test_a_run_on_main_for_its_head_builds_that_commit(
    commit   : str,
    event    : str,
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run dispatched on `main`, or started by `workflow_run`,
    for the commit `main` points at, whether named by its full hash or a
    short one, builds the commit it was started for and reads no `♟️ Store`
    runs.
    """
    outputs = tmp_path / "outputs"
    outputs.write_text("earlier=1\n")

    register({"heads/main": HEAD, commit: HEAD}, fp)
    task.Deploy(
        commit = commit,
        event  = task.Event[event],
        ref    = "refs/heads/main"
    ).order(
        outputs
    )

    assert outputs.read_text() == f"earlier=1\ncommit={commit}\nskip=false\n"
    assert [call[1] for call in fp.calls] == ["api", "api"]


def test_the_run_reads_the_variables_the_step_sets(task: ModuleType):
    """
    Asserts that the run reads the commit it builds, the event, which a
    `workflow_run` run names as such, and the ref from `COMMIT`, `EVENT`,
    and `REF`.
    """
    assert task.Deploy.from_environ(
        {
            "COMMIT" : HEAD,
            "EVENT"  : "push",
            "REF"    : "refs/heads/main"
        }
    ) == task.Deploy(commit=HEAD, event=task.Event.PUSH, ref="refs/heads/main")
    assert task.Deploy.from_environ(
        {
            "COMMIT" : HEAD,
            "EVENT"  : "workflow_run",
            "REF"    : "refs/heads/main"
        }
    ).event is task.Event.WORKFLOW_RUN
