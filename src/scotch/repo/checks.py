"""
Holds `Check` and the checks `scotch audit repo` runs, each reading the
records a `Checkout` loads and yielding a `Finding` wherever two files
that restate one fact disagree or a file breaks a rule the repository holds
itself to.
"""

from abc             import ABC, abstractmethod
from ast             import (
    AST,
    Attribute,
    Call,
    Constant,
    GeneratorExp,
    Import,
    ImportFrom,
    JoinedStr,
    List,
    Name,
    Tuple,
    parse,
    walk
)
from collections.abc    import Iterator
from datetime           import UTC, datetime, timedelta
from functools          import cached_property
from importlib.metadata import distributions, metadata, packages_distributions
from importlib.util     import find_spec
from io                 import StringIO
from itertools          import chain, combinations
from math               import dist
from more_itertools     import duplicates_everseen, unique_everseen
from os.path            import normpath
from packaging.requirements import Requirement
from packaging.version      import Version
from pathlib                import Path
from pydantic               import AwareDatetime, BaseModel, Field, TypeAdapter, ValidationError
from re         import escape, findall, finditer, fullmatch, search, sub
from statistics import mode
from sys        import stdlib_module_names
from tokenize   import COMMENT, generate_tokens
from typing     import ClassVar

from scotch.docs.stops       import Stops
from scotch.imports.metadata import addresses
from scotch.repo.checkout    import Checkout
from scotch.repo.schemas  import (
    Cache,
    Finding,
    Script,
    Task,
    Trigger,
    Workflow,
    exact,
    normalized
)


class Check(BaseModel, ABC, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A rule the repository holds itself to, read against one checkout.
    """

    checkout: Checkout
    """
    The repository the check reads.
    """

    coupled: ClassVar[frozenset[str]] = frozenset()
    """
    The pins the check holds to one another, which a hold of `scotch lift
    pins` leaves where they stand together.
    """

    @abstractmethod
    def scan(self) -> Iterator[Finding]:
        """
        Yields one finding for each place the checkout breaks the rule.
        """


class ActionPinCheck(Check):
    """
    Fails where one action is pinned to two different commits across the
    workflows and the composite actions.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each step whose pin differs from the one most
        steps using that action carry.
        """
        steps = self.checkout.steps

        for path, step in steps:
            if step.pin != (usual := mode(
                other.pin for _, other in steps if other.action == step.action
            )):
                yield Finding(
                    message = (
                        f"`{step.action}` is pinned to `{step.pin}` here "
                        f"and to `{usual}` elsewhere"
                    ),
                    path = path
                )


class AliasCheck(Check):
    """
    Fails on a task alias that a command or a command alias of the pinned
    mise also takes, since `mise <alias>` runs the command rather than the
    task.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the line of the file declaring each such alias,
        or at `.mise/config.toml` where mise names none.
        """
        commands = self.checkout.usage.commands

        for task in self.checkout.tasks:
            path = self.checkout.declaring(task)
            text = path.read_text(encoding="utf-8")

            for alias in filter(commands.__contains__, task.aliases):
                found = search(
                    rf"\balias\b[^=\n]*=[^\]=]*?([\"']){escape(alias)}\1",
                    text
                )
                yield Finding(
                    line = text.count("\n", 0, found.start(1)) + 1 if found else None,
                    message = (
                        f"`mise {alias}` runs mise's own `{alias}` command "
                        f"rather than `{task.name}`"
                    ),
                    path = path
                )


class AnchorCheck(Check):
    """
    Fails on an anchor or an alias in a composite action's manifest, which
    GitHub's action-manifest parser rejects before any step runs.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the line of each anchor and alias.
        """
        for action in self.checkout.actions:
            for line in action.anchors:
                yield Finding(
                    line    = line,
                    message = (
                        "The manifest carries a YAML anchor or alias, "
                        "which GitHub's action-manifest parser rejects"
                    ),
                    path = action.path
                )


class CommandCheck(Check):
    """
    Fails on a command in a task, a wrapper, or the script of a workflow
    or composite action step that departs from how the repository runs its
    tools, meaning:

    - A `uv run` that opens its arguments on neither `--exact --locked`
      nor `--no-sync`, the form of a wrapper that syncs the environment
      without removing a package a contributor installed
    - A `bun install`, or its alias `bun i`, carrying neither
      `--frozen-lockfile` nor `--lockfile-only`, which could rewrite
      `docs/bun.lock` instead of installing from it
    - A `bun add`, `bun outdated`, `bun update`, or `bun install` that does
      not install from `docs/bun.lock`, carrying no `--minimum-release-age`
      of the window in seconds
    - A `bunx` or `bun x`, which can run a copy of a tool from outside
      `docs/node_modules`
    """

    commands: ClassVar[dict[str, str]] = {
        r"\bbun ?x\b": (
            "`bunx` and `bun x` can run a copy of a tool from outside "
            "`docs/node_modules`"
        ),

        r"\buv run\b(?! (?:--exact --locked|--no-sync)(?:\s|$))":
            "`uv run` does not open its arguments on `--exact --locked`",

        r"^(?!.*--(?:frozen-lockfile|lockfile-only)\b).*\bbun (?:install|i)\b":
            "`bun install` carries neither `--frozen-lockfile` nor `--lockfile-only`"
    }

    resolving: ClassVar[str] = (
        r"^(?!.*--frozen-lockfile\b).*\bbun (?:add|install|i|outdated|update)\b"
    )
    """
    Matches a Bun command that resolves or reports versions, which an
    install from the lockfile does not.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each such command, at the line `Checkout.lines`
        gives it, and with none where a step script holds it.
        """
        seconds = int(self.checkout.pyproject.hold.total_seconds())
        steps   = (
            (path, None, text)
            for path, step in self.checkout.steps
            for text in step.run.splitlines()
        )

        for path, line, text in chain(self.checkout.lines(), steps):
            for pattern, message in self.commands.items():
                if search(pattern, text):
                    yield Finding(line=line, message=message, path=path)

            if search(self.resolving, text) and not search(
                rf"--minimum-release-age={seconds}(?!\d)",
                text
            ):
                yield Finding(
                    line    = line,
                    message = f"`bun` carries no `--minimum-release-age={seconds}`",
                    path    = path
                )


class ContributingCheck(Check):
    """
    Fails where the checks table of `.github/CONTRIBUTING.md` names a check
    no pull-request workflow runs, leaves out one a workflow runs, or gives
    a check another command than the task its row runs.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at `.github/CONTRIBUTING.md` for each such row, a
        row naming its check by the workflow's name and the job's joined by
        ` / `, as GitHub lists the check, and its command being `mise` and
        its task's first alias, or `mise run` and its name.
        """
        contributing = self.checkout.contributing
        commands     = {task.name: task.command for task in self.checkout.tasks}
        rows         = {
            f"{workflow.name} / {name}": commands.get(run, f"mise run {run}")
            for workflow, name, run in self.checkout.checks
        }

        for name, command in rows.items():
            if (given := contributing.checks.get(name)) is None:
                yield Finding(
                    message = (
                        f"The checks table leaves out `{name}`, "
                        "which a pull-request workflow runs"
                    ),
                    path = contributing.path
                )
            elif given != command:
                yield Finding(
                    message = (
                        f"The checks table runs `{name}` through `{given}` "
                        f"where its row runs `{command}`"
                    ),
                    path = contributing.path
                )

        for name in contributing.checks.keys() - rows.keys():
            yield Finding(
                message = (
                    f"The checks table names `{name}`, "
                    "which no pull-request workflow runs"
                ),
                path = contributing.path
            )


class DeployCheck(Check):
    """
    Fails where a workflow's path filter, the `push` event of `deploy.yml`
    and the `site` filter of `.github/filters.toml` for `site.yml`, leaves
    a tracked file its jobs build from firing none of them, or holds a glob
    matching no tracked file, a negated one included, those files being:

    - Each task file a job other than the gate runs, and each task file
      in the chain of tasks its `depends` reaches, leaving out `repo:audit`,
      which reads the whole repository
    - Each file the `sources` of those tasks match, leaving out a file a
      `!` pattern of the filter names, since the filter omits it on purpose,
      and a task whose `sources` open on `**`, since it freshens on the whole
      tree and the workflow's own hash of its inputs names the files that
      matter
    - The provisioning action's manifest, the wrappers, and the mise config
      and lockfile, through which every job installs and runs its tools
    """

    audits: ClassVar[str] = "repo:audit"

    def filtered(self) -> Iterator[tuple[Workflow, Trigger, Path, str]]:
        """
        Pairs `deploy.yml` with its `push` filter and `site.yml` with
        the `site` filter of `.github/filters.toml`, each beside the file
        declaring the filter and the filter's name.
        """
        for workflow in self.checkout.workflows:
            match workflow.path.name:
                case "deploy.yml":
                    trigger = workflow.triggers.get("push", Trigger())
                    yield workflow, trigger, workflow.path, "push"
                case "site.yml":
                    trigger = self.checkout.filters.get("site", Trigger())
                    yield workflow, trigger, self.checkout.filtering, "site"

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the file declaring the filter for each such file
        and each such glob, leaving out a file a `!` pattern of the filter
        names, since the filter omits it on purpose.
        """
        root    = self.checkout.root
        tracked = set(self.checkout.tracked)
        named   = {task.name: task for task in self.checkout.tasks}

        for filtered, trigger, source, label in self.filtered():
            steps   = [step for job in filtered.rows for step in job.instances]
            reached = {
                name for step in steps for name in step.tasks if name != self.audits
            }

            while grown := {
                dependency
                for name in reached if name in named
                for dependency in named[name].depends
            } - reached:
                reached |= grown

            tasks = [named[name] for name in reached if name in named]
            built = {
                *(self.checkout.declaring(task).relative_to(root) for task in tasks),
                *(Path(command) for step in steps for command in step.commands),
                *(
                    path
                    for task in tasks
                    if "**" not in task.sources
                    for path in tracked
                    if self.sourced(path, task)
                ),
                *(path.relative_to(root) for path in self.checkout.toolchain),
                *(wrapper.relative_to(root) for wrapper in self.checkout.wrappers)
            } & tracked

            omitted = tuple(
                pattern.removeprefix("!")
                for pattern in trigger.paths
                if pattern.startswith("!")
            )

            for path in sorted(built):
                if not trigger.fires(path) and not any(map(path.full_match, omitted)):
                    yield Finding(
                        message = (
                            f"No `{label}` filter starting `{filtered.path.name}` "
                            f"matches `{path}`, which its jobs build from"
                        ),
                        path = source
                    )

            for glob in trigger.unmatched(tracked):
                subject = f"The `{label}` filter's `{glob}`"
                yield Finding(
                    message = f"{subject} matches no tracked file",
                    path    = source
                )

    def sourced(self, path: Path, task: Task) -> bool:
        """
        Reads whether the `sources` of `task` take in the tracked `path`,
        the last pattern matching it deciding as it does for mise, so a `!`
        pattern leaves out a path an earlier one took in.
        """
        base = task.dir.relative_to(self.checkout.root) if task.dir else Path()
        last = next(
            (
                pattern
                for pattern in reversed(task.sources)
                if path.full_match(normpath(base / pattern.removeprefix("!")))
            ),
            "!"
        )
        return not last.startswith("!")


class DraftCheck(Check):
    """
    Fails on a workflow firing on `pull_request` that leaves out an activity
    type `types` lists, or that carries a job whose condition is not the
    draft guard `Job.guard` reads, so a draft runs no job until it is marked
    ready for review.
    """

    types: ClassVar[frozenset[str]] = frozenset(
        {"opened", "ready_for_review", "reopened", "synchronize"}
    )
    """
    The activity types every pull-request workflow fires on, GitHub's three
    defaults and the one marking a draft ready for review.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each pull-request workflow for each activity
        type its trigger leaves out and each job missing the guard.
        """
        for workflow in self.checkout.requested:
            for kind in sorted(
                self.types.difference(workflow.triggers["pull_request"].types)
            ):
                yield Finding(
                    message = (
                        f"The `pull_request` trigger leaves out the `{kind}` "
                        "activity type"
                    ),
                    path = workflow.path
                )

            for job in workflow.jobs:
                chosen = r"( && needs\.[\w-]+\.outputs\.[\w-]+ == 'true')?"
                if not fullmatch(escape(job.guard) + chosen, job.expression):
                    yield Finding(
                        message = (
                            f"The job `{job.id}` does not skip a draft under "
                            f"`{job.guard}`"
                        ),
                        path = workflow.path
                    )


class ExactPinCheck(Check):
    """
    Fails on a build requirement in `[build-system]` or a build constraint
    in `[tool.uv]` that is not an exact pin.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each requirement that is not an exact pin.
        """
        for requirement in self.checkout.pyproject.loose:
            yield Finding(
                message = f"`{requirement}` is not an exact `==` pin",
                path    = self.checkout.pyproject.path
            )


class FilterCheck(Check):
    """
    Fails where the filters of `.github/filters.toml` leave a tracked file
    matching none of them, or leave a file every filtered job builds from
    matching only some of them, those files being:

    - Each file git tracks under the crate's folder, which the package and
      the site both build from
    - The provisioning action's manifest and the mise config and lockfile,
      which set the tools every job installs

    Fails as well where a job runs on an output no filter names, from a job
    it does not need, or that the job does not hand on, or where no job runs
    on a filter's name, since any of them leaves checks skipped on every
    pull request.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each tracked file no filter matches, at each
        filter for each shared file it does not match, and at each job or
        filter whose name has no counterpart.
        """
        root    = self.checkout.root
        filters = self.checkout.filters
        source  = self.checkout.filtering
        crate   = self.checkout.crate.path.parent.relative_to(root)
        shared  = {
            *(path.relative_to(root) for path in self.checkout.toolchain),
            *(path for path in self.checkout.tracked if path.is_relative_to(crate))
        }

        for path in self.checkout.tracked:
            if not any(trigger.fires(path) for trigger in filters.values()):
                yield Finding(
                    message = "No filter of `.github/filters.toml` matches the file",
                    path    = root / path
                )

        for name, trigger in filters.items():
            for path in sorted(shared):
                if not trigger.fires(path):
                    yield Finding(
                        message = (
                            f"The `{name}` filter leaves out `{path}`, "
                            "which every filtered job builds from"
                        ),
                        path = source
                    )

        read = set()

        for workflow in self.checkout.requested:
            handed = {job.id: job.outputs for job in workflow.jobs}

            for job in workflow.jobs:
                for giver, name in findall(
                    r"needs\.([\w-]+)\.outputs\.([\w-]+)",
                    job.expression
                ):
                    read.add(name)
                    if (
                        giver   not in job.needs
                        or name not in filters
                        or name not in handed.get(giver, {})
                    ):
                        yield Finding(
                            message = (
                                f"`{job.id}` runs on `{name}`, which no filter "
                                f"names or `{giver}` does not hand on"
                            ),
                            path = workflow.path
                        )

        for name in sorted(filters.keys() - read):
            yield Finding(
                message = f"No job runs on the `{name}` filter",
                path    = source
            )


class GateCheck(Check):
    """
    Fails on a workflow that ends on no gate, or whose gate sets no name,
    takes a name the other gates do not, runs under any condition but
    `always()` alone or joined to the draft guard, or leaves a job out of
    its `needs`.

    A workflow only another one calls ends on no gate, since its caller's
    gate waits on it. A pull request takes its gate from one workflow, which
    filters no paths, so the gate reports once on every pull request.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each way a workflow's gate departs from the
        rule.
        """
        gates = [workflow.gate for workflow in self.checkout.workflows if workflow.gate]
        asked = [workflow for workflow in self.checkout.requested if workflow.gate]

        for workflow in asked[1:]:
            yield Finding(
                message = f"`{asked[0].path.name}` reports a pull request's gate too",
                path    = workflow.path
            )

        for workflow in asked:
            trigger = workflow.triggers["pull_request"]
            if trigger.paths or trigger.paths_ignore:
                yield Finding(
                    message = (
                        "The `pull_request` trigger filters paths, so the gate "
                        "reports on only some pull requests"
                    ),
                    path = workflow.path
                )

        for workflow in self.checkout.workflows:
            if workflow.called:
                if workflow.gate:
                    yield Finding(
                        message = "The called workflow ends on a gate of its own",
                        path    = workflow.path
                    )
                continue

            if (gate := workflow.gate) is None:
                yield Finding(
                    message = (
                        "The workflow ends on no gate job running "
                        "`gha:scoresheet`"
                    ),
                    path = workflow.path
                )
                continue

            if not gate.name:
                yield Finding(
                    message = f"The gate `{gate.id}` sets no name",
                    path    = workflow.path
                )
            elif gate.name != (usual := mode(other.name for other in gates)):
                yield Finding(
                    message = (
                        f"The gate `{gate.id}` is named `{gate.name}` "
                        f"where the other gates are named `{usual}`"
                    ),
                    path = workflow.path
                )

            if not gate.always:
                yield Finding(
                    message = f"The gate `{gate.id}` does not run under `always()`",
                    path    = workflow.path
                )

            for job in workflow.ungated:
                yield Finding(
                    message = f"The gate `{gate.id}` does not wait for `{job}`",
                    path    = workflow.path
                )


class ImportCheck(Check):
    """
    Fails where a Python task script imports a module its shebang's
    environment does not hold. That environment is the standard library,
    joined under `uv run --exact --locked --script`, or for a `.py` file
    under `uv run --exact --locked`, by the packages the inline metadata
    names, or by the project environment, which the audit runs in, where
    the file has no metadata. A package that only a dependency brings in
    is refused. A module that no installed package names passes where the
    metadata declares a package not installed beside the audit, since its
    import name is unknown there.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the line of each such import.
        """
        installed = {normalized(package.name) for package in distributions()}
        providers = packages_distributions()

        for path in (task.file for task in self.checkout.tasks if task.file):
            source  = path.read_text(encoding="utf-8")
            shebang = source.partition("\n")[0]

            if not search(r"\bpython|\buv run\b", shebang):
                continue

            isolable = shebang.endswith("uv run --exact --locked --script") or (
                path.suffix == ".py" and shebang.endswith("uv run --exact --locked")
            )
            script = Script.read(path) if isolable else None
            held   = {
                normalized(Requirement(dependency).name)
                for dependency in (script.dependencies if script else ())
            }

            for line, module in imported(parse(source)):
                if (
                    module not in stdlib_module_names
                    and not (isolable and script is None and find_spec(module))
                    and held.isdisjoint(
                        map(normalized, providers.get(module, [module]))
                    )
                    and (module in providers or held <= installed)
                ):
                    yield Finding(
                        line    = line,
                        message = (
                            f"`{module}` is imported, which no package "
                            "declared for the script provides"
                        ),
                        path = path
                    )


class InputCheck(Check):
    """
    Fails where a step passes a composite action an input its manifest does
    not declare, which GitHub only warns about before running the action on
    its defaults.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each input a step passes that the action it
        calls does not declare.
        """
        for path, step in self.checkout.steps:
            if action := self.checkout.action(step.uses):
                for name in sorted(step.inputs.keys() - set(action.inputs)):
                    yield Finding(
                        message = f"`{step.uses}` declares no input `{name}`",
                        path    = path
                    )


class KitCheck(Check):
    """
    Fails where the caches the workflows restore differ from the ones a step
    saving a cache restores, since each tool subset is a cache archive of
    its own.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each step restoring a cache no step saves, and
        at each step saving a cache no other step restores.
        """
        provisions = self.checkout.provisions
        seen       = {
            (step.saves, cache, name)
            for _, step in provisions
            for cache, name in step.caches.items()
        }

        for path, step in provisions:
            for cache, name in step.caches.items():
                if (not step.saves, cache, name) not in seen:
                    named = f"{cache} `{name}`" if name else str(cache)
                    yield Finding(
                        message = (
                            f"No other step restores the {named}, "
                            "which this workflow saves"
                            if step.saves
                            else f"No step saves the {named}, "
                            "which this workflow restores"
                        ),
                        path = path
                    )


class LabelCheck(Check):
    """
    Fails where the label registry, the release-notes categories, or an
    issue template departs from the rules the registry holds, meaning:

    - A file that fails its record, such as a row leaving out a field or
      carrying one the registry does not declare
    - Two labels sharing a name or a color, or two colors closer in OKLab
      than the 0.15 that keeps their pills apart in both of GitHub's themes
    - A label sitting in no category or in several, or a category naming a
      label the registry lacks
    - A template naming a label the registry lacks
    """

    def categories(self) -> Iterator[Finding]:
        """
        Yields a finding at `.github/release.yml` for each label sitting in
        no category or in several, and for each label a category names that
        the registry lacks.
        """
        changelog, labels = self.checkout.changelog, self.checkout.labels

        for name in labels.names:
            if name not in changelog.names:
                yield Finding(
                    message = f"`{name}` sits in no release-notes category",
                    path    = changelog.path
                )

        for name in unique_everseen(duplicates_everseen(changelog.names)):
            yield Finding(
                message = f"`{name}` sits in more than one release-notes category",
                path    = changelog.path
            )

        for name in unique_everseen(changelog.names):
            if name not in labels.names:
                yield Finding(
                    message = f"A category names `{name}`, which the registry lacks",
                    path    = changelog.path
                )

    def registry(self) -> Iterator[Finding]:
        """
        Yields a finding at `.github/labels.toml` for each name and each
        color two labels share, and for each pair of colors under 0.15 apart
        in OKLab, Björn Ottosson's perceptual color space.
        """
        floor, labels = 0.15, self.checkout.labels

        for field in ("name", "color"):
            for value in unique_everseen(
                duplicates_everseen(getattr(label, field) for label in labels.rows)
            ):
                yield Finding(
                    message = f"More than one label carries the {field} `{value}`",
                    path    = labels.path
                )

        for first, second in combinations(labels.rows, 2):
            if (distance := dist(first.lab, second.lab)) < floor:
                yield Finding(
                    message = (
                        f"`{first.name}` and `{second.name}` sit {distance:.3f} "
                        f"apart in OKLab, under the {floor} that keeps two pills apart"
                    ),
                    path = labels.path
                )

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each departure, or for each error a file raised
        where one fails its record.
        """
        try:
            self.checkout.changelog, self.checkout.labels, self.checkout.templates
        except ValidationError as error:
            yield from unread(error)
            return

        yield from self.registry()
        yield from self.categories()
        yield from self.templates()

    def templates(self) -> Iterator[Finding]:
        """
        Yields a finding at each issue template for each label it names that
        the registry lacks.
        """
        names = self.checkout.labels.names

        for template in self.checkout.templates:
            for name in template.labels:
                if name not in names:
                    yield Finding(
                        message =
                            f"The template names `{name}`, which the registry lacks",
                        path = template.path
                    )


class LicenseCheck(Check):
    """
    Fails where the license the license file declares or its copyright
    holders diverge from the manifest's `license` or `authors`.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for the license and for the holders wherever either
        diverges.
        """
        file, pyproject = self.checkout.license, self.checkout.pyproject
        authors         = {author.name for author in pyproject.authors}

        if file.identifier != pyproject.license:
            yield Finding(
                message = (
                    f"The license file declares `{file.identifier}` "
                    f"while the manifest declares `{pyproject.license}`"
                ),
                path = file.path
            )

        if set(file.holders) != authors:
            yield Finding(
                message = (
                    f"The copyright names {', '.join(file.holders) or 'no holder'} "
                    f"while the manifest's authors are {', '.join(sorted(authors))}"
                ),
                path = file.path
            )


class NodeTypesCheck(Check):
    """
    Fails where the major of `@types/node` in `docs/package.json` differs
    from the major of the `node` `.mise/config.toml` pins, so the types the
    site checks against describe the runtime it builds on.
    """

    coupled: ClassVar[frozenset[str]] = frozenset({"@types/node", "node"})

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding where both are pinned and their majors differ.
        """
        site, node = self.checkout.site, self.checkout.mise.node
        types      = site.packages.get("@types/node")

        if types and node and types.split(".")[0] != node.split(".")[0]:
            yield Finding(
                message = (
                    f"`@types/node` is `{types}`, whose major differs from the "
                    f"`node` `{node}` `.mise/config.toml` pins"
                ),
                path = site.path
            )


class PinCheck(Check):
    """
    Fails where `pyproject.toml` or the crate's `Cargo.toml` restates a
    version `.mise/config.toml` pins and the two disagree, meaning the
    Python minor `requires-python` and `[tool.prose].target-version` name,
    the uv `required-version` holds every machine to, and the `wasm-bindgen`
    the crate requires, which its command line has to match exactly.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each restated pin that disagrees, at the file
        restating it.
        """
        crate, mise, pyproject = (
            self.checkout.crate, self.checkout.mise, self.checkout.pyproject
        )
        restated = {
            crate.path: {
                "`wasm-bindgen`": (crate.bindgen, mise.bindgen and f"={mise.bindgen}")
            },

            pyproject.path: {
                "`[tool.prose].target-version`" : (pyproject.target, mise.minor),
                "`[tool.uv].required-version`"  : (pyproject.uv, f"=={mise.uv}"),
                "`requires-python`"             : (pyproject.python, f">={mise.minor}")
            }
        }

        for path, pins in restated.items():
            for key, (found, pinned) in pins.items():
                if found != pinned:
                    yield Finding(
                        message = (
                            f"{key} is `{found}` "
                            f"where `.mise/config.toml` sets `{pinned}`"
                        ),
                        path = path
                    )


class ReleaseAgeCheck(Check):
    """
    Fails where a resolver's hold on new releases differs from the window
    `[tool.uv].exclude-newer` records, which is `3 days`, or where an
    exemption from it has outlived its window.

    Three days is long enough for a registry or the authors to
    withdraw a compromised release before a lockfile resolves it.
    The window restates itself in each task script's `exclude-newer`,
    in the `minimum_release_age` of `.mise/config.toml`, and in the
    `global-min-publish-age` Cargo reads when it starts in the root and
    in the crate's folder, where none of them lets Cargo `allow` a release
    younger than the window. Bun takes the window as an argument, which
    `CommandCheck` holds each command to.
    """

    span: ClassVar[int] = 3
    """
    The days the window holds a release for.
    """

    now: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))
    """
    The instant an exemption's age is counted up to.
    """

    def exemptions(self, window: timedelta) -> Iterator[Finding]:
        """
        Yields a finding for each uv exemption that exempts every release
        of a package, is no instant, or names an instant a window has passed
        since.
        """
        checkout = self.checkout

        for path, pardons in (
            (checkout.pyproject.path, checkout.pyproject.pardons),
            *((script.path, script.pardons) for script in checkout.scripts)
        ):
            for name, until in pardons.items():
                try:
                    instant = TypeAdapter(AwareDatetime).validate_python(until)
                except ValidationError:
                    yield Finding(
                        message = (
                            f"`{name}` is exempt through `{until}`, which is not an "
                            "RFC 3339 instant and exempts every release"
                        ),
                        path = path
                    )
                    continue

                if instant > self.now:
                    yield Finding(
                        message = (
                            f"`{name}` is exempt through `{until}`, which is still "
                            "to come and exempts every release before it"
                        ),
                        path = path
                    )
                elif self.now - instant >= window:
                    yield Finding(
                        message = (
                            f"`{name}` is exempt through `{until}`, which a window "
                            "has passed since"
                        ),
                        path = path
                    )

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each resolver whose setting differs from the
        window, or whose setting is missing, at the file holding it.
        """
        checkout, pyproject = self.checkout, self.checkout.pyproject
        window              = pyproject.days

        if window != self.span:
            yield Finding(
                message = (
                    f"`[tool.uv].exclude-newer` is `{pyproject.window}` where the "
                    f"window is `{self.span} days`"
                ),
                path = pyproject.path
            )
            return

        for script in checkout.scripts:
            if script.window != pyproject.window:
                yield Finding(
                    message = (
                        f"`exclude-newer` is `{script.window}` "
                        f"where `pyproject.toml` sets `{pyproject.window}`"
                    ),
                    path = script.path
                )

        if checkout.mise.age is None:
            yield Finding(
                message = (
                    "`.mise/config.toml` sets no `minimum_release_age`, so mise "
                    f"holds a release for a day where the window is `{window}d`"
                ),
                path = checkout.mise.path
            )
        elif checkout.mise.age != (age := f"{window}d"):
            yield Finding(
                message = (
                    f"`minimum_release_age` is `{checkout.mise.age}` where the "
                    f"window is `{age}`"
                ),
                path = checkout.mise.path
            )

        for directory in (checkout.root, checkout.crate.path.parent):
            cargo = checkout.cargo(directory)
            where = directory.relative_to(checkout.root)

            if cargo.age != pyproject.window:
                yield Finding(
                    message = (
                        f"`registry.global-min-publish-age` is `{cargo.age}` when "
                        f"Cargo starts in `{where}`, where the window is "
                        f"`{pyproject.window}`"
                    ),
                    path = cargo.path
                )

            if cargo.policy == "allow":
                yield Finding(
                    message = (
                        "`resolver.incompatible-publish-age` is `allow` when Cargo "
                        f"starts in `{where}`, which lets a release inside the "
                        "window resolve"
                    ),
                    path = cargo.policy_path
                )

        yield from self.exemptions(timedelta(days=window))


class RenderCheck(Check):
    """
    Fails where a file `scotch render docs` writes from a declaration
    in the repository has drifted from it, meaning a JSON file the site
    imports, the favicon or a lockup, a part of a page a declaration fills
    in, a figure a page sets inside a sentence, or the footnote definitions
    closing a Markdown file, leaving out the files written from the index,
    which a checkout holds no copy of.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each place a file has drifted, naming the task
        that rewrites it, and a finding naming the error at a page whose
        markers no longer enclose one region, which cites a key no entry of
        `src/scotch/citations/references.bib` holds, or which cites a source
        while the file holds a block bibtexparser could not read or an entry
        of another shape, none of which the task can rewrite.
        """
        root = self.checkout.root

        for output in self.checkout.outputs:
            try:
                problems = [
                    (line, f"{problem}, which `mise run docs:render` rewrites")
                    for line, problem in output.problems(root)
                ]
            except ValueError as error:
                problems = [(None, str(error))]

            for line, problem in problems:
                yield Finding(line=line, message=problem, path=root / output.path)


class RowCheck(Check):
    """
    Fails where a task a pull-request row runs is no dependency of
    `repo:ci`, or where `repo:ci` depends on a task no pull-request row
    runs, so `mise ci` and the rows run the same checks.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the workflow for each row task `repo:ci` leaves
        out, and at the file declaring `repo:ci`, or at `.mise/config.toml`
        where mise names none, for each dependency no row runs.
        """
        rows    = {(workflow.path, task) for workflow, _, task in self.checkout.checks}
        ci      = self.checkout.task("repo:ci")
        depends = set(ci.depends) if ci else set()

        for path, task in sorted(rows):
            if task not in depends:
                yield Finding(
                    message = (
                        f"The row running `{task}` "
                        "is no dependency of `repo:ci`"
                    ),
                    path = path
                )

        for task in sorted(depends - {task for _, task in rows}):
            yield Finding(
                message = (
                    f"`repo:ci` depends on `{task}`, "
                    "which no pull-request row runs"
                ),
                path = self.checkout.declaring(ci)
            )


class RulesetCheck(Check):
    """
    Fails where a ruleset fails its record, two rulesets share the name
    `scotch apply rulesets` matches a live ruleset by, or a ruleset requires
    a check no pull-request workflow's gate reports.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each such ruleset, or for each error a ruleset
        raised where one fails its record.
        """
        try:
            rulesets = self.checkout.rulesets
        except ValidationError as error:
            yield from unread(error)
            return

        gates = {
            workflow.gate.name for workflow in self.checkout.requested if workflow.gate
        }
        named = list(duplicates_everseen(ruleset.name for ruleset in rulesets))

        for ruleset in rulesets:
            if ruleset.name in named:
                yield Finding(
                    message = f"Another ruleset carries the name `{ruleset.name}` too",
                    path    = ruleset.path
                )

            for context in ruleset.contexts:
                if context not in gates:
                    yield Finding(
                        message = (
                            f"The ruleset requires `{context}`, "
                            "which no pull-request workflow's gate reports"
                        ),
                        path = ruleset.path
                    )


class RunnerCheck(Check):
    """
    Fails where two jobs name different runner images.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each job whose image differs from the one most
        jobs name.
        """
        jobs = [
            (workflow.path, job)
            for workflow in self.checkout.workflows
            for job in workflow.jobs
            if not job.uses
        ]

        for path, job in jobs:
            if job.runner !=(usual := mode(other.runner for _, other in jobs)):
                yield Finding(
                    message = (
                        f"`{job.id}` runs on `{job.runner}` "
                        f"where the other jobs run on `{usual}`"
                    ),
                    path = path
                )


class ScriptCheck(Check):
    """
    Fails where a task script's inline metadata declares a `requires-python`
    other than the manifest's, pins a package to a version other than the
    one `uv.lock` resolves, or holds a build to a constraint the manifest
    does not.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each such declaration.
        """
        constraints = self.checkout.pyproject.constraints
        python      = self.checkout.pyproject.python

        for script in self.checkout.scripts:
            for constraint in script.constraints:
                if constraint not in constraints:
                    yield Finding(
                        message = (
                            f"`{constraint}` is a build constraint the manifest "
                            "does not declare"
                        ),
                        path = script.path
                    )

            if script.python != python:
                yield Finding(
                    message = (
                        f"`requires-python` is `{script.python}` "
                        f"where the manifest declares `{python}`"
                    ),
                    path = script.path
                )

            for name, version in script.pins.items():
                locked = self.checkout.lock.version(name)
                if locked is not None and Version(locked) != Version(version):
                    yield Finding(
                        message = (
                            f"`{name}` is pinned to `{version}` "
                            f"where `uv.lock` resolves `{locked}`"
                        ),
                        path = script.path
                    )


class SettingsCheck(Check):
    """
    Fails where `.github/settings.toml` carries a table or a key its record
    does not declare, leaves one out, or holds a value outside the set
    GitHub takes, so a misspelled setting fails before anything is sent.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each error the file raised.
        """
        try:
            self.checkout.settings
        except ValidationError as error:
            yield from unread(error)


class SitePinCheck(Check):
    """
    Fails on a package or an override in the site's `docs/package.json`, or
    a `wranglerVersion` a step passes, that is not one exact version.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each package, override, and `wranglerVersion`
        that is not one exact version.
        """
        site = self.checkout.site

        for name, version in site.loose:
            yield Finding(
                message = f"`{name}` is `{version}`, which is not one exact version",
                path    = site.path
            )

        for path, step in self.checkout.steps:
            if (version := step.wrangler) and not exact(version):
                yield Finding(
                    message = (
                        f"`wranglerVersion` is `{version}`, which is not one "
                        "exact version"
                    ),
                    path = path
                )


class StopCheck(Check):
    """
    Fails where the messages `src/scotch/docs/stops.toml` declares, which
    the commands page lists, differ from the ones the files it covers print,
    meaning a message no such file holds, unless its stop is `external`, or
    one a Python file among them raises through `SystemExit` or `ValueError`
    that the registry leaves out.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the registry for each message no file holds, and
        a finding at the line of each message raised and left out of it.
        """
        stops    = self.checkout.stops
        declared = {stop.template for stop in stops.stops}
        held     = set()

        for module in stops.modules:
            path = self.checkout.root / module
            text = path.read_text(encoding="utf-8")

            if path.suffix == ".rs":
                held.update(
                    sub(r"\{[^{}]*\}", "{}", literal)
                    for literal in findall(r'"((?:[^"\\]|\\.)*)"', text)
                )
                continue

            tree = parse(text)
            held.update(filter(None, map(templated, walk(tree))))

            for node, template in raised(tree):
                if template not in declared:
                    yield Finding(
                        line    = node.lineno,
                        message = f"`{template}` is raised here and missing from"
                                  f" `{Stops.path}`",
                        path = path
                    )

        for stop in stops.stops:
            if not stop.external and stop.template not in held:
                yield Finding(
                    line    = None,
                    message = f"`{stop.message}` is held by no file `modules` names",
                    path    = self.checkout.root / Stops.path
                )


class SummaryCheck(Check):
    """
    Fails where a job other than a gate, or a step of a composite action,
    writes the workflow step summary, which the gate alone writes.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at each such job and each such step.
        """
        for workflow in self.checkout.workflows:
            for job in workflow.rows:
                if any(self.checkout.summarizes(step) for step in job.instances):
                    yield Finding(
                        message = (
                            f"`{job.id}` writes the step summary, "
                            "which only the gate writes"
                        ),
                        path = workflow.path
                    )

        for action in self.checkout.actions:
            if any(self.checkout.summarizes(step) for step in action.steps):
                yield Finding(
                    message = "A step of the composite action writes the step summary",
                    path    = action.path
                )


class SuppressionCheck(Check):
    """
    Fails on each inline suppression in a file `git ls-files`
    lists, meaning:

    - A `#[allow(`, `#![allow(`, `#[expect(`, or `#![expect(` attribute in
      a `.rs` file
    - An `eslint-disable` or `oxlint-disable` comment in any of its forms,
      or `@ts-ignore`, `@ts-expect-error`, or `@ts-nocheck`, in a `.ts` or
      `.vue` file
    - A Python comment carrying `# fmt: off`, `on`, or `skip`, or `# yapf:
      disable` or `enable`, which Prose reads as its own suppression
    - A Python comment carrying `# prose: off`, `skip`, `ignore`, or `keep`,
      bare or with a bracketed rule list, unless that comment or the one on
      the line above carries the URL of an issue on Prose's tracker
    """

    directive: ClassVar[str] = (
        r"#\s*(?:(?P<prose>prose):\s*(?:off|skip|ignore|keep)"
        r"(?:\[(?P<rules>[^\]]*)\])?|fmt:\s*(?:off|on|skip)"
        r"|yapf:\s*(?:disable|enable))(?![\w-])"
    )

    @cached_property
    def markers(self) -> tuple[tuple[frozenset[str], str, str], ...]:
        """
        Lists each marker beside the suffixes of the files it is read in and
        the configuration that turns the check off in its place.
        """
        return (
            (
                frozenset({".rs"}),
                r"#!?\[(?:allow|expect)\(",
                "a lint level in the `[lints]` table of "
                f"`{self.checkout.pyproject.crate}`"
            ),
            (
                frozenset({".ts", ".vue"}),
                r"(?:eslint|oxlint)-disable[\w-]*",
                "a rule level in `docs/.vitepress/config/.oxlintrc.json`"
            ),
            (
                frozenset({".ts", ".vue"}),
                r"@ts-(?:ignore|expect-error|nocheck)(?![\w-])",
                "a compiler option in `docs/.vitepress/tsconfig.json`"
            )
        )

    @cached_property
    def tracker(self) -> str:
        """
        Reads the `issues` address the installed `prose-formatter` package
        lists among its `Project-URL` entries.
        """
        return addresses(metadata("prose-formatter"))["issues"]

    def comments(self, path: Path) -> Iterator[Finding]:
        """
        Yields a finding at the line of each directive a comment token in
        the Python file at `path` carries, one for each rule a bracketed
        list names. A directive inside a string sits in no comment token, so
        it passes, as does a Prose directive whose comment or the comment on
        the line above carries the URL of an issue on `tracker`.
        """
        source   = StringIO(path.read_text(encoding="utf-8"))
        comments = {
            token.start[0]: token.string
            for token in generate_tokens(source.readline)
            if token.type == COMMENT
        }
        for line, comment in comments.items():
            for directive in finditer(self.directive, comment):
                route = "`pyproject.toml`"

                if directive["prose"]:
                    filed = rf"{escape(self.tracker)}/\d+(?!\w)"

                    if search(filed, f"{comments.get(line - 1, '')}\n{comment}"):
                        continue
                    route += f", or the URL of an issue at `{self.tracker}` beside it"

                for rule in findall(r"[^\s,]+", directive["rules"] or "") or ["<rule>"]:
                    yield Finding(
                        line    = line,
                        message = (
                            f"The comment carries `{directive[0]}`, a suppression "
                            "directive of Prose, in place of a "
                            f"`[tool.prose.rules.{rule}]` table in {route}"
                        ),
                        path = path
                    )

    def lines(self, path: Path) -> Iterator[Finding]:
        """
        Yields a finding at each line of the file at `path` carrying a
        marker `markers` lists for the file's suffix, reading no file of a
        suffix it lists none for.
        """
        rows = [
            (marker, place)
            for suffixes, marker, place in self.markers
            if path.suffix in suffixes
        ]
        text = path.read_text("utf-8") if rows else ""

        for line, content in enumerate(text.splitlines(), 1):
            for marker, place in rows:
                for hit in finditer(marker, content):
                    yield Finding(
                        line    = line,
                        message = (
                            f"The line carries `{hit[0]}`, which silences a check "
                            f"in place of {place}"
                        ),
                        path = path
                    )

    def scan(self) -> Iterator[Finding]:
        """
        Yields the findings on each tracked Python file and each file of a
        suffix `markers` lists.
        """
        for path in map(self.checkout.root.joinpath, self.checkout.tracked):
            yield from self.comments(path) if path.suffix == ".py" else self.lines(path)


class TaskCheck(Check):
    """
    Fails on each error `mise tasks validate` reports, and passes each
    warning on as a finding that fails nothing.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding at the file declaring the task, or at
        `.mise/config.toml` where mise names none, for each problem mise
        reports.
        """
        for issue in self.checkout.validation.issues:
            yield Finding(
                level   = issue.severity,
                message = f"`{issue.task}`: {issue.sentence}",
                path    = self.checkout.declaring(self.checkout.task(issue.task))
            )


class VitestCheck(Check):
    """
    Fails where `@vitest/coverage-v8` in `docs/package.json` is pinned to
    a version other than `vitest`'s, since Vitest takes only the coverage
    provider of its own release.
    """

    coupled: ClassVar[frozenset[str]] = frozenset({"@vitest/coverage-v8", "vitest"})

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding where both are pinned to different versions.
        """
        site     = self.checkout.site
        provider = site.packages.get("@vitest/coverage-v8")
        runner   = site.packages.get("vitest")

        if provider and runner and provider != runner:
            yield Finding(
                message = (
                    f"`@vitest/coverage-v8` is `{provider}` "
                    f"where `vitest` is `{runner}`"
                ),
                path = site.path
            )


class WarmCheck(Check):
    """
    Fails where the `push` filter of a workflow saving a cache leaves out a
    file the cache's key depends on:

    - For the tool cache, the mise config and lockfile `jdx/mise-action`
      hashes, and the provisioning action's manifest and the workflow
      itself, which set the mise version and the tools the key carries

    The compiler cache's generated key covers the operating system, the
    architecture, and the compiler, and hashes no file of the repository.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each file the filter leaves out.
        """
        root = self.checkout.root

        for workflow in self.checkout.workflows:
            if Cache.TOOLS not in workflow.saved:
                continue

            for path in workflow.unfiltered(self.checkout.toolchain, root):
                yield Finding(
                    message = (
                        f"The `push` filter leaves out `{path}`, "
                        "which the cache key depends on"
                    ),
                    path = workflow.path
                )


class WrapperCheck(Check):
    """
    Fails on a wrapper under `.mise/bin` that is a symlink, which git checks
    out as a plain file holding the link's target wherever `core.symlinks`
    is off, or whose bytes differ from the first wrapper's, bar the one form
    that syncs the environment inexactly before running with `--no-sync`.
    """

    def scan(self) -> Iterator[Finding]:
        """
        Yields a finding for each such wrapper.
        """
        wrappers = self.checkout.wrappers
        first    = wrappers[0].read_bytes()
        inexact  = first.replace(
            b"exec uv run --exact --locked",
            b"uv sync --inexact --locked --no-install-project "
            b'--project "$root" || exit\n'
            b"exec uv run --no-sync"
        )

        for wrapper in wrappers:
            if wrapper.is_symlink():
                yield Finding(
                    message = "The wrapper is a symlink rather than a copy",
                    path    = wrapper
                )
            elif wrapper.read_bytes() not in (first, inexact):
                yield Finding(
                    message = f"The wrapper's bytes differ from `{wrappers[0].name}`'s",
                    path    = wrapper
                )


def imported(tree: AST) -> Iterator[tuple[int, str]]:
    """
    Yields the line of each absolute import in `tree` beside the top-level
    module it names.
    """
    for node in walk(tree):
        match node:
            case Import(names=names):
                for alias in names:
                    yield node.lineno, alias.name.partition(".")[0]
            case ImportFrom(level=0, module=module):
                yield node.lineno, module.partition(".")[0]


def joined(message: AST) -> list[AST]:
    """
    Lists each line `message` writes, meaning each element of the tuple or
    the list a `"\\n".join` reads, the element a generator it reads yields,
    or `message` itself where it is no such call.
    """
    match message:
        case Call(func=Attribute(attr="join"), args=[Tuple() | List() as lines]):
            return lines.elts
        case Call(func=Attribute(attr="join"), args=[GeneratorExp(elt=line)]):
            return [line]
        case _: return [message]


def raised(tree: AST) -> Iterator[tuple[Call, str]]:
    """
    Yields each call to `SystemExit` or `ValueError` in `tree` beside
    each message template it raises, reading each line of a message a
    `"\\n".join` assembles, and leaving out a message built at run time,
    such as `str(error)`.
    """
    for node in walk(tree):
        match node:
            case Call(func=Name(id="SystemExit" | "ValueError"), args=[message]):
                for template in filter(None, map(templated, joined(message))):
                    yield node, template


def templated(node: AST) -> str | None:
    """
    Reads the string `node` writes with each value an f-string fills in
    as `{}`, quoted where `!r` converts it, or `None` where `node` is no
    string.
    """
    match node:
        case Constant(value=str(value)): return value
        case JoinedStr(values=values):
            return "".join(
                part.value if isinstance(part, Constant)
                else "'{}'" if part.conversion == ord("r")
                else "{}"
                for part in values
            )
        case _: return None


def unread(error: ValidationError) -> Iterator[Finding]:
    """
    Yields one finding for each error a record raised on reading its file,
    at the file the error's title names, each naming the field it sits in
    where it sits in one.
    """
    for detail in error.errors():
        location = ".".join(map(str, detail["loc"]))

        yield Finding(
            message = f"`{location}`: {detail['msg']}" if location else detail["msg"],
            path    = Path(error.title)
        )
