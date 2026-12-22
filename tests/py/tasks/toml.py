"""
Pins that `repo:toml` settles the form the `hk` TOML check accepts in the
`[tool.uv]` table an exemption the lift writes leaves misaligned.

Each case runs the task through its own shebang on `taplo` from the
project's tools.
"""

from pathlib    import Path
from pytest     import Config
from shutil     import copy2
from subprocess import run

from scotch.pins.schemas import Exemption, Pardon


def test_the_task_aligns_the_table_an_exemption_writes(
    pytestconfig : Config,
    tmp_path     : Path
):
    """
    Asserts that `repo:toml` leaves `pyproject.toml` passing its own
    `--check --diff` after the lift wrote an exemption into it, which fails
    that check beforehand.
    """
    task = pytestconfig.rootpath / ".mise" / "tasks" / "repo" / "toml"
    copy2(pytestconfig.rootpath / "pyproject.toml", tmp_path / "pyproject.toml")

    Pardon(
        kind  = Exemption.UV,
        name  = "pardoned",
        path  = Path("pyproject.toml"),
        value = "2026-01-01T00:00:00Z"
    ).apply(tmp_path)

    check = [task, "--check", "--diff", tmp_path / "pyproject.toml"]

    assert run(check, check=False, cwd=tmp_path).returncode != 0
    assert run([task, tmp_path / "pyproject.toml"], check=False).returncode == 0
    assert run(check, check=False, cwd=tmp_path).returncode == 0
