"""
Holds `Checkout`, the repository `scotch apply`, `scotch audit repo`,
and `scotch lift pins` read, which loads each file into its record from
`scotch.repo.schemas` or `scotch.repo.registries` the first time a check
or a command reads it, reads the messages `Stops` declares, asks mise for
the tasks it declares and the commands it runs, and lists the files `scotch
render docs` writes from the declarations.
"""

from collections.abc import Iterator
from cyclopts        import App
from functools       import cached_property
from itertools       import chain
from pathlib         import Path
from pydantic        import BaseModel, InstanceOf
from subprocess      import run
from tomllib         import loads

from scotch.docs.inventory import Outputs
from scotch.docs.stops     import Stops
from scotch.repo.registries import (
    Changelog,
    Contributing,
    GithubSettings,
    Labels,
    Ruleset,
    Template
)
from scotch.repo.schemas    import (
    Action,
    CargoConfig,
    Crate,
    Job,
    License,
    Lock,
    MiseConfig,
    Pyproject,
    Script,
    Site,
    Step,
    Task,
    Trigger,
    Usage,
    Validation,
    Workflow
)


class Checkout(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The repository the checks, the `scotch apply` commands, and `scotch lift
    pins` read, each file loaded the first time one of them reads it, with
    every path the records carry joined onto `root`.
    """

    app: InstanceOf[App]
    """
    The command line the repository ships, whose help the Guide carries.
    """

    root: Path
    """
    The directory holding the repository.
    """

    @cached_property
    def actions(self) -> tuple[Action, ...]:
        """
        Reads each composite action's manifest under `.github/actions/`.
        """
        return tuple(
            map(Action.read, sorted(self.root.glob(".github/actions/*/action.yml")))
        )

    @cached_property
    def changelog(self) -> Changelog:
        """
        Reads the release-notes categories `.github/release.yml` declares.
        """
        return Changelog.read(self.root / ".github" / "release.yml")

    @property
    def checks(self) -> tuple[tuple[Workflow, str, str], ...]:
        """
        Pairs each pull-request workflow with the name of each check its
        rows report and each task the check's leg runs, leaving out a task
        another task of that leg depends on, such as the `site:install` a
        row runs ahead of `mise run --skip-deps site:links`. A row calling a
        workflow reports each of that workflow's checks under its own name.
        """
        depends = {task.name: set(task.depends) for task in self.tasks}
        legs    = [
            (workflow, name, task)
            for workflow in self.requested
            for job in workflow.rows
            for name, task in self.reports(job)
        ]
        return tuple(
            (workflow, name, task)
            for workflow, name, task in legs
            if not any(
                task in depends.get(other, ())
                for peer, label, other in legs
                if peer is workflow and label == name
            )
        )

    @cached_property
    def contributing(self) -> Contributing:
        """
        Reads the checks table of `.github/CONTRIBUTING.md`.
        """
        return Contributing.read(self.root / ".github" / "CONTRIBUTING.md")

    @cached_property
    def crate(self) -> Crate:
        """
        Reads the crate's `Cargo.toml` that `[tool.maturin]` names.
        """
        return Crate.read(self.root / self.pyproject.crate)

    @property
    def filtering(self) -> Path:
        """
        Reads the path of `.github/filters.toml`.
        """
        return self.root / ".github" / "filters.toml"

    @cached_property
    def filters(self) -> dict[str, Trigger]:
        """
        Reads the patterns `.github/filters.toml` lists under each name a
        job of `♟️ CI` runs on.
        """
        listed = loads(self.filtering.read_text(encoding="utf-8"))
        return {name: Trigger(paths=paths) for name, paths in listed.items()}

    @cached_property
    def labels(self) -> Labels:
        """
        Reads the label registry `.github/labels.toml`.
        """
        return Labels.read(self.root / ".github" / "labels.toml")

    @cached_property
    def license(self) -> License:
        """
        Reads the first license file `[project].license-files` names.
        """
        return License.read(self.root / self.pyproject.licenses[0])

    @cached_property
    def lock(self) -> Lock:
        """
        Reads `uv.lock`.
        """
        return Lock.read(self.root / "uv.lock")

    @cached_property
    def mise(self) -> MiseConfig:
        """
        Reads `.mise/config.toml`.
        """
        return MiseConfig.read(self.root / ".mise" / "config.toml")

    @cached_property
    def outputs(self) -> Outputs:
        """
        Lists every file `scotch render docs` writes from a declaration
        in the repository, leaving out the files it writes from the index,
        which a checkout holds no copy of.
        """
        return Outputs.shipped(self.app, self.pyproject.readme, self.root)

    @property
    def provisions(self) -> tuple[tuple[Path, Step], ...]:
        """
        Pairs each step that calls a provisioning action, once for each leg
        of its job's matrix, with the workflow declaring it.
        """
        return tuple(
            (path, step)
            for path, step in self.runs
            if (action := self.action(step.uses)) and action.provisions
        )

    @cached_property
    def pyproject(self) -> Pyproject:
        """
        Reads `pyproject.toml`.
        """
        return Pyproject.read(self.root / "pyproject.toml")

    @property
    def requested(self) -> tuple[Workflow, ...]:
        """
        Lists the workflows a pull request runs.
        """
        return tuple(workflow for workflow in self.workflows if workflow.requests)

    @cached_property
    def rulesets(self) -> tuple[Ruleset, ...]:
        """
        Reads each ruleset under `.github/rulesets/`.
        """
        return tuple(
            map(Ruleset.read, sorted(self.root.glob(".github/rulesets/*.json")))
        )

    @property
    def runs(self) -> tuple[tuple[Path, Step], ...]:
        """
        Pairs each step the workflows run, once for each leg of its job's
        matrix, with the workflow declaring it.
        """
        return tuple(
            (workflow.path, step)
            for workflow in self.workflows
            for step in workflow.instances
        )

    @cached_property
    def scripts(self) -> tuple[Script, ...]:
        """
        Reads the inline metadata of each task script that declares any.
        """
        return tuple(
            script
            for task in self.tasks
            if task.file and (script := Script.read(task.file))
        )

    @cached_property
    def settings(self) -> GithubSettings:
        """
        Reads every repository setting `.github/settings.toml` declares.
        """
        return GithubSettings.read(self.root / ".github" / "settings.toml")

    @cached_property
    def site(self) -> Site:
        """
        Reads the site's `docs/package.json`.
        """
        return Site.read(self.root / "docs" / "package.json")

    @property
    def steps(self) -> tuple[tuple[Path, Step], ...]:
        """
        Pairs each step the workflows and the composite actions declare with
        the file declaring it.
        """
        return tuple(
            (source.path, step)
            for source in (*self.workflows, *self.actions)
            for step in source.steps
        )

    @cached_property
    def stops(self) -> Stops:
        """
        Reads the messages `src/scotch/docs/stops.toml` declares.
        """
        return Stops.read(self.root / Stops.path)

    @cached_property
    def tasks(self) -> tuple[Task, ...]:
        """
        Lists the tasks the repository declares.
        """
        return Task.listed(self.root)

    @cached_property
    def templates(self) -> tuple[Template, ...]:
        """
        Reads each Markdown issue template under `.github/ISSUE_TEMPLATE/`.
        """
        return tuple(
            map(Template.read, sorted(self.root.glob(".github/ISSUE_TEMPLATE/*.md")))
        )

    @property
    def toolchain(self) -> frozenset[Path]:
        """
        Lists the files that set the tools every job installs, meaning each
        provisioning action's manifest and the mise config and lockfile.
        """
        return frozenset(
            {
                *(action.path for action in self.actions if action.provisions),
                self.mise.lockfile,
                self.mise.path
            }
        )

    @cached_property
    def tracked(self) -> tuple[Path, ...]:
        """
        Lists each file `git ls-files` reports git tracks, relative to
        `root`.
        """
        listing = run(
            ["git", "ls-files", "-z"],
            capture_output = True,
            check          = True,
            cwd            = self.root,
            text           = True
        )
        return tuple(Path(name) for name in listing.stdout.split("\0") if name)

    @cached_property
    def usage(self) -> Usage:
        """
        Reads the commands the usage spec and the help text of the mise on
        `PATH` declare.
        """
        return Usage.printed(self.root)

    @cached_property
    def validation(self) -> Validation:
        """
        Runs `mise tasks validate`, which exits nonzero on the errors its
        report lists.
        """
        report = run(
            ["mise", "tasks", "validate", "--json"],
            capture_output = True,
            check          = False,
            cwd            = self.root,
            text           = True
        )
        return Validation.model_validate_json(report.stdout)

    @cached_property
    def workflows(self) -> tuple[Workflow, ...]:
        """
        Reads each workflow under `.github/workflows/`.
        """
        return tuple(
            map(Workflow.read, sorted(self.root.glob(".github/workflows/*.yml")))
        )

    @cached_property
    def wrappers(self) -> tuple[Path, ...]:
        """
        Lists the wrappers in the folder the `_.path` entry in
        `.mise/config.toml` names, which mise resolves against the directory
        holding `.mise`.
        """
        return tuple(sorted((self.root / self.mise.wrappers).iterdir()))

    def action(self, uses: str) -> Action | None:
        """
        Finds the composite action a step's `uses` names through GitHub's
        self-repository syntax, a path from the repository's root behind
        `$/`.

        Returns:
            The action, or `None` where `uses` names an action outside the
            repository.
        """
        path = self.root / uses.removeprefix("$/") / "action.yml"

        return next((action for action in self.actions if action.path == path), None)

    def cargo(self, directory: Path) -> CargoConfig:
        """
        Merges each `.cargo/config.toml` Cargo reads when it starts in
        `directory`, the one in `directory` and in each folder above it up
        to the root, each setting taking the value of the deepest file that
        sets it.

        Returns:
            The merged settings, at the path of the file setting the age,
            or of the root's file where none does, with the path of the
            file setting the policy beside them.
        """
        files = [
            CargoConfig.read(path)
            for folder in (directory, *directory.parents)
            if folder.is_relative_to(self.root)
            and (path := folder / ".cargo" / "config.toml").is_file()
        ]
        aged   = next((file for file in files if file.age), None)
        pinned = next((file for file in files if file.policy), None)

        return CargoConfig.model_validate(
            {
                "path": aged.path if aged else self.root / ".cargo" / "config.toml",
                "policy_path" : pinned and pinned.path,
                "registry"    : {"global-min-publish-age": aged and aged.age},
                "resolver"    : {"incompatible-publish-age": pinned and pinned.policy}
            }
        )

    def declaring(self, task: Task | None) -> Path:
        """
        Finds the file declaring `task`, the file mise names as its source,
        or `.mise/config.toml` where mise names none or lists no such task.
        """
        return (task and task.source) or self.mise.path

    def lines(self) -> Iterator[tuple[Path, int | None, str]]:
        """
        Yields each line of every task file and every wrapper beside the
        file holding it and its number, counted from one, then each line of
        every command a task declared in TOML runs beside the file declaring
        the task and the number of the first line there holding it, `None`
        where the file holds it only through an escape.
        """
        for path in (*(task.file for task in self.tasks if task.file), *self.wrappers):
            for line, text in enumerate(
                path.read_text(encoding="utf-8").splitlines(),
                start = 1
            ):
                yield path, line, text

        for task in self.tasks:
            if task.source and (
                commands := [command for command in task.run if isinstance(
                    command,
                    str
                )]
            ):
                declared = task.source.read_text(encoding="utf-8").splitlines()

                for text in chain.from_iterable(map(str.splitlines, commands)):
                    line = next(
                        (line for line, held in enumerate(
                            declared,
                            start = 1
                        ) if text in held),
                        None
                    )

                    yield task.source, line, text

    def reports(self, job: Job) -> tuple[tuple[str, str], ...]:
        """
        Pairs the name of each check `job` reports with each task it runs,
        reading the rows of the workflow it calls where it calls one.
        """
        if not job.uses:
            return job.checks

        return tuple(
            (f"{job.name} / {name}", task)
            for workflow in self.workflows
            if workflow.path.name == Path(job.uses).name
            for row in workflow.rows
            for name, task in row.checks
        )

    def summarizes(self, step: Step) -> bool:
        """
        Reads whether `step` writes the workflow step summary, either from
        its own script, from a task its script runs through `mise run`, or
        from a task file its script runs by its path.
        """
        started = {self.root / command for command in step.commands}

        return step.writes_summary or any(
            task.writes_summary
            for task in self.tasks
            if task.name in step.tasks or task.file in started
        )

    def task(self, name: str) -> Task | None:
        """
        Finds the task `name` names.

        Returns:
            The task, or `None` where mise lists no task of that name.
        """
        return next((task for task in self.tasks if task.name == name), None)
