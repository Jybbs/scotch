"""
Holds the `scotch lift` commands, which report every pin of the repository
lagging its newest release, try the lift in a scratch clone, and write it,
run by the `lock:lift` task. `lift_group` registers them as the group the
app imports by its path.
"""

from cyclopts   import App, Parameter
from datetime   import date
from os         import environ, fsdecode
from pydantic   import ValidationError
from shlex      import join
from subprocess import CalledProcessError
from sys        import stderr
from typing     import Annotated

from scotch.cli           import app
from scotch.cli.settings  import root
from scotch.pins.managers import Pins
from scotch.pins.schemas  import Failure, Report, coupled
from scotch.pins.trees    import Tree
from scotch.repo.checkout import Checkout


def pins(
    *,
    hold  : Annotated[tuple[str, ...], Parameter(
        help = (
            "A pin the trial and the write leave where it stands, together with "
            "each pin `repo:audit` holds to it, such as `@vitest/coverage-v8` "
            "for `vitest`, given once per pin."
        )
    )] = (),
    trial : Annotated[bool, Parameter(
        help = (
            "Tries the lift in a scratch clone of the checkout and runs every "
            "check a pull request runs there."
        ),
        name = "--try"
    )] = False,
    write : Annotated[bool, Parameter(
        help = (
            "Writes the lift into the checkout as one diff, relocking every "
            "lockfile through its own manager, once `mise run repo:audit` "
            "passes on it."
        )
    )] = False
) -> int:
    """
    Prints one Markdown table of every pin the repository at the project's
    root declares that lags its newest release, naming the file declaring
    it, its current and newest versions, the newest release's age in days,
    whether the lift is major, and the advisories it clears. A pin whose
    newest release is younger than the window `[tool.uv].exclude-newer`
    records stays where it stands, `--try` and `--write` leaving it so, a
    tool mise pins held to the same window by `minimum_release_age`, and
    its row names the time the window ends in `Clears`, unless the release
    clears an advisory, which lifts the pin at once through an exemption
    of that package and version alone. The lift of `node` stops inside the
    major of the newest `@types/node`, since `repo:audit` holds the two to
    one major.

    Under `--try`, writes every lift the table lists but those of the pins
    `--hold` names and of each pin `repo:audit` holds to one of them, such
    as `@types/node` beside `node`, into a scratch clone of the checkout,
    carrying its uncommitted and untracked files, and runs `mise ci` there.
    Where that fails, the trial runs once with no lift written, then again
    for each lift in turn, together with the pins `repo:audit` holds to
    it, on top of the lifts already passing, holding back each lift whose
    trial still fails and printing the command it fails and the log of
    its attempt, each log landing under `.cache/lift/`. Under `--write`,
    writes the lifts the trial passes into the checkout as one diff, or,
    where `--try` is not given, relocks the lift in a scratch clone and
    writes it once `mise run repo:audit` passes there. Every tool a clone
    installs, each Rust toolchain, and Cargo's registry cache land under
    `.cache/mise/`, which each later run reuses.

    Exits with status 2 where `--hold` names a pin the table lists nowhere,
    and with status 1 naming the problem where the checkout fails `mise
    ci` with no lift written, naming the command and its log, where no lift
    passes its trial, where the lift's relock or the `mise run repo:audit`
    after it fails, where a file of the checkout or a tool's answer fails
    to read as its record, naming the file or the record, or where a command
    the run starts fails, such as one reading a pin's newest release or the
    `git apply` writing the lift into a checkout whose files changed while
    the trial ran.
    """
    try:
        tree   = Tree.scrubbed(Checkout(app=app, root=root()), environ)
        report = Report(
            lifts = tuple(
                *manager(tree=tree).lifts() for manager in Pins.__subclasses__()
            )
        )
        print(report.table(date.today()))

        if unknown := sorted(set(hold) - report.names):
            print(f"The table lists no pin named {', '.join(unknown)}", file=stderr)

            return 2

        held  = report.without(hold)
        patch = None

        if not held.writable or not (trial or write):
            return 0

        if trial:
            patch = tree.attempt(held.writable, tree.logs / "trial.log", checked=True)

            if isinstance(patch, Failure):
                patch = settled(patch, held, tree)
                print("The lifts not held back pass `mise ci`")
            else:
                print("The lift passes `mise ci`")

        if write:
            if patch is None and isinstance(
                patch := tree.attempt(
                    held.writable,
                    tree.logs / "write.log",
                    checked = False
                ),
                Failure
            ):
                raise SystemExit(
                    "The lift fails to relock or to pass `mise run repo:audit`, "
                    f"logged under {tree.logs}"
                )

            for path in tree.apply(patch):
                print(f"Lifted {path}")

        return 0
    except CalledProcessError as error:
        raise SystemExit(
            f"`{join(map(str, error.cmd))}` exited with status {error.returncode}"
            f"\n{fsdecode(error.stderr or '')}".rstrip()
        )
    except ValidationError as error:
        raise SystemExit(str(error)) from None


def settled(failure: Failure, report: Report, tree: Tree) -> bytes:
    """
    Tries the checkout once with no lift written, once the trial of every
    lift of `report` stopped on `failure`, then tries each lift in turn,
    together with the pins `repo:audit` holds to it, on top of the lifts
    already passing, holding back each lift whose trial still fails and
    printing the command it fails and the log of its attempt. Where no lift
    before the last is held back, the last is held back on `failure` without
    a second trial, since that trial is the one that failed.

    Returns:
        The diff of the last trial that passed, which writes every lift not
        held back.

    Raises:
        SystemExit: Where the checkout fails with no lift written, naming
                    the command it fails and its log, or where no lift
                    passes its trial.
    """
    print(f"The lift fails `{failure.command}`, logged in {failure.log}")

    if isinstance(
        base := tree.attempt((), tree.logs / "base.log", checked=True),
        Failure
    ):
        raise SystemExit(
            f"The checkout fails `{base.command}` with no lift written, logged in "
            f"{base.log}"
        )

    failing : list[str]    = []
    patch   : bytes | None = None

    for index, name in enumerate(leads := report.leads):
        rest    = {*failing, *leads[index + 1:]}
        outcome = tree.attempt(
            report.without(rest).writable,
            tree.logs / f"lift-{name.replace('/', '-')}.log",
            checked = True
        ) if rest else failure

        if isinstance(outcome, bytes):
            patch = outcome
            continue

        failing.append(name)
        named = " and ".join(f"`{pin}`" for pin in sorted(report.names & coupled(name)))
        print(
            f"Held back {named}, whose trial fails `{outcome.command}`, logged in "
            f"{outcome.log}"
        )

    if patch is None:
        raise SystemExit(f"No lift passes its trial, logged under {tree.logs}")

    return patch


lift_group = App(name="lift")
lift_group.command(pins)
