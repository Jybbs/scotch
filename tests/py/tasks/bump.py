"""
Pins the `uv version` call `repo:bump` makes for each part of the version
it moves and for an exact version, which writes it into `pyproject.toml` and
relocks `uv.lock` with `UV_LOCKED` lifted.

Each case runs the task through its own shebang, either from the worktree
root with a stand-in `uv` first on `PATH` that logs each argument it
receives, or from a scratch project with `uv` itself.
"""

from collections.abc  import Callable
from common.stand_ins import StandIn
from pathlib          import Path
from pytest           import Config, MonkeyPatch, mark
from subprocess       import run
from tomllib          import loads


@mark.parametrize(
    ("version", "given"),
    [
        ("major", ["--bump", "major"]),
        ("minor", ["--bump", "minor"]),
        ("patch", ["--bump", "patch"]),
        ("0.2.3", ["0.2.3"]),
        ("0.10.0", ["0.10.0"]),
        ("1.4.0", ["1.4.0"])
    ]
)
def test_the_bump_moves_to_the_version_it_names_and_relocks(
    given        : list[str],
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    version      : str
):
    """
    Asserts that `repo:bump` hands `uv version` a part through `--bump`
    and an exact version above the present one as it is, beside
    `--no-locked` so the write to `uv.lock` lands, and exits as `uv` does.
    """
    uv     = stand_in("uv", "echo 0.2.2")
    result = uv.start(
        [pytestconfig.rootpath / ".mise" / "tasks" / "repo" / "bump", version],
        pytestconfig.rootpath
    )

    assert result.returncode == 0
    assert uv.arguments == ["version", *given, "--no-locked", "--no-sync"]


@mark.parametrize(
    "version",
    [
        "0.2.1", "0.2.2", "0.2", "0.2.3a1", "v0.2.3", "0.3.01", "0.3.0.1"
    ]
)
def test_the_bump_refuses_a_version_it_cannot_move_to(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    version      : str
):
    """
    Asserts that `repo:bump` exits 2 with a sentence, and asks `uv` for
    nothing past the present version, where the exact version it is given is
    not three numbers without leading zeros above that one.
    """
    uv     = stand_in("uv", "echo 0.2.2")
    result = uv.start(
        [pytestconfig.rootpath / ".mise" / "tasks" / "repo" / "bump", version],
        pytestconfig.rootpath
    )

    assert result.returncode == 2
    assert result.stderr == (
        f"`{version}` is not three numbers without leading zeros above 0.2.2.\n"
    )
    assert uv.arguments == ["version", "--short"]


def test_a_failing_bump_fails_the_task(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn]
):
    """
    Asserts that `repo:bump` exits nonzero where `uv version` does, so a
    bump `uv` refuses never reads as done.
    """
    assert stand_in("uv", "exit 2").start(
        [pytestconfig.rootpath / ".mise" / "tasks" / "repo" / "bump", "patch"],
        pytestconfig.rootpath
    ).returncode == 2


def test_an_exact_version_moves_the_manifest_and_the_lockfile(
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Asserts that `repo:bump` writes the exact version it is given into both
    `pyproject.toml` and `uv.lock` of a scratch project.
    """
    monkeypatch.setenv("UV_OFFLINE", "1")
    manifest = tmp_path / "pyproject.toml"
    manifest.write_text(
        '[project]\nname = "scratch"\nrequires-python = ">=3.15"\nversion = "0.2.2"\n'
    )
    run(["uv", "lock", "--no-locked"], check=True, cwd=tmp_path)
    run(
        [pytestconfig.rootpath / ".mise" / "tasks" / "repo" / "bump", "0.3.1"],
        check = True,
        cwd   = tmp_path
    )
    locked = loads((tmp_path / "uv.lock").read_text())["package"]

    assert loads(manifest.read_text())["project"]["version"] == "0.3.1"
    assert [package["version"] for package in locked] == ["0.3.1"]
