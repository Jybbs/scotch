"""
Pins how `gha:order` decides which commit a `♟️ Deploy` run builds and
whether its store jobs run, the commands it sends GitHub, and the outputs it
writes for the `⏳ Order` job.

Each case loads the script in the test process and answers each command it
runs through pytest-subprocess, so no case reaches GitHub.
"""

from pathlib import Path
from pytest  import mark, param, raises
from pytest_subprocess.fake_process import FakeProcess
from subprocess import CalledProcessError
from types      import ModuleType

BASE = "1a2b3c4d5e6f708192a3b4c5d6e7f80910213243"
HEAD = "9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c"


def compare(commit: str, files: str, fp: FakeProcess, base: str = BASE):
    """
    Answers the compare endpoint's list of the files that differ between
    `base` and `commit` with `files`, one to a line.
    """
    fp.register(
        [
            "gh", "api",
            f"repos/{{owner}}/{{repo}}/compare/{base}...{commit}",
            "--jq", ".files[].filename"
        ],
        stdout = files
    )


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


@mark.parametrize(
    ("files", "store"),
    [
        param("docs/pages/index.md\ntests/py/cli/index.py\n", "false", id="site-only"),
        param("docs/pages/index.md\nsrc/scotch/index/tables.py\n", "true", id="index"),
        param("rust/src/lib.rs\n", "true", id="crate"),
        param("src/scotch/cli/index.py\n", "true", id="command"),
        param(".mise/tasks/data/fetch\n", "true", id="task"),
        param("uv.lock\n", "true", id="lockfile"),
        param("src/scotch/docs/census.py\n", "false", id="census"),
        param("", "false", id="nothing"),
        param("docs/pages/index.md\n" * 300, "true", id="list-cut-short")
    ]
)
@mark.parametrize("event", ["PUSH", "WORKFLOW_DISPATCH"])
def test_the_store_runs_where_a_file_it_is_built_from_changed(
    event    : str,
    files    : str,
    fp       : FakeProcess,
    store    : str,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run reads the files that differ between its base and
    its commit and runs the store jobs exactly where one matches a path the
    store is built from, on a push and on a dispatch alike.
    """
    outputs = tmp_path / "outputs"

    compare(HEAD, files, fp)
    register({"heads/main": HEAD, HEAD: HEAD}, fp)
    task.Deploy(
        base   = BASE,
        commit = HEAD,
        event  = task.Event[event],
        ref    = "refs/heads/main"
    ).order(
        outputs
    )

    assert outputs.read_text() == f"commit={HEAD}\nstore={store}\n"


@mark.parametrize("base", ["", "0" * 40])
def test_a_run_with_no_base_runs_the_store_without_a_lookup(
    base     : str,
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run whose base is empty or all zeros, a dispatch naming
    none or a push creating the branch, runs the store jobs and reads no
    changed files.
    """
    outputs = tmp_path / "outputs"

    task.Deploy(
        base   = base,
        commit = "a1b2c3d",
        event  = task.Event.WORKFLOW_DISPATCH,
        ref    = "refs/heads/50/x"
    ).order(
        outputs
    )

    assert outputs.read_text() == "commit=a1b2c3d\nstore=true\n"
    assert list(fp.calls) == []


@mark.parametrize(
    ("commit", "resolved"),
    [
        param("a1b2c3d", "a1b2c3d4e5f60718293a4b5c6d7e8f9011223344", id="older"),
        param("b2c3d4e", "b2c3d4e5f60718293a4b5c6d7e8f901122334455", id="unmerged")
    ]
)
def test_a_dispatch_on_main_for_another_commit_builds_the_head_of_main(
    commit   : str,
    fp       : FakeProcess,
    resolved : str,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run dispatched on `main` for any commit other than the
    one `main` points at, older on `main` or on no branch `main` holds,
    builds the commit `main` points at in its place and reads the changed
    files up to that commit.
    """
    outputs = tmp_path / "outputs"

    register({"heads/main": HEAD, commit: resolved}, fp)
    compare(HEAD, "src/scotch/sources/sources.toml\n", fp)
    task.Deploy(
        base   = BASE,
        commit = commit,
        event  = task.Event.WORKFLOW_DISPATCH,
        ref    = "refs/heads/main"
    ).order(
        outputs
    )

    assert outputs.read_text() == f"commit={HEAD}\nstore=true\n"


@mark.parametrize("commit", [HEAD, HEAD[:7]])
def test_a_dispatch_on_main_for_its_head_builds_that_commit(
    commit   : str,
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a run dispatched on `main` for the commit `main` points at,
    whether named by its full hash or a short one, builds the commit it was
    started for.
    """
    outputs = tmp_path / "outputs"
    outputs.write_text("earlier=1\n")

    register({"heads/main": HEAD, commit: HEAD}, fp)
    compare(commit, "docs/pages/index.md\n", fp)
    task.Deploy(
        base   = BASE,
        commit = commit,
        event  = task.Event.WORKFLOW_DISPATCH,
        ref    = "refs/heads/main"
    ).order(
        outputs
    )

    assert outputs.read_text() == f"earlier=1\ncommit={commit}\nstore=false\n"


@mark.parametrize(
    ("event", "answers", "failing"),
    [
        param("push", {}, "compare", id="changed-files"),
        param("workflow_dispatch", {}, "commits", id="main"),
        param(
            "workflow_dispatch",
            {"deadbee": "deadbee" + "0" * 33, "heads/main": HEAD},
            "compare",
            id = "changed-files-on-a-dispatch"
        )
    ]
)
def test_a_failed_lookup_fails_the_job(
    answers  : dict[str, str],
    event    : str,
    failing  : str,
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a failed `gh` lookup raises rather than deciding the
    publish, and writes no output. The lookup is of the files a push
    changed, of the commit `main` points at, or of the files a dispatch's
    commit changed.
    """
    outputs = tmp_path / "outputs"
    commit  = "deadbee" if answers else HEAD

    register(answers, fp)
    fp.register(
        ["gh", "api", fp.regex(rf"repos/.*/{failing}/.*"), fp.any()],
        returncode = 1
    )

    with raises(CalledProcessError):
        (
            task.Deploy(
                base   = BASE,
                commit = commit,
                event  = task.Event(event),
                ref    = "refs/heads/main"
            )
                .order(outputs)
        )

    assert not outputs.exists()


def test_a_base_with_no_common_ancestor_runs_the_store(
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a compare answering that the base and the commit share no
    ancestor runs the store jobs, as a run with no base does.
    """
    outputs = tmp_path / "outputs"

    register({"heads/main": HEAD, HEAD: HEAD}, fp)
    fp.register(
        ["gh", "api", fp.regex(r"repos/.*/compare/.*"), fp.any()],
        returncode = 1,
        stderr     = f"gh: No common ancestor between {BASE} and {HEAD}. (HTTP 404)"
    )
    task.Deploy(
        base   = BASE,
        commit = HEAD,
        event  = task.Event.PUSH,
        ref    = "refs/heads/main"
    ).order(
        outputs
    )

    assert outputs.read_text() == f"commit={HEAD}\nstore=true\n"


def test_the_run_reads_the_variables_the_step_sets(task: ModuleType):
    """
    Asserts that the run reads the base, the commit it builds, the event,
    and the ref from `BASE`, `COMMIT`, `EVENT`, and `REF`.
    """
    assert task.Deploy.from_environ(
        {
            "BASE"   : BASE,
            "COMMIT" : HEAD,
            "EVENT"  : "push",
            "REF"    : "refs/heads/main"
        }
    ) == task.Deploy(
        base   = BASE,
        commit = HEAD,
        event  = task.Event.PUSH,
        ref    = "refs/heads/main"
    )
