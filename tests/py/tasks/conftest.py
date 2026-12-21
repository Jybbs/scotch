"""
Defines the fixtures the task tests share, each described where it is
defined.
"""

from collections.abc  import Callable
from common.stand_ins import Affected, Launcher, Scratch, StandIn
from pathlib          import Path
from pytest           import Config, MonkeyPatch, TempPathFactory, fixture


@fixture(scope="session")
def launcher(tmp_path_factory: TempPathFactory) -> Launcher:
    """
    Writes, once for the session, the `Launcher` every stand-in links to.
    """
    return Launcher.written(tmp_path_factory.mktemp("launcher"))


@fixture
def stand_in(
    launcher    : Launcher,
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
) -> Callable[..., StandIn]:
    """
    Builds a writer that puts a stand-in for the program it is given into
    `tmp_path`, first on `PATH`, logging each argument the program receives
    and then running the shell line it is given.
    """
    def write(program: str, line: str = "exit 0") -> StandIn:
        """
        Writes the stand-in for `program`, which runs `line` once it has
        logged its arguments.
        """
        launcher.link(
            tmp_path,
            program,
            f'printf "%s\\n" "$@" > "{tmp_path / "arguments.log"}"\n{line}\n'
        )
        for name, value in launcher.environment(tmp_path).items():
            monkeypatch.setenv(name, value)

        return StandIn(program=program, root=tmp_path)

    return write


@fixture
def affected(launcher: Launcher, pytestconfig: Config, tmp_path: Path) -> Affected:
    """
    Lays out an `Affected` checkout in `tmp_path`, before any run of
    `py:affected` has recorded its untraced files.
    """
    return Affected.laid(launcher, pytestconfig.rootpath, tmp_path)


@fixture
def recorded(affected: Affected) -> Affected:
    """
    Runs `py:affected` once in the `affected` checkout, which runs every
    test and records its untraced files, then empties the log of calls, so
    each test reads only the calls of its own runs.
    """
    affected.run()
    (affected.root / ".calls").write_text("")

    return affected


@fixture
def scratch(
    launcher     : Launcher,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    tmp_path     : Path
) -> Scratch:
    """
    Writes a checkout whose `.mise/mise.lock` holds `Scratch.text` at
    `Scratch.mode`, beside an empty `.mise/tasks`. It then puts the
    stand-ins first on `PATH` and names the worktree in `MISE_PROJECT_ROOT`,
    as `mise run` sets it.
    """
    scratch = Scratch(launcher=launcher, project=pytestconfig.rootpath, root=tmp_path)
    (scratch.lockfile.parent / "tasks").mkdir(parents=True)
    scratch.lockfile.write_text(scratch.text)
    scratch.lockfile.chmod(scratch.mode)
    scratch.stand_ins.mkdir()
    monkeypatch.setenv("MISE_PROJECT_ROOT", str(scratch.project))
    for name, value in launcher.environment(scratch.stand_ins).items():
        monkeypatch.setenv(name, value)

    return scratch
