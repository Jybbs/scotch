"""
Pins how `gha:scope` chooses the jobs of a `♟️ CI` run from the files its
pull request changes, under the filters the worktree declares.

Each case loads the script in the test process and answers the command it
runs through pytest-subprocess, so no case reaches GitHub.
"""

from pathlib import Path
from pytest  import mark, param, raises
from pytest_subprocess.fake_process import FakeProcess
from subprocess import CalledProcessError
from types      import ModuleType

pytestmark = mark.usefixtures("from_root")


def listing(files: str, fp: FakeProcess, returncode: int = 0):
    """
    Answers the list of the files pull request 7 changes with `files`, one
    to a line.
    """
    fp.register(
        [
            "gh", "api", "repos/{owner}/{repo}/pulls/7/files",
            "--jq", ".[] | .filename, (.previous_filename // empty)", "--paginate"
        ],
        returncode = returncode,
        stdout     = files
    )


def test_a_lookup_that_fails_writes_no_choice(
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a failing list of files raises, so the job fails, and
    writes no output.
    """
    listing("", fp, returncode=1)
    outputs = tmp_path / "outputs"

    with raises(CalledProcessError):
        task.Scope.from_environ({"PULL_REQUEST": "7"}).write(outputs)

    assert not outputs.exists()


def test_a_run_with_no_pull_request_takes_every_job(
    fp       : FakeProcess,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that a dispatched run appends `true` for every job without
    dropping earlier outputs, and sends no command.
    """
    outputs = tmp_path / "outputs"
    outputs.write_text("earlier=1\n")
    task.Scope.from_environ({"PULL_REQUEST": ""}).write(outputs)

    assert outputs.read_text() == "earlier=1\ncheck=true\nsite=true\n"
    assert not list(fp.calls)


@mark.parametrize(
    ("files", "check", "site"),
    [
        param("src/scotch/games/board.py\n", "true", "false", id="package"),
        param("docs/pages/index.md\n", "false", "true", id="site"),
        param("tests/site/theme.ts\n", "false", "true", id="site-suite"),
        param("rust/Cargo.toml\n", "true", "true", id="crate"),
        param(".github/workflows/ci.yml\n", "true", "true", id="workflow"),
        param("docs/pages/index.md\nsrc/scotch/x.py\n", "true", "true", id="both"),
        param("docs/pages/a.md\nsrc/scotch/a.py\n", "true", "true", id="renamed"),
        param("", "false", "false", id="nothing"),
        param("docs/pages/a.md\n" * 3000, "true", "true", id="list-cut-short")
    ]
)
def test_each_job_runs_where_a_changed_file_fires_its_filter(
    check    : str,
    files    : str,
    fp       : FakeProcess,
    site     : str,
    task     : ModuleType,
    tmp_path : Path
):
    """
    Asserts that each job reads `true` where a changed file fires its
    patterns, and both where the list of files may be cut short.
    """
    listing(files, fp)
    outputs = tmp_path / "outputs"
    task.Scope.from_environ({"PULL_REQUEST": "7"}).write(outputs)

    assert outputs.read_text() == f"check={check}\nsite={site}\n"
