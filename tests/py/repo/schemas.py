"""
Pins what each record in `scotch.repo.schemas` reads out of the file it
describes, and the facts the checks read off those records.
"""

from collections.abc import Callable
from common.sample   import Sample
from datetime        import UTC, datetime, timedelta
from os              import environ
from pathlib         import Path
from pydantic        import ValidationError
from pytest          import mark, param, raises
from pytest_subprocess.fake_process import FakeProcess
from re         import Match
from subprocess import CalledProcessError

from scotch.repo.formats import Format
from scotch.repo.schemas import (
    Action,
    Cache,
    Diagnostic,
    Finding,
    Issue,
    Job,
    Level,
    License,
    Lock,
    MiseConfig,
    Package,
    Pyproject,
    Script,
    Step,
    Task,
    Trigger,
    Usage,
    Workflow,
    exact,
    normalized,
    pinned
)


@mark.parametrize(
    ("finding", "output", "rendered"),
    [
        param(
            Finding(line=3, message="Drifted", path=Path("a/b.yml")),
            Format.TEXT,
            "a/b.yml:3: error: Drifted",
            id = "text-error-at-a-line"
        ),
        param(
            Finding(level=Level.WARNING, message="Drifted", path=Path("a/b.yml")),
            Format.TEXT,
            "a/b.yml: warning: Drifted",
            id = "text-warning-at-a-file"
        ),
        param(
            Finding(line=3, message="100% off\r\nnext", path=Path("a,b:c.yml")),
            Format.GITHUB,
            "::error file=a%2Cb%3Ac.yml,line=3::100%25 off%0D%0Anext",
            id = "github-escaped"
        ),
        param(
            Finding(level=Level.WARNING, message="Drifted", path=Path("a.yml")),
            Format.GITHUB,
            "::warning file=a.yml::Drifted",
            id = "github-at-a-file"
        )
    ]
)
def test_a_finding_renders_in_each_format(
    finding  : Finding,
    output   : Format,
    rendered : str
):
    """
    Asserts that a finding prints as its path, its line where it has one,
    its level, and its message, or as the workflow command of its level,
    escaping `%` and line breaks in the message and `,` and `:` in the file
    property as GitHub's command syntax requires, and leaving out the line
    where it has none.
    """
    assert finding.render(output) == rendered


@mark.parametrize(
    "new",
    [
        param('license-files   = "LICENSE.md"', id="field-out-of-shape"),
        param("license-files   = ", id="unparsable-toml")
    ]
)
def test_a_file_out_of_its_records_shape_fails_naming_the_file(
    new    : str,
    sample : Sample
):
    """
    Asserts that a file failing to parse, or to validate as its record,
    raises the validation error titled with the file's path.
    """
    sample.edit("pyproject.toml", new=new, old='license-files   = ["LICENSE.md"]')
    path = sample.root / "pyproject.toml"

    with raises(ValidationError) as error:
        Pyproject.read(path)

    assert error.value.title == str(path)


@mark.parametrize(
    ("text", "identifier", "holders"),
    [
        param(
            "Copyright (C) 2023 James Parkington\n\nSPDX-License-Identifier: "
            "GPL-3.0-or-later\n\nCopyright (C) 2007 Free Software Foundation\n",
            "GPL-3.0-or-later",
            ("James Parkington",),
            id = "one"
        ),
        param(
            "Copyright (c) 2021-2023 Ada Lovelace, Alan Turing and Grace Hopper\n\n"
            "SPDX-License-Identifier: MIT\n",
            "MIT",
            ("Ada Lovelace", "Alan Turing", "Grace Hopper"),
            id = "several"
        ),
        param(
            "The Unlicense\n\nThis is free and unencumbered software.\n",
            None,
            (),
            id = "none"
        )
    ]
)
def test_a_license_reads_its_identifier_and_holders(
    holders    : tuple[str, ...],
    identifier : str | None,
    text       : str,
    tmp_path   : Path
):
    """
    Asserts that a license file reads the SPDX expression its
    `SPDX-License-Identifier` line declares and the names after the years
    on its first copyright line as its holders, split on the commas and the
    `and` between them.
    """
    path = tmp_path / "LICENSE.md"
    path.write_text(text)

    assert License.read(path) == License(
        holders    = holders,
        identifier = identifier,
        path       = path
    )


@mark.parametrize(
    ["window", "days", "hold"],
    [
        param("3 days", 3, timedelta(days=3), id = "days"),
        param("1 day",  1, timedelta(days=1), id = "one-day"),
        param("1 week", None, timedelta(), id = "another-spelling"),
        param("",       None, timedelta(), id = "unset")
    ]
)
def test_a_window_reads_as_the_count_of_days_it_names(
    days   : int | None,
    hold   : timedelta,
    window : str
):
    """
    Asserts that `[tool.uv].exclude-newer` reads as a count of days and a
    duration where it spells `N days`, and as neither where it spells any
    other window or none, on a task script as on `pyproject.toml`.
    """
    script = Script.model_validate(
        {"path": "task", "tool": {"uv": {"exclude-newer": window}}}
    )

    assert (script.days, script.hold) == (days, hold)


def test_a_help_listing_no_command_stops_the_read():
    """
    Asserts that a `mise --help` with no `Commands:` section raises rather
    than reading as a mise with only the commands the usage spec declares.
    """
    with raises(ValueError, match="lists no command"):
        Usage.parsed("Usage: mise [FLAGS]\n\nFlags:\n  -C, --cd <DIR>", "cmd audit")


@mark.parametrize(
    ("task", "guard"),
    [param("py:test", "!github.event.pull_request.draft", id="row")]
)
def test_a_job_reads_the_draft_guard_its_kind_takes(guard: str, task: str):
    """
    Asserts that a job other than a gate takes the draft guard alone.
    """
    assert Job.model_validate(
        {"id": "job", "runs-on": "ubuntu-26.04", "steps": [{"run": f"mise run {task}"}]}
    ).guard == guard


def test_a_job_pairs_each_legs_check_name_with_its_tasks():
    """
    Asserts that a job names each leg's check from the matrix expression in
    its `name`, beside each task the leg runs other than a task of the `gha`
    group, which the job's tasks still list.
    """
    job = Job.model_validate(
        {
            "id"       : "check",
            "name"     : "${{ matrix.name }}",
            "runs-on"  : "ubuntu-26.04",
            "steps"    : [
                {"run": "mise run ${{ matrix.task }}"},
                {"run": "mise run gha:total -- out"}
            ],
            "strategy" : {
                "matrix": {
                    "include": [
                        {"name": "Lockfiles", "task": "lock:check"},
                        {"name": "Coverage", "task": "py:coverage"}
                    ]
                }
            }
        }
    )

    assert job.checks == (("Lockfiles", "lock:check"), ("Coverage", "py:coverage"))
    assert "gha:total" in job.tasks


def test_a_job_reads_one_need_as_a_list():
    """
    Asserts that a job's `needs` reads a single job as a list of one.
    """
    assert Job.model_validate(
        {"id": "scoresheet", "needs": "check", "runs-on": "ubuntu-26.04"}
    ).needs == ("check",)


def test_a_lockfile_finds_the_version_it_resolves(sample: Sample):
    """
    Asserts that the lockfile returns the version it resolves for a package,
    an empty version for a package locked from a path, and `None` for a
    package it does not resolve.
    """
    lock = Lock.read(sample.root / "uv.lock")

    assert lock.version("minijinja") == "2.24.0"
    assert lock.version("sample") == ""
    assert lock.version("pyyaml") is None
    assert lock.package("minijinja") == Package(name="minijinja", version="2.24.0")
    assert lock.package("pyyaml") is None


def test_a_mise_with_no_usage_command_stops_the_read(fp: FakeProcess, tmp_path: Path):
    """
    Asserts that a `mise usage` exiting nonzero raises rather than reading
    as a mise with no commands.
    """
    fp.register(["mise", "usage"], returncode=2)

    with raises(CalledProcessError):
        Usage.printed(tmp_path)


def test_a_package_dates_its_release_by_its_earliest_upload():
    """
    Asserts that a package reads its release as the earliest upload among
    its source distribution and its wheels, passing over a file the lockfile
    records no upload for, and as `None` where it records none.
    """
    package = Package.model_validate(
        {
            "name"    : "polars",
            "version" : "2.0.0",
            "sdist"   : {"upload-time": "2026-10-06T11:51:29.679Z"},
            "wheels"  : [{"upload-time": "2026-10-06T11:44:04.327Z"}, {}]
        }
    )

    assert package.released == datetime(2026, 10, 6, 11, 44, 4, 327000, tzinfo=UTC)
    assert Package(name="sample").released is None


@mark.parametrize(
    ("name", "expected"),
    [
        param("MiniJinja", "minijinja", id="case"),
        param("trove_classifiers", "trove-classifiers", id="underscore"),
        param("zope.interface", "zope-interface", id="dot"),
        param("a-_.b", "a-b", id="run")
    ]
)
def test_a_name_normalizes_as_pep_503_sets_out(expected: str, name: str):
    """
    Asserts that a project's name lowers its case and folds each run of `-`,
    `_`, and `.` into one `-`.
    """
    assert normalized(name) == expected


@mark.parametrize(
    ("pattern", "text", "matches"),
    [
        param(exact, "5.0.5", True, id="npm-release"),
        param(exact, "2.0.0-alpha.20", True, id="npm-prerelease"),
        param(exact, "1.0.0+build.5", True, id="npm-build"),
        param(exact, "^5.0.5", False, id="npm-caret"),
        param(exact, "~0.7.5", False, id="npm-tilde"),
        param(exact, "5.0", False, id="npm-short"),
        param(exact, "5.0.5 || 6.0.0", False, id="npm-either"),
        param(pinned, "hatchling==1.32.4", True, id="python-exact"),
        param(pinned, "trove-classifiers==2026.9.21.13", True, id="python-calendar"),
        param(pinned, "hatchling>=1.32", False, id="python-floor"),
        param(pinned, "hatchling==1.*", False, id="python-wildcard"),
        param(pinned, "hatchling", False, id="python-bare")
    ]
)
def test_an_exact_pin_names_one_version(
    matches : bool,
    pattern : Callable[[str], Match[str] | None],
    text    : str
):
    """
    Asserts that only a major, a minor, and a patch, with an optional
    prerelease and build, match the shape of one exact version as npm writes
    it, and that only a name, `==`, and one version with no wildcard match
    the shape of an exact Python pin.
    """
    assert bool(pattern(text)) is matches


def test_a_script_declaring_no_metadata_reads_as_none(sample: Sample):
    """
    Asserts that a file carrying no `script` block reads as `None`.
    """
    assert Script.read(sample.root / ".mise" / "tasks" / "py" / "test") is None


def test_a_script_reads_its_inline_metadata(sample: Sample):
    """
    Asserts that a task script reads the dependencies and `requires-python`
    its inline metadata declares, and maps each exact pin to its version
    under the name PEP 503 normalizes.
    """
    sample.edit(
        ".mise/tasks/gha/scoresheet",
        new = '["Mini_Jinja==2.24.0", "rich"]',
        old = '["minijinja==2.24.0"]'
    )
    script = Script.read(sample.root / ".mise" / "tasks" / "gha" / "scoresheet")

    assert script.dependencies == ("Mini_Jinja==2.24.0", "rich")
    assert script.python == ">=3.14"
    assert script.pins == {"mini-jinja": "2.24.0"}


def test_a_step_expands_the_matrix_expressions_in_its_inputs_and_script():
    """
    Asserts that expanding a step against one leg replaces each matrix
    expression in its inputs and its script with that leg's value, an
    expression naming a key the leg lacks with nothing, leaving an input
    that is no string as it stands.
    """
    step = Step.model_validate(
        {
            "run"  : "mise run ${{ matrix.task }}${{ matrix.absent }}",
            "with" : {"depth": 2, "tools": "${{matrix.tools}}"}
        }
    )
    expanded = step.expand({"task": "py:check", "tools": "python uv"})

    assert expanded.run == "mise run py:check"
    assert expanded.inputs == {"depth": 2, "tools": "python uv"}


@mark.parametrize(
    ("aliases", "command"),
    [
        param(("lockfile",), "mise lockfile", id="aliased"),
        param((), "mise run lock:check", id="unaliased")
    ]
)
def test_a_task_runs_through_its_alias_where_it_has_one(
    aliases : tuple[str, ...],
    command : str
):
    """
    Asserts that a task's command runs it through its first alias where it
    has one, and through `mise run` and its name otherwise.
    """
    task = Task(
        aliases = aliases,
        depends = (),
        file    = None,
        name    = "lock:check"
    )

    assert task.command == command


def test_a_step_reads_the_tasks_tools_and_summary_its_inputs_and_script_name():
    """
    Asserts that a step reads the tasks its script runs through `mise run`,
    reading past a flag ahead of a task's name, the tools its `tools` input
    names as a set, the cache each of its `tools` and `cache` inputs names,
    whether it saves them, whether it restores the package cache through a
    fixed or a computed `packages` input, and whether its script names the
    step summary.
    """
    step = Step.model_validate(
        {
            "run": (
                "mise run lock:check && mise run --skip-deps py:test\n"
                'mise run --report-file "$RUNNER_TEMP/report.json" site:press\n'
                'echo x >> "$GITHUB_STEP_SUMMARY"'
            ),
            "with": {"save": "true", "tools": "uv python"}
        }
    )

    assert step.tasks == ("lock:check", "py:test", "site:press")
    assert step.tools == frozenset({"python", "uv"})
    assert step.caches == {Cache.TOOLS: "python uv"}
    assert step.saves
    assert step.writes_summary
    assert not Step.model_validate({"with": {"save": "false"}}).saves
    assert Step.model_validate({"with": {"cache": "true"}}).caches == {
        Cache.COMPILER: ""
    }
    assert Step.model_validate({"with": {"cache": "false"}}).caches == {}
    assert Step.model_validate({"with": {"packages": "true"}}).packages
    assert Step.model_validate(
        {"with": {"packages": "${{ contains(matrix.tools, 'bun') }}"}}
    ).packages
    assert not Step.model_validate({"with": {"packages": False}}).packages
    assert not Step().packages
    assert Step().tools == frozenset()
    assert Step().caches == {}


def test_a_step_splits_what_it_uses():
    """
    Asserts that a step splits a remote action from the commit it is pinned
    to, and reads a local action as having no pin.
    """
    remote = Step(uses="actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1")
    local  = Step(uses="$/.github/actions/provision")

    assert (
        remote.action, remote.pin
    ) == ("actions/checkout", "3d3c42e5aac5ba805825da76410c181273ba90b1")
    assert (local.action, local.pin) == ("$/.github/actions/provision", "")


def test_a_task_without_a_file_writes_no_summary():
    """
    Asserts that a task declared inline, which has no file, reads as never
    writing the step summary.
    """
    assert not Task(depends=(), file=None, name="repo:inline").writes_summary


def test_a_workflow_fires_only_on_its_events(sample: Sample):
    """
    Asserts that a workflow fires on an event it declares with no filter for
    every path, through the filter of one that declares a filter, and never
    on an event it does not declare.
    """
    workflows = sample.root / ".github" / "workflows"
    ci        = Workflow.read(workflows / "ci.yml")
    site      = Workflow.read(workflows / "site.yml")
    run       = Path("src/scotch/cli/run.py")

    assert ci.fires("workflow_dispatch", run)
    assert ci.fires("pull_request", run)
    assert not site.fires("pull_request", run)
    assert site.fires("pull_request", Path("rust/src/boards.rs"))
    assert not ci.fires("push", run)


@mark.parametrize(
    ("matrix", "legs"),
    [
        param({}, ({},), id="none"),
        param(
            {"os": ["a", "b"], "tools": ["x", "y"]},
            (
                {"os": "a", "tools": "x"},
                {"os": "a", "tools": "y"},
                {"os": "b", "tools": "x"},
                {"os": "b", "tools": "y"}
            ),
            id = "axes"
        ),
        param(
            {"include": [{"task": "a"}, {"task": "b"}]},
            ({"task": "a"}, {"task": "b"}),
            id = "include"
        ),
        param(
            {"include": [{"task": "b"}], "tools": ["x", "y"]},
            ({"task": "b", "tools": "x"}, {"task": "b", "tools": "y"}),
            id = "include-merged"
        ),
        param(
            {
                "include" : [{"task": "b", "tools": "x"}, {"tools": "z"}],
                "tools"   : ["x", "y"]
            },
            ({"task": "b", "tools": "x"}, {"tools": "y"}, {"tools": "z"}),
            id = "include-matched-or-added"
        )
    ]
)
def test_a_job_expands_its_matrix_into_legs(
    legs   : tuple[dict[str, str], ...],
    matrix : dict[str, list[str] | list[dict[str, str]]]
):
    """
    Asserts that a job crosses every axis value with every other axis's,
    merges an `include` entry into each leg it overwrites no axis value of,
    takes an entry fitting no leg as a leg of its own, and runs one empty
    leg where it declares no matrix.
    """
    job = Job.model_validate(
        {"id": "check", "runs-on": "ubuntu-26.04", "strategy": {"matrix": matrix}}
    )

    assert job.legs == legs


@mark.parametrize(
    ("condition", "always"),
    [
        param("always()", True, id="bare"),
        param("${{ always() }}", True, id="wrapped"),
        param(
            "${{ always() && !github.event.pull_request.draft }}",
            True,
            id = "guarded"
        ),
        param("${{ always() && !cancelled() }}", False, id="joined-otherwise"),
        param("${{ !cancelled() }}", False, id="other"),
        param("", False, id="none")
    ]
)
def test_a_job_reads_whether_it_runs_always(always: bool, condition: str):
    """
    Asserts that a job runs under `always()` whether or not its condition
    is wrapped in `${{ }}`, alone or joined to the draft guard, and under no
    other condition.
    """
    assert Job.model_validate(
        {"id": "scoresheet", "if": condition, "runs-on": "ubuntu-26.04"}
    ).always is always


@mark.parametrize(
    ("paths", "path", "fires"),
    [
        param((), "src/scotch/cli/run.py", True, id="no-filter"),
        param(
            ("**",),
            "src/scotch/cli/run.py",
            True,
            id = "double-star-crossing-slashes"
        ),
        param(
            ("src/*",),
            "src/scotch/cli/run.py",
            False,
            id = "star-stopping-at-a-slash"
        ),
        param(("src/*",), "src/run.py", True, id="star-within-a-folder"),
        param(
            ("**", "!docs/pages/**"),
            "docs/pages/index.md",
            False,
            id = "later-negation"
        ),
        param(
            ("**", "!docs/pages/**"),
            "docs/assets/a.svg",
            True,
            id = "negation-elsewhere"
        ),
        param(
            ("!docs/pages/**", "docs/**"),
            "docs/pages/index.md",
            True,
            id = "later-pattern-taking-back-in"
        ),
        param(("!docs/**",), "docs/pages/index.md", False, id="negation-alone"),
        param(("rust/**",), "pyproject.toml", False, id="unmatched")
    ]
)
def test_a_trigger_fires_where_the_last_matching_pattern_takes_the_path_in(
    fires : bool,
    path  : str,
    paths : tuple[str, ...]
):
    """
    Asserts that a filter declaring no pattern fires on every path, and
    that otherwise the last pattern matching a path decides, a `**` segment
    spanning folders, a `*` stopping at a `/`, and a pattern opening on `!`
    leaving the path out.
    """
    assert Trigger(paths=paths).fires(Path(path)) is fires


@mark.parametrize(
    ("path", "fires"),
    [
        param("docs/pages/index.md", False, id="ignored"),
        param("src/scotch/cli/run.py", True, id="outside-the-ignore")
    ]
)
def test_a_trigger_never_fires_on_a_path_its_ignore_matches(fires: bool, path: str):
    """
    Asserts that a path any `paths-ignore` pattern matches never fires the
    event, while a path none matches fires it as an unfiltered event does.
    """
    trigger = Trigger.model_validate({"paths-ignore": ["docs/pages/**"]})

    assert trigger.fires(Path(path)) is fires


@mark.parametrize(
    ("trigger", "unmatched"),
    [
        param({"paths": ["src/**", "docs/**"]}, ("docs/**",), id="plain"),
        param({"paths": ["!src/**", "!docs/**"]}, ("!docs/**",), id="negated"),
        param({"paths-ignore": ["src/**", "docs/**"]}, ("docs/**",), id="ignored"),
        param({}, (), id="no-filter")
    ]
)
def test_a_trigger_lists_each_pattern_matching_no_tracked_file(
    trigger   : dict[str, list[str]],
    unmatched : tuple[str, ...]
):
    """
    Asserts that a trigger lists each pattern of `paths` and `paths-ignore`
    as written where no tracked file matches it once a leading `!` is taken
    off.
    """
    tracked = [Path("src/scotch/cli/run.py")]

    assert Trigger.model_validate(trigger).unmatched(tracked) == unmatched


def test_a_workflow_lists_each_job_its_gate_leaves_out(sample: Sample):
    """
    Asserts that a workflow lists each job its gate does not wait for, and
    nothing where it has no gate at all.
    """
    sample.edit(".github/workflows/ci.yml", new="needs: []", old="needs: check")

    assert Workflow.read(
        sample.root / ".github" / "workflows" / "ci.yml"
    ).ungated == ("check",)

    sample.edit(
        ".github/workflows/ci.yml",
        new = "mise run py:test",
        old = "mise run gha:scoresheet"
    )
    workflow = Workflow.read(sample.root / ".github" / "workflows" / "ci.yml")

    assert workflow.gate is None
    assert workflow.ungated == ()


def test_a_workflow_lists_the_files_its_push_filter_leaves_out(sample: Sample):
    """
    Asserts that a workflow lists each cache its steps save and, relative to
    the root, each file and its own file that its `push` filter leaves out,
    and reads no filter where it fires on no push, matching each pattern of
    the filter so that:

    - `*` stops at a `/`
    - A `**` segment spans folders
    - A later `!` pattern leaves out what an earlier one took in
    """
    root = sample.root
    warm = Workflow.read(root / ".github" / "workflows" / "warm.yml")
    ci   = Workflow.read(root / ".github" / "workflows" / "ci.yml")

    assert warm.saved == {Cache.COMPILER, Cache.TOOLS}
    assert warm.triggers["push"].paths[0] == ".github/actions/provision/action.yml"
    assert warm.unfiltered([root / ".mise" / "config.toml"], root) == []
    assert warm.unfiltered([root / "uv.lock"], root) == [Path("uv.lock")]
    assert "push" not in ci.triggers
    assert ci.unfiltered([], root) == [Path(".github/workflows/ci.yml")]

    sample.edit(
        ".github/workflows/warm.yml",
        new = "      - .mise/*.toml\n",
        old = "      - .mise/config.toml\n"
    )
    globbed = Workflow.read(root / ".github" / "workflows" / "warm.yml")

    assert globbed.unfiltered([root / ".mise" / "config.toml"], root) == []
    assert globbed.unfiltered([root / ".mise" / "tasks" / "py" / "test"], root) == [
        Path(".mise/tasks/py/test")
    ]

    sample.edit(
        ".github/workflows/warm.yml",
        new = '      - .mise/**\n      - "!.mise/mise.lock"\n',
        old = "      - .mise/*.toml\n      - .mise/mise.lock\n"
    )
    negated = Workflow.read(root / ".github" / "workflows" / "warm.yml")

    assert negated.unfiltered([root / ".mise" / "mise.lock"], root) == [Path(
        ".mise/mise.lock"
    )]


def test_a_workflow_reads_its_triggers_jobs_and_gate(sample: Sample):
    """
    Asserts that a workflow reads its events from the `on` key YAML 1.1
    loads as `True`, a pull request among them, and gives each job its key
    as its id, beside the name GitHub shows for it. It also finds the gate,
    its rows, and the tasks each row runs across its matrix, and lists its
    steps as declared and once for each leg, none of them saving a cache.
    """
    workflow = Workflow.read(sample.root / ".github" / "workflows" / "ci.yml")

    assert set(workflow.triggers) == {"pull_request", "workflow_dispatch"}
    assert workflow.triggers["workflow_dispatch"] == Trigger()
    assert workflow.triggers["pull_request"].types == (
        "opened", "ready_for_review", "reopened", "synchronize"
    )
    assert workflow.name == "CI"
    assert workflow.requests
    assert [job.id for job in workflow.jobs] == ["check", "scoresheet"]
    assert workflow.gate.name == "🖋️ Scoresheet"
    assert [job.tasks for job in workflow.rows] == [frozenset(
        {"lock:check", "py:coverage"}
    )]
    assert workflow.ungated == ()
    assert workflow.saved == frozenset()
    assert len(workflow.steps) == 5
    assert len(workflow.instances) == 8


def test_an_action_reads_its_inputs_steps_and_anchors(sample: Sample):
    """
    Asserts that a composite action reads the names of its inputs and its
    steps, provisions tools through `jdx/mise-action`, and finds the line of
    each anchor and alias its manifest carries, counting from one.
    """
    path = sample.root / ".github" / "actions" / "provision" / "action.yml"
    sample.edit(
        ".github/actions/provision/action.yml",
        new = "  save: &save\n",
        old = "  save:\n"
    )
    sample.edit(
        ".github/actions/provision/action.yml",
        new = "  again: *save\n  tools:\n",
        old = "  tools:\n"
    )
    action = Action.read(path)

    assert action.inputs == ("cache", "packages", "save", "again", "tools")
    assert action.provisions
    assert action.anchors == (9, 12)
    assert not action.model_copy(update={"steps": ()}).provisions


def test_an_action_reads_the_key_its_package_cache_restores_under(sample: Sample):
    """
    Asserts that a composite action finds the step restoring the package
    cache, the files its key hashes, and the keys a step saves the cache
    under to match it, and that a workflow saves it only under one of them.
    """
    root   = sample.root / ".github"
    action = Action.read(root / "actions" / "provision" / "action.yml")
    uses   = "$/.github/actions/provision"
    warm   = Workflow.read(root / "workflows" / "warm.yml")

    assert action.package.id == "packages"
    assert action.hashed == ("docs/bun.lock",)
    assert action.package_keys == {
        "${{ steps.*.outputs.packages-key }}", "bun-${{ hashFiles('docs/bun.lock') }}"
    }
    assert warm.saves(action.package_keys, uses)
    assert not (
        Workflow.read(root / "workflows" / "ci.yml")
                .saves(action.package_keys, uses)
    )
    assert not warm.saves((), uses)
    assert not action.model_copy(update={"steps": ()}).hashed
    assert not action.model_copy(update={"steps": ()}).package_keys


def test_an_issue_reads_as_one_sentence():
    """
    Asserts that an issue joins its details after its message in
    parentheses, and stands as its message alone where mise printed none.
    """
    issue = Issue(
        details  = "Tasks: a, b",
        message  = "Alias 'x' is shared",
        severity = Level.ERROR,
        task     = "a"
    )

    assert issue.sentence == "Alias 'x' is shared (Tasks: a, b)"
    assert issue.model_copy(update={"details": ""}).sentence == "Alias 'x' is shared"


def test_the_help_text_is_read_without_color(fp: FakeProcess, tmp_path: Path):
    """
    Asserts that `mise usage` and `mise --help` run in the caller's
    environment with `NO_COLOR` set, so a `CLICOLOR_FORCE` in the
    environment wraps no `Commands:` heading in an escape code.
    """
    environments: list[dict[str, str]] = []

    for command, stdout in (
        (["mise", "usage"], ""),
        (["mise", "--help"], "Commands:\n  audit\n")
    ):
        fp.register(
            command,
            callback = lambda process: environments.append(
                process.kwargs.get("env") or {}
            ),
            stdout = stdout
        )

    assert Usage.printed(tmp_path).commands == {"audit"}
    assert [
        (environment.get("NO_COLOR"), environment.get("PATH"))
        for environment in environments
    ] == [("1", environ["PATH"])] * 2


def test_the_manifest_lists_each_loose_build_pin(sample: Sample):
    """
    Asserts that the manifest lists each build requirement and build
    constraint that is not an exact pin, in the order it declares them.
    """
    sample.edit("pyproject.toml", new="hatchling>=1.32", old="hatchling==1.32.4")
    sample.edit("pyproject.toml", new="setuptools", old="setuptools==84.0.0")

    assert Pyproject.read(sample.root / "pyproject.toml").loose == (
        "hatchling>=1.32", "setuptools"
    )


def test_the_manifest_reads_the_facts_the_repository_page_carries(sample: Sample):
    """
    Asserts that the manifest reads the description and the keywords
    `[project]` declares, and the homepage `[project.urls]` declares beside
    its bare domain.
    """
    pyproject = Pyproject.read(sample.root / "pyproject.toml")

    assert pyproject.description == "Finds the stored game closest to a submitted one."
    assert pyproject.keywords == ("chess", "pgn")
    assert (
        pyproject.homepage, pyproject.domain
    ) == ("https://example.com", "example.com")


def test_the_manifest_reads_the_fields_the_checks_compare(sample: Sample):
    """
    Asserts that the manifest reads each field a check compares out of the
    table that declares it, and lists the build requirement beside the build
    constraint.
    """
    pyproject = Pyproject.read(sample.root / "pyproject.toml")

    assert [author.name for author in pyproject.authors] == ["James Parkington"]
    assert pyproject.builds == ("hatchling==1.32.4",)
    assert pyproject.constraints == ("setuptools==84.0.0",)
    assert pyproject.build_requirements == ("hatchling==1.32.4", "setuptools==84.0.0")
    assert (pyproject.license, pyproject.licenses) == ("MIT", (Path("LICENSE.md"),))
    assert (
        pyproject.python, pyproject.target, pyproject.uv
    ) == (">=3.14", "3.14", "==0.12.13")
    assert pyproject.loose == ()


def test_the_mise_config_reads_each_check_mise_doctor_project_runs(tmp_path: Path):
    """
    Asserts that each `[doctor.checks.<name>]` table reads under its name
    as the condition it passes on and the step printed where it fails, the
    command it runs left out.
    """
    (config := tmp_path / "config.toml").write_text(
        '[env]\n_.path = ".mise/bin"\n\n[tools]\npython = "3.14.6"\nuv = "0.12.13"\n\n'
        '[doctor.checks.venv]\ndescription = "Exists"\nhint = "uv sync"\n'
        'run = "test -d .venv"\n'
    )

    assert MiseConfig.read(config).diagnostics == {
        "venv": Diagnostic(description="Exists", hint="uv sync")
    }


def test_the_mise_config_reads_its_floor(sample: Sample):
    """
    Asserts that the mise config reads the release its `min_version` sets as
    the floor.
    """
    sample.edit(
        ".mise/config.toml",
        new = 'min_version = "2026.9.18"\n[env]',
        old = "[env]"
    )

    assert MiseConfig.read(sample.root / ".mise" / "config.toml").floor == "2026.9.18"


def test_the_mise_config_reads_its_pins_and_its_neighbors(sample: Sample):
    """
    Asserts that the mise config reads the Python and uv pins, the wrappers'
    folder, and the variables of its `[env]` block, reads no floor where
    it sets no `min_version`, cuts Python to its minor, and locates its
    lockfile beside it.
    """
    mise = MiseConfig.read(sample.root / ".mise" / "config.toml")

    assert (
        mise.python, mise.uv, mise.wrappers
    ) == ("3.14.6", "0.12.13", Path(".mise/bin"))
    assert mise.minor == "3.14"
    assert mise.lockfile == sample.root / ".mise" / "mise.lock"
    assert (mise.floor, mise.variables) == (None, {"_": {"path": ".mise/bin"}})
    assert mise.diagnostics == {}


def test_the_usage_spec_names_each_top_level_command_and_its_aliases(answered: Sample):
    """
    Asserts that the usage spec reads the name and every alias argument of
    each top-level command, hidden or not, and no subcommand, flag alias,
    property, or line of a raw string, joined with each command and alias,
    wrapped or not, under the `Commands:` section of `mise --help`.
    """
    assert Usage.printed(answered.root).commands == {
        "alias", "aliases", "audit", "b", "backend", "backend-list", "backends",
        "cfg", "config", "cur", "current", "help", "toml", "tool-alias"
    }
