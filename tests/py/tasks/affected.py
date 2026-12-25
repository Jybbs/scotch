"""
Pins what the `affected` tasks hand the test runners they wrap:

- The pytest-testmon flags `py:affected` and the `py:full` task it depends
  on hand pytest, selecting where every file testmon cannot trace matches
  the last full run that passed or failed its tests and running the whole
  suite first otherwise
- The mise settings that task's freshness check reads
- The reference `site:affected` hands Vitest's `--changed`

Each `py:affected` case runs the task through `mise run` inside a scratch
git checkout, with a stand-in executable first on `PATH` that logs each call
it receives.
"""

from collections.abc  import Callable
from common.stand_ins import Affected, StandIn
from pathlib          import Path
from pytest           import Config, mark, param
from tomllib          import loads


def test_a_full_run_with_failures_records_the_files(affected: Affected):
    """
    Asserts that a full run whose tests fail exits one after selecting, and
    records the files, so the next run only selects.
    """
    assert affected.run(status=1).returncode == 1
    assert affected.calls == ["--testmon-noselect", "--testmon-forceselect"]
    assert affected.run(status=1).returncode == 1
    assert affected.calls == [
        "--testmon-noselect", "--testmon-forceselect", "--testmon-forceselect"
    ]


@mark.parametrize(
    "files",
    [
        param({"fixture.txt": "one", "module.py": "one"}, id="nothing-changed"),
        param({"fixture.txt": "one", "module.py": "two"}, id="python-changed"),
        param(
            {"added.py": "", "fixture.txt": "one", "module.py": "one"},
            id = "python-added"
        )
    ]
)
def test_a_change_testmon_traces_selects(files: dict[str, str], recorded: Affected):
    """
    Asserts that a run after a full one selects under
    `--testmon-forceselect`, which keeps the `-m` the suite's `addopts`
    passes, wherever the text of every file outside the Python matches what
    the full run recorded, one rewritten with the same text included.
    """
    recorded.write(**files)

    assert recorded.run("-x").returncode == 0
    assert recorded.calls == ["--testmon-forceselect -x"]


def test_a_narrowed_run_narrows_only_the_selecting_call(affected: Affected):
    """
    Asserts that an argument reaches the selecting call alone, so the full
    run it follows runs every test and records the files.
    """
    assert affected.run("-k", "name").returncode == 0
    assert affected.calls == ["--testmon-noselect", "--testmon-forceselect -k name"]
    assert affected.run().returncode == 0
    assert affected.calls[2:] == ["--testmon-forceselect"]


@mark.parametrize(
    "files",
    [
        param({"fixture.txt": "two", "module.py": "one"}, id="changed"),
        param(
            {"added.toml": "", "fixture.txt": "one", "module.py": "one"},
            id = "added"
        ),
        param({"fixture.txt": None, "module.py": "one"}, id="deleted"),
        param(
            {"fixture.txt": "one", "fixtures/run.py": "", "module.py": "one"},
            id = "fixture-python-added"
        ),
        param(
            {"fixture.txt": "one", "module.py": "one", "src/scotch/cli/run.py": ""},
            id = "cli-python-added"
        )
    ]
)
def test_a_change_testmon_cannot_trace_runs_every_test(
    files    : dict[str, str | None],
    recorded : Affected
):
    """
    Asserts that a run after a full one runs the whole suite under
    `--testmon-noselect` before it selects, wherever a file outside the
    Python, a Python file under a `fixtures` folder that a test reads
    without importing, or a file under `src/scotch/cli/` whose docstrings
    the help snapshots read, changed, was added, or was deleted, and that
    the run after it selects alone.
    """
    recorded.write(**files)

    assert recorded.run().returncode == 0
    assert recorded.calls == ["--testmon-noselect", "--testmon-forceselect"]
    assert recorded.run().returncode == 0
    assert recorded.calls[2:] == ["--testmon-forceselect"]


def test_an_interrupted_full_run_records_nothing(affected: Affected):
    """
    Asserts that a full run ending on a status above one, the status pytest
    gives an interrupted run, exits with that status without selecting and
    records nothing, so the next run is full again.
    """
    assert affected.run(status=2).returncode != 0
    assert affected.run().returncode == 0
    assert affected.calls == [
        "--testmon-noselect", "--testmon-noselect", "--testmon-forceselect"
    ]


def test_the_config_hashes_task_sources(pytestconfig: Config):
    """
    Asserts that the project's mise configuration hashes the contents of
    task sources, so a touched file whose text is unchanged leaves `py:full`
    skipped, and keeps the testmon data file under `.cache/testmon`.
    """
    config = loads((pytestconfig.rootpath / ".mise" / "config.toml").read_text())

    assert config["settings"]["task"]["source_freshness_hash_contents"] is True
    assert config["env"]["TESTMON_DATAFILE"] == "{{config_root}}/.cache/testmon/data"


def test_the_first_run_runs_every_test_and_records_the_files(affected: Affected):
    """
    Asserts that a run finding no recorded files runs the whole suite under
    `--testmon-noselect` before it selects, and records the files so the
    next run selects alone.
    """
    assert affected.run().returncode == 0
    assert affected.calls == ["--testmon-noselect", "--testmon-forceselect"]
    assert affected.run().returncode == 0
    assert affected.calls[2:] == ["--testmon-forceselect"]


def test_the_site_selects_against_main(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
):
    """
    Asserts that `site:affected` runs the site's suite and then the scripts'
    under `--changed origin/main` and each suite's own config, passing every
    further argument through.
    """
    calls  = tmp_path / "calls.log"
    bun    = stand_in("bun", f'printf "%s\\n" "$*" >> "{calls}"')
    result = bun.start(
        [pytestconfig.rootpath / ".mise" / "tasks" / "site" / "affected", "--bail=1"],
        bun.root
    )

    assert result.returncode == 0
    assert calls.read_text().splitlines() == [
        f"{flags} run ./node_modules/.bin/vitest run --changed origin/main "
        f"--config .vitepress/config/{config} --passWithNoTests --bail=1"
        for flags, config in (
            ("--no-orphans", "vitest.config.ts"),
            ("--bun --no-orphans", "vitest.scripts.config.ts")
        )
    ]
