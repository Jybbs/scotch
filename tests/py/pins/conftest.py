"""
Defines the fixtures the tests of `scotch.pins` share, each described where
it is defined.
"""

from collections.abc import Callable
from common.sample   import Sample
from functools       import partial
from json            import dumps
from pytest          import FixtureRequest, fixture
from pytest_subprocess.fake_popen   import FakePopen
from pytest_subprocess.fake_process import FakeProcess

from scotch.pins.trees import Tree


@fixture
def tree(sample: Sample) -> Tree:
    """
    Opens the tree over the sample checkout, every command run there
    starting with `PATH` alone.
    """
    return Tree(checkout=sample.checkout, environment={"PATH": "/usr/bin:/bin"})


@fixture
def locks(fp: FakeProcess, tree: Tree) -> Callable[..., None]:
    """
    Answers each `uv lock` a lift of the Python packages runs in a scratch
    project through the function it returns, the one upgrading `uv.lock`
    past the window with `upgrade` and the one resolving the pins no
    lockfile holds with `resolve`.
    """
    lock = [
        "mise", "-C", tree.root, "exec", "--",
        "uv", "lock", "--no-locked", "--no-python-downloads", "--project",
        fp.any(max=1, min=1)
    ]

    def answer(
        resolve : Callable[[FakePopen], None],
        upgrade : Callable[[FakePopen], None]
    ):
        """
        Registers both commands.
        """
        fp.register(
            [*lock, "--upgrade", "--exclude-newer", fp.any(max=1, min=1)],
            callback = upgrade
        )
        fp.register(lock, callback=resolve)

    return answer


@fixture
def outdated(fp: FakeProcess, tree: Tree) -> Callable[..., None]:
    """
    Answers the two `mise outdated` a lift of the tools runs through the
    function it returns, the first holding each release for the window,
    and the second holding none, with `unwindowed` where a case gives it,
    each tool a case names beside the version requested and the latest,
    each requested by the checkout's own config unless `elsewhere` names
    the tool.
    """
    def answer(
        elsewhere  : tuple[str, ...] = (),
        unwindowed : dict[str, tuple[str, str]] | None = None,
        **tools    : tuple[str, str]
    ):
        """
        Registers the listing of `tools`, then that of `unwindowed`.
        """
        def window(process: FakePopen, *, held: bool):
            """
            Asserts that the call holds no release for the window exactly
            where `held` is unset.
            """
            assert (
                process.kwargs["env"].get("MISE_MINIMUM_RELEASE_AGE") == "0s"
            ) is (not held)

        for listed, held in (
            (tools, True),
            (tools if unwindowed is None else unwindowed, False)
        ):
            fp.register(
                ["mise", "-C", tree.root, "outdated", "--bump", "--json", "--local"],
                callback = partial(window, held=held),
                stdout   = dumps(
                    {
                        name: {
                            "latest"    : latest,
                            "requested" : requested,
                            "source"    : {
                                "path": "/elsewhere/mise.toml"
                                if name in elsewhere
                                else str(tree.root / ".mise" / "config.toml")
                            }
                        }
                        for name, (requested, latest) in listed.items()
                    }
                )
            )

    return answer


@fixture
def releases(fp: FakeProcess, tree: Tree) -> Callable[..., None]:
    """
    Answers `mise ls-remote` through the function it returns with the
    releases of one tool, which mise lists under the window the call's
    environment sets.
    """
    def answer(tool: str, *listed: dict[str, object], young: bool = False):
        """
        Registers the releases of `tool`, asserting that the call holds no
        release for the window exactly where `young` is set.
        """
        def window(process: FakePopen):
            assert (
                process.kwargs["env"].get("MISE_MINIMUM_RELEASE_AGE") == "0s"
            ) is young

        fp.register(
            ["mise", "-C", tree.root, "ls-remote", "--json", tool],
            callback = window,
            stdout   = dumps(listed)
        )

    return answer


@fixture
def relocks(fp: FakeProcess, request: FixtureRequest, tree: Tree) -> list[list[str]]:
    """
    Registers each command a lift of `uv` runs in the tree, upgrading
    `minijinja` as well where the case's `upgraded` parameter is set, the
    command whose last word the fixture's own parameter names exiting 1, and
    returns them in the order the lift runs them.
    """
    commands = [
        ["mise", "-C", str(tree.root), *step]
        for step in (
            ["lock"],
            ["install"],
            [
                "exec", "--", "uv", "lock", "--no-locked",
                *(
                    ["--upgrade-package", "minijinja"]
                    if request.getfixturevalue("upgraded")
                    else []
                )
            ],
            ["run", "lock:sync"],
            [
                "exec", "--", "bun", "update",
                "--cwd=docs", "--minimum-release-age=259200", "--lockfile-only"
            ],
            ["run", "docs:render"],
            ["run", "repo:audit"]
        )
    ]

    for command in commands:
        fp.register(command, returncode=int(command[-1] == request.param))

    return commands
