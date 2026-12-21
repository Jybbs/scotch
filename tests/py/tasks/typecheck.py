"""
Exercises the search for single-file components before `site:typecheck`
calls the TypeScript compiler.
"""

from collections.abc  import Callable
from common.stand_ins import StandIn
from pathlib          import Path
from pytest           import Config, MonkeyPatch, mark


@mark.parametrize("folder", [".vitepress", "pages", "../tests/site"])
def test_a_hidden_component_stops_type_checking(
    folder       : str,
    monkeypatch  : MonkeyPatch,
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
):
    """
    Asserts that the search reports an ignored component in the site
    configuration, pages, or tests before the compiler runs.
    """
    (tmp_path / ".ripgreprc").write_text("--max-depth=1\n")
    monkeypatch.setenv("RIPGREP_CONFIG_PATH", str(tmp_path / ".ripgreprc"))
    docs = tmp_path / "docs"
    (docs / ".vitepress").mkdir(parents=True)
    (docs / "pages").mkdir()
    (tmp_path / "tests" / "site").mkdir(parents=True)
    component = docs / folder / ".hidden" / "two words.vue"
    component.parent.mkdir()
    (component.parent.parent / ".ignore").write_text(".hidden/\n")
    component.touch()
    task = pytestconfig.rootpath / ".mise" / "tasks" / "site" / "typecheck"

    result = stand_in("bun").start([task], docs)

    assert result.returncode != 0
    assert str(component.relative_to(docs)) in result.stderr
    assert not (tmp_path / "arguments.log").exists()


def test_a_linked_component_stops_type_checking(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
):
    """
    Asserts that the search reports a symlinked component before the
    compiler runs.
    """
    docs = tmp_path / "docs"
    (docs / ".vitepress").mkdir(parents=True)
    (docs / "pages").mkdir()
    (tmp_path / "tests" / "site").mkdir(parents=True)
    (tmp_path / "card.vue").touch()
    (docs / "pages" / "card.vue").symlink_to(tmp_path / "card.vue")
    task = pytestconfig.rootpath / ".mise" / "tasks" / "site" / "typecheck"

    result = stand_in("bun").start([task], docs)

    assert result.returncode != 0
    assert "pages/card.vue" in result.stderr
    assert not (tmp_path / "arguments.log").exists()


def test_only_a_complete_search_reaches_the_compiler(
    pytestconfig : Config,
    stand_in     : Callable[..., StandIn],
    tmp_path     : Path
):
    """
    Asserts that a missing test folder fails the task and an empty one
    beside TypeScript alone permits type checking with the caller's
    arguments.
    """
    docs = tmp_path / "docs"
    (docs / ".vitepress").mkdir(parents=True)
    (docs / "pages").mkdir()
    task = pytestconfig.rootpath / ".mise" / "tasks" / "site" / "typecheck"
    bun  = stand_in("bun")

    assert bun.start([task], docs).returncode != 0
    assert not (tmp_path / "arguments.log").exists()

    (tmp_path / "tests" / "site").mkdir(parents=True)
    (docs / ".vitepress" / "config.ts").touch()

    assert bun.start([task, "--noEmit"], docs).returncode == 0
    assert bun.arguments[-1] == "--noEmit"
