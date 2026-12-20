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
from json             import dumps
from pathlib          import Path
from pytest           import Config, MonkeyPatch, fixture, mark, param
from shutil           import copy2
from subprocess       import run


def edit(path: str) -> Callable[[Path], object]:
    """
    Builds a change that gives the file `path` names a line of content.
    """
    return lambda checkout: (checkout / path).write_text("// edited\n")


@fixture
def rust_checkout(
    launcher     : Launcher,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
) -> Path:
    """
    Copies the two Rust tasks into a checkout whose Cargo reports a test
    executable as JSON with spaces between its fields.
    """
    (checkout := tmp_path / "checkout").mkdir()
    (tasks := checkout / ".mise" / "tasks" / "rs").mkdir(parents=True)
    for task in ("coverage", "test"):
        copy2(pytestconfig.rootpath / ".mise" / "tasks" / "rs" / task, tasks)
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
    launcher.link(tools, "llvm-profdata", "exit 0")
    launcher.link(
        tools,
        "llvm-cov",
        """
        case "$*" in
          *"-object src/scotch/games/readers.x.so"*) echo "SF:rust/src/python.rs";;
          *) exit 1;;
        esac
        echo "LH:1"
        """
    )
    monkeypatch.setenv("MISE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("MISE_TRUSTED_CONFIG_PATHS", str(checkout))
    (venv := checkout / ".venv" / "bin").mkdir(parents=True)
    launcher.link(venv, "python", "echo src/scotch/games/readers.x.so")
    launcher.link(venv, "pytest", f'touch "{tmp_path / "ran"}"')
    stand_in("rustc", f'echo "{tmp_path / "lib"}"')
    stand_in("uv", f'echo "$*" >> "{tmp_path / "syncs"}"')
    stand_in(
        "cargo",
        f'''
        echo "$*" >> "{tmp_path / "calls"}"
        case "$*" in *json*) cat "{tmp_path / "artifacts"}";; esac
    '''
    )
    (tmp_path / "artifacts").write_text(
        dumps(
            {
                "executable" : str(venv / "pytest"),
                "reason"     : "compiler-artifact",
                "profile"    : {"test": True}
            }
        )
    )

    return checkout


@mark.parametrize(
    "artifacts",
    [
        "", "not JSON",
        "{}", '{"reason":"compiler-artifact","profile":{"test":true},"executable":42}'
    ]
)
def test_bad_cargo_output_fails_and_restores_the_install(
    artifacts     : str,
    rust_checkout : Path,
    tmp_path      : Path
):
    """
    Asserts that a missing or malformed test path fails coverage and
    reinstalls the ordinary extension.
    """
    (tmp_path / "artifacts").write_text(artifacts)
    result = run(["mise", "run", "rs:coverage"], capture_output=True, cwd=rust_checkout)

    assert result.returncode != 0
    syncs = (tmp_path / "syncs").read_text().splitlines()
    assert syncs == ["sync --locked --reinstall-package scotch"]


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
    arguments     : list[str],
    change        : Callable[[Path], object],
    rust_checkout : Path,
    reruns        : bool,
    tmp_path      : Path
):
    """
    Asserts that a second `mise run rs:coverage` runs `pytest` again
    only where a tracked file changed, it received other arguments, or
    `rust/target/lcov.info` is gone since the first, and otherwise exits
    without running it, an edit to an ignored file included.
    """
    ran      = tmp_path / "ran"
    checkout = rust_checkout

    first = run(["mise", "run", "rs:coverage"], capture_output=True, cwd=checkout)
    assert first.returncode == 0, first.stderr
    calls = (tmp_path / "calls").read_text().splitlines()
    assert calls.count("nextest run --locked") == 1
    assert calls.count("test --doc --locked") == 1
    ran.unlink()
    change(checkout)

    second = run(
        ["mise", "run", "rs:coverage", *arguments],
        capture_output = True,
        cwd            = checkout
    )
    assert second.returncode == 0, second.stderr
    assert ran.exists() == reruns


@mark.parametrize("failure", ["pytest", "uncovered"])
def test_coverage_failure_restores_the_install(
    failure       : str,
    launcher      : Launcher,
    rust_checkout : Path,
    tmp_path      : Path
):
    """
    Asserts that a failing Python suite or a report with no hits in the
    extension still replaces the instrumented extension with the ordinary
    one.
    """
    if failure == "pytest":
        launcher.link(rust_checkout / ".venv" / "bin", "pytest", "exit 1")
    else:
        launcher.link(
            tmp_path / "bin",
            "llvm-cov",
            'echo "SF:rust/src/python.rs"; echo "LH:0"; '
            'echo "SF:rust/src/lib.rs"; echo "LH:2"'
        )
    result = run(["mise", "run", "rs:coverage"], capture_output=True, cwd=rust_checkout)

    assert result.returncode != 0
    first, last = (tmp_path / "syncs").read_text().splitlines()
    assert "--profile=dev" in first
    assert last == "sync --locked --reinstall-package scotch"
