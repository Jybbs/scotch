"""
Pins which changes make a second `mise run rs:coverage` run the
task again, meaning an edit to a tracked file such as one under
`rust/src/`, `tests/py/`, or `docs/`, other arguments, or a deleted
`rust/target/lcov.info`, and that a second run on an unchanged tree or after
an edit to an ignored file runs nothing, and that `mise run py:coverage`
runs again after a task changes.

Each case runs the task through `mise run` from a scratch git checkout
holding a copy of it, with stand-ins for `cargo`, `pytest`, `rustc`, and
`uv` first on `PATH`, and stand-ins for the LLVM tools in the `bin` folder
beside the library folder the stand-in `rustc` prints, where the stand-in
`pytest` leaves a file behind each time it runs.
"""

from collections.abc  import Callable
from common.stand_ins import Launcher, StandIn
from pathlib          import Path
from pytest           import Config, MonkeyPatch, mark, param
from shutil           import copy2
from subprocess       import run


def edit(path: str) -> Callable[[Path], object]:
    """
    Builds a change that gives the file `path` names a line of content.
    """
    return lambda checkout: (checkout / path).write_text("// edited\n")


@mark.parametrize(
    ("change", "arguments", "reruns"),
    [
        param(lambda checkout: None, [], False, id = "nothing-changed"),
        param(edit("rust/src/lib.rs"), [], True, id = "rust-source-edited"),
        param(edit("tests/py/test_x.py"), [], True, id = "test-edited"),
        param(edit("docs/x.md"), [], True, id = "docs-edited"),
        param(
            edit("src/scotch/games/readers.x.so"),
            [],
            False,
            id = "ignored-file-edited"
        ),
        param(
            lambda checkout: None, ["--no-header"], True,
            id = "other-arguments"
        ),
        param(
            lambda checkout: (checkout / "rust" / "target" / "lcov.info").unlink(),
            [],
            True,
            id = "report-deleted"
        )
    ]
)
def test_mise_runs_the_coverage_again_only_where_a_source_or_output_moved(
    arguments    : list[str],
    change       : Callable[[Path], object],
    launcher     : Launcher,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    reruns       : bool,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
):
    """
    Asserts that a second `mise run rs:coverage` runs `pytest` again
    only where a tracked file changed, it received other arguments, or
    `rust/target/lcov.info` is gone since the first, and otherwise exits
    without running it, an edit to an ignored file included.
    """
    (checkout := tmp_path / "checkout").mkdir()
    (tasks := checkout / ".mise" / "tasks" / "rs").mkdir(parents=True)
    copy2(pytestconfig.rootpath / ".mise" / "tasks" / "rs" / "coverage", tasks)
    (checkout / "mise.toml").write_text(
        f'[env]\n_.path = ["{tmp_path}"]\n\n'
        "[settings.task]\nsource_freshness_hash_contents = true\n"
    )
    (checkout / ".gitignore").write_text("*.so\n/rust/target\n")
    for source in (
        "docs/x.md", "rust/src/lib.rs",
        "src/scotch/games/readers.x.so", "tests/py/test_x.py"
    ):
        (checkout / source).parent.mkdir(exist_ok=True, parents=True)
        (checkout / source).touch()
    (checkout / "rust" / "target").mkdir()
    run(["git", "init", "-q"], check=True, cwd=checkout)

    (tmp_path / "lib").mkdir()
    (tools := tmp_path / "bin").mkdir()
    for tool in ("llvm-cov", "llvm-profdata"):
        launcher.link(tools, tool, "exit 0")
    monkeypatch.setenv("MISE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(checkout))
    stand_in("cargo", 'case "$*" in *json*) echo \'{"executable":"/x"}\';; esac')
    stand_in("rustc", f'echo "{tmp_path / "lib"}"')
    stand_in("uv")
    pytest = stand_in("pytest", f'touch "{tmp_path / "ran"}"')
    ran    = tmp_path / "ran"

    first = pytest.start(["mise", "run", "rs:coverage"], checkout)
    assert first.returncode == 0, first.stderr
    ran.unlink()
    change(checkout)

    second = pytest.start(["mise", "run", "rs:coverage", *arguments], checkout)
    assert second.returncode == 0, second.stderr
    assert ran.exists() == reruns


def test_mise_runs_the_python_coverage_again_where_a_task_changed(
    launcher     : Launcher,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
):
    """
    Asserts that a second `mise run py:coverage` runs `pytest` again where a
    task under `.mise/tasks/` changed since the first, since the suite also
    reads the tasks it covers.
    """
    (checkout := tmp_path / "checkout").mkdir()
    (tasks := checkout / ".mise" / "tasks" / "py").mkdir(parents=True)
    copy2(pytestconfig.rootpath / ".mise" / "tasks" / "py" / "coverage", tasks)
    (tasks / "test").touch()
    (checkout / "mise.toml").write_text(
        f'[env]\n_.path = ["{tmp_path}"]\n\n'
        "[settings.task]\nsource_freshness_hash_contents = true\n"
    )
    (checkout / ".gitignore").write_text("/.cache/\n")
    run(["git", "init", "-q"], check=True, cwd=checkout)

    monkeypatch.setenv("MISE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(checkout))
    report = checkout / ".cache" / "coverage" / "html"
    pytest = stand_in(
        "pytest",
        f'mkdir -p "{report}"\ntouch "{report / "index.html"}" "{tmp_path / "ran"}"'
    )
    ran = tmp_path / "ran"

    first = pytest.start(["mise", "run", "py:coverage"], checkout)
    assert first.returncode == 0, first.stderr
    ran.unlink()
    edit(".mise/tasks/py/test")(checkout)

    second = pytest.start(["mise", "run", "py:coverage"], checkout)
    assert second.returncode == 0, second.stderr
    assert ran.exists()
