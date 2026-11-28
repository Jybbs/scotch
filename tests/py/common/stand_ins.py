"""
Holds the records the task tests build around stand-in executables, meaning
the `Launcher` every stand-in links to, `Wrapper`, the `StandIn` a task
test puts first on `PATH` for the program a wrapper or a task runs, the
`Scratch` checkout `tests/py/tasks/lock.py` runs each `lock` task in, and
the `Affected` checkout `tests/py/tasks/affected.py` runs `py:affected` in.
"""

from collections.abc import Sequence
from os              import environ, pathsep
from pathlib         import Path
from pydantic        import BaseModel
from shutil          import copy2
from stat            import S_IMODE
from subprocess      import CompletedProcess, run


class Launcher(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The one executable every stand-in of a test session links to, which runs
    the shell script `link` wrote beside the link it is called through.
    """

    path: Path
    """
    The executable's file.
    """

    def environment(self, folder: Path) -> dict[str, str]:
        """
        Names the variables a command reaches the stand-ins in `folder`
        through, meaning `PATH` with `folder` first.

        Returns:
            Each variable's name, paired with its value.
        """
        return {"PATH": f"{folder}{pathsep}{environ['PATH']}"}

    def link(self, folder: Path, program: str, script: str):
        """
        Puts a stand-in for `program` in `folder`, linked to the executable
        unless a link stands there already, and writes beside it the shell
        `script` it runs.
        """
        (folder / f"{program}.sh").write_text(script)

        if not (stand_in := folder / program).is_symlink():
            stand_in.symlink_to(self.path)

    @classmethod
    def written(cls, folder: Path) -> "Launcher":
        """
        Writes the executable into `folder`.
        """
        (path := folder / "stand-in").write_text(
            '#!/bin/sh\n. "$0.sh"\n'
        )
        path.chmod(0o755)

        return cls(path=path)


class Wrapper(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One wrapper under `.mise/bin`, beside the project and the program it
    hands `uv run` and the folder each case calls it from.
    """

    path: Path
    """
    The wrapper's file.
    """

    @property
    def program(self) -> Path:
        """
        Locates the program of the wrapper's name in the project's `.venv`.
        """
        return self.project / ".venv" / "bin" / self.path.name

    @property
    def project(self) -> Path:
        """
        Resolves the project holding the wrapper, two folders above the one
        it sits in.
        """
        return self.path.parents[2].resolve()

    @property
    def tests(self) -> Path:
        """
        Locates the project's `tests` folder, a subfolder each case calls
        the wrapper from.
        """
        return self.project / "tests"


class Affected(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A scratch git checkout holding the `py:affected` and `py:full` tasks,
    its own mise configuration, and a stand-in `pytest` logging the
    arguments of each call it receives.
    """

    launcher: Launcher
    """
    The executable the checkout's stand-ins link to.
    """

    project: Path
    """
    The worktree root, whose `.mise/tasks/py/` holds the tasks.
    """

    root: Path
    """
    The checkout's root, holding its files, its stand-ins, and its log.
    """

    @property
    def calls(self) -> list[str]:
        """
        Reads the arguments of each call the stand-in `pytest` logged, in
        the order the tasks made them.
        """
        return (self.root / ".calls").read_text().splitlines()

    @property
    def flags(self) -> list[str]:
        """
        Reads the arguments of the last call the stand-in `pytest` logged.
        """
        return self.calls[-1].split()

    @property
    def stand_ins(self) -> Path:
        """
        Locates the directory holding the stand-ins, which the tasks find
        first on `PATH`.
        """
        return self.root / ".bin"

    @classmethod
    def laid(cls, launcher: Launcher, project: Path, root: Path) -> "Affected":
        """
        Lays out a checkout in `root` holding `fixture.txt` and `module.py`,
        a copy of the two tasks, and a mise configuration hashing the
        contents of task sources, in a git repository ignoring the log, the
        stand-ins, and mise's own state.
        """
        affected = cls(launcher=launcher, project=project, root=root)
        tasks    = root / ".mise" / "tasks" / "py"
        tasks.mkdir(parents=True)
        affected.stand_ins.mkdir()

        for name in ("affected", "full"):
            copy2(project / ".mise" / "tasks" / "py" / name, tasks / name)

        (root / ".mise" / "config.toml").write_text(
            "[settings.task]\nsource_freshness_hash_contents = true\n"
        )
        (root / ".gitignore").write_text(".bin/\n.cache/\n.calls\n")
        run(["git", "init", "--quiet"], check=True, cwd=root)
        affected.write(**{"fixture.txt": "one", "module.py": "one"})

        return affected

    def run(self, *arguments: str, status: int = 0) -> CompletedProcess[str]:
        """
        Runs `mise run py:affected` from the checkout with `arguments`,
        against a stand-in `pytest` exiting with `status`, with the
        stand-ins first on `PATH` and mise's data, state, cache, and
        configuration folders inside the checkout's `.cache`.
        """
        self.launcher.link(
            self.stand_ins,
            "pytest",
            f'echo "$*" >> "{self.root / ".calls"}"\nexit {status}\n'
        )
        mise = self.root / ".cache" / "mise"

        return run(
            ["mise", "run", "--quiet", "py:affected", "--", *arguments],
            capture_output = True,
            check          = False,
            cwd            = self.root,
            text           = True,
            env            = {
                **environ,
                **self.launcher.environment(self.stand_ins),
                "MISE_AUTO_INSTALL"         : "false",
                "MISE_CACHE_DIR"            : str(mise / "cache"),
                "MISE_CONFIG_DIR"           : str(mise / "config"),
                "MISE_DATA_DIR"             : str(mise / "data"),
                "MISE_STATE_DIR"            : str(mise / "state"),
                "MISE_TRUSTED_CONFIG_PATHS" : str(self.root)
            }
        )

    def write(self, **files: str | None):
        """
        Writes each file `files` maps a name to, holding the text given or
        removed where the text is `None`.
        """
        for name, text in files.items():
            if text is None:
                (self.root / name).unlink(missing_ok=True)
            else:
                (self.root / name).parent.mkdir(exist_ok=True, parents=True)
                (self.root / name).write_text(text)


class Scratch(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A scratch checkout holding `.mise/mise.lock`, beside the stand-ins the
    `lock` tasks run against.
    """

    launcher: Launcher
    """
    The executable the checkout's stand-ins link to.
    """

    project: Path
    """
    The worktree root, whose `.mise/tasks/lock/` holds the tasks and whose
    `.mise/lib/` holds the functions they source.
    """

    root: Path
    """
    The directory holding the checkout and the stand-ins.
    """

    mode: int = 0o644
    """
    The permission bits the checkout's `.mise/mise.lock` starts with.
    """

    text: str = '[[tools.python]]\nversion = "3.14.6"\n'
    """
    The text the checkout's `.mise/mise.lock` starts with.
    """

    @property
    def calls(self) -> list[str]:
        """
        Reads each call the stand-ins logged, in the order the task made
        them.
        """
        return (self.root / "calls.log").read_text().splitlines()

    @property
    def lockfile(self) -> Path:
        """
        Locates `.mise/mise.lock` inside the checkout.
        """
        return self.root / "checkout" / ".mise" / "mise.lock"

    @property
    def pristine(self) -> tuple[str, int]:
        """
        Pairs the lockfile's starting text and permission bits, the residue
        a `lock:check` run is held to whatever its verdict.
        """
        return self.text, self.mode

    @property
    def residue(self) -> tuple[str, int]:
        """
        Reads the text and the permission bits of the checkout's
        `.mise/mise.lock`, which a run leaves at `pristine` wherever it
        keeps the lockfile whole.
        """
        return (
            self.lockfile.read_text(),
            S_IMODE(self.lockfile.stat().st_mode)
        )

    @property
    def script(self) -> Path:
        """
        Names the task script `add_script` writes, relative to the checkout,
        as the tasks pass it to `uv`.
        """
        return Path(".mise") / "tasks" / "gha" / "scoresheet.py"

    @property
    def stand_ins(self) -> Path:
        """
        Locates the directory holding the stand-ins, which the task finds
        first on `PATH`.
        """
        return self.root / "bin"

    def add_script(self):
        """
        Writes into the checkout, at the path `script` names, a task script
        whose inline metadata declares its own dependencies.
        """
        file = self.lockfile.parents[1] / self.script
        file.parent.mkdir(parents=True)
        file.write_text('# /// script\n# dependencies = ["minijinja"]\n# ///\n')

    def run(
        self,
        task       : str = "check",
        *arguments : str,
        bun        : str = "exit 0",
        cargo      : str = "exit 0",
        deny       : str = "exit 0",
        gh         : str = "exit 0",
        ignore     : str = "",
        mise       : str = "exit 0",
        scotch     : str = "exit 0",
        uv         : str = "exit 0"
    ) -> CompletedProcess[str]:
        """
        Runs the `lock` task `task` names from the checkout with `arguments`
        and `AUDIT_IGNORE` set to `ignore`, against stand-ins for `bun`,
        `cargo`, `cargo-deny`, `gh`, `mise`, `scotch`, and `uv` that each
        log their call and then run the shell line `bun`, `cargo`, `deny`,
        `gh`, `mise`, `scotch`, or `uv` holds.
        """
        for name, line in {
            "bun"        : bun,
            "cargo"      : cargo,
            "cargo-deny" : deny,
            "gh"         : gh,
            "mise"       : mise,
            "scotch"     : scotch,
            "uv"         : uv
        }.items():
            self.launcher.link(
                self.stand_ins,
                name,
                f'echo "{name} $*" >> "{self.root / "calls.log"}"\n{line}\n'
            )

        return run(
            [self.project / ".mise" / "tasks" / "lock" / task, *arguments],
            capture_output = True,
            check          = False,
            cwd            = self.lockfile.parents[1],
            env            = {**environ, "AUDIT_IGNORE": ignore},
            text           = True
        )


class StandIn(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A stand-in for the program `program` names that writes each argument it
    receives to a log, one per line, and then runs the shell line its test
    gave it, `exit 0` unless the test names another.
    """

    program: str
    """
    The name of the program the stand-in answers for, such as `uv`.
    """

    root: Path
    """
    The directory holding the stand-in and its log.
    """

    @property
    def arguments(self) -> list[str]:
        """
        Reads the arguments the stand-in received, in the order it received
        them.
        """
        return (self.root / "arguments.log").read_text().splitlines()

    def run(self, wrapper: Wrapper, *arguments: str) -> CompletedProcess[str]:
        """
        Runs `wrapper` with `arguments` from the project's `tests` folder.
        """
        return self.start([wrapper.path, *arguments], wrapper.tests)

    def start(self, command: Sequence[str | Path], cwd: Path) -> CompletedProcess[str]:
        """
        Starts `command` from `cwd`, where the stand-in answers for
        `program` wherever the command reaches it by name.
        """
        return run(command, capture_output=True, check=False, cwd=cwd, text=True)
