"""
Pins the facts `.mise/config.toml` declares for mise itself:

- The setting that compares task sources by their contents rather than by
  their timestamps
- The condition the `tests-link` check of `mise doctor project` passes on,
  run in a scratch folder with the link in place, with it pointing
  elsewhere or at nothing, and with a real folder standing where the link
  belongs
- The command each lockfile check runs, and the status it exits with,
  against a stand-in for that command's program
- The script search of the `script-locks` check, which passes on an empty
  task folder and fails on a missing one
"""

from collections.abc  import Callable
from common.stand_ins import StandIn
from pathlib          import Path
from pytest           import Config, MonkeyPatch, fixture, mark, param
from subprocess       import run
from tomllib          import loads


def config(root: Path) -> dict[str, dict[str, object]]:
    """
    Reads the tables of `.mise/config.toml` under `root`.
    """
    return loads((root / ".mise" / "config.toml").read_text())


def test_task_sources_compare_by_their_contents(pytestconfig: Config):
    """
    Asserts that the config sets `task.source_freshness_hash_contents`, so a
    branch switch that restores a source's bytes reruns no task.
    """
    assert config(pytestconfig.rootpath)["settings"]["task"] == {
        "source_freshness_hash_contents": True
    }


@mark.parametrize(
    ("target", "status"),
    [
        param("../docs/node_modules", 0, id="linked"),
        param("../docs/other", 1, id="linked-elsewhere"),
        param(None, 1, id="a-real-folder")
    ]
)
def test_the_tests_link_check_passes_only_on_the_link(
    pytestconfig : Config,
    status       : int,
    target       : str | None,
    tmp_path     : Path
):
    """
    Asserts that the `tests-link` check exits zero where
    `tests/node_modules` links to `docs/node_modules` and one where it links
    elsewhere or a real folder stands in its place.
    """
    (tmp_path / "docs" / "node_modules").mkdir(parents=True)
    (tmp_path / "docs" / "other").mkdir()
    (tmp_path / "tests").mkdir()

    if target:
        (tmp_path / "tests" / "node_modules").symlink_to(target)
    else:
        (tmp_path / "tests" / "node_modules").mkdir()

    command = config(pytestconfig.rootpath)["doctor"]["checks"]["tests-link"]["run"]

    assert run(["sh", "-c", command], check=False, cwd=tmp_path).returncode == status


@fixture
def tasks(monkeypatch: MonkeyPatch, pytestconfig: Config, tmp_path: Path) -> Path:
    """
    Sets up a task folder beside the project's shared script search, holding
    an `.ignore` file that excludes every script and a ripgrep configuration
    that excludes every Python file.
    """
    (tmp_path / ".ripgreprc").write_text("--glob=!*.py\n")
    monkeypatch.setenv("RIPGREP_CONFIG_PATH", str(tmp_path / ".ripgreprc"))
    mise = tmp_path / ".mise"
    mise.mkdir()
    (mise / "lib").symlink_to(pytestconfig.rootpath / ".mise" / "lib")
    (mise / "tasks").mkdir()
    (mise / "tasks" / ".ignore").write_text("*.py\n")

    return mise / "tasks"


def test_the_script_locks_check_rejects_a_failed_search(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tasks        : Path,
    tmp_path     : Path
):
    """
    Asserts that the `script-locks` check passes on an empty search and
    fails where the search root is missing.
    """
    command = config(pytestconfig.rootpath)["doctor"]["checks"]["script-locks"]["run"]
    uv      = stand_in("uv")

    assert uv.start(["sh", "-c", command], tmp_path).returncode == 0
    tasks.rename(tmp_path / "missing")
    assert uv.start(["sh", "-c", command], tmp_path).returncode != 0
    assert not (tmp_path / "arguments.log").exists()


def test_the_script_locks_check_stops_on_the_first_failing_script(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tasks        : Path,
    tmp_path     : Path
):
    """
    Asserts that the `script-locks` check exits one where the first of two
    task scripts fails its lock check, though the second would pass.
    """
    for name in ("one.py", "two.py"):
        (tasks / name).write_text("# /// script\n# ///\n")

    command = config(pytestconfig.rootpath)["doctor"]["checks"]["script-locks"]["run"]
    failed  = tmp_path / "failed"
    uv      = stand_in("uv", f'[ -e "{failed}" ] || {{ : > "{failed}"; exit 1; }}')

    assert uv.start(["sh", "-c", command], tmp_path).returncode == 1


@mark.parametrize("status", [0, 1])
@mark.parametrize(
    ("check", "program", "arguments"),
    [
        param(
            "bun-lock",
            "bun",
            [
                "install", "--cwd", "docs",
                "--dry-run", "--frozen-lockfile", "--no-summary"
            ],
            id = "bun-lock"
        ),
        param(
            "cargo-lock",
            "cargo",
            [
                "metadata", "--format-version", "1",
                "--locked", "--manifest-path", "rust/Cargo.toml"
            ],
            id = "cargo-lock"
        ),
        param("mise-lock", "mise", ["lock", "--check", "--json"], id="mise-lock"),
        param(
            "script-locks",
            "uv",
            ["lock", "--check", "--script", ".mise/tasks/.two words.py"],
            id = "script-locks"
        ),
        param("uv-lock", "uv", ["lock", "--check"], id="uv-lock")
    ]
)
def test_a_lockfile_check_exits_with_its_command(
    arguments    : list[str],
    check        : str,
    program      : str,
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    status       : int,
    tasks        : Path,
    tmp_path     : Path
):
    """
    Asserts that each lockfile check runs the command `lock:check` runs for
    its lockfile and exits with that command's status, against a stand-in
    for the command's program and a task script declaring inline metadata.
    """
    (tasks / ".two words.py").write_text("# /// script\n# ///\n")
    command = config(pytestconfig.rootpath)["doctor"]["checks"][check]["run"]
    program = stand_in(program, f"exit {status}")

    assert program.start(["sh", "-c", command], tmp_path).returncode == status
    assert program.arguments == arguments


def test_the_tests_link_check_fails_on_a_dangling_link(
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Asserts that the `tests-link` check exits one where `tests/node_modules`
    links to a `docs/node_modules` that does not exist.
    """
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "node_modules").symlink_to("../docs/node_modules")
    command = config(pytestconfig.rootpath)["doctor"]["checks"]["tests-link"]["run"]

    assert run(["sh", "-c", command], check=False, cwd=tmp_path).returncode == 1
