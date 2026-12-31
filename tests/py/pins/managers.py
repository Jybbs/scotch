"""
Pins the lifts each kind of pin in `scotch.pins.managers` reads out of the
sample checkout against the answers stand-ins for mise, uv, Bun, Cargo,
git, and GitHub's REST endpoint give it, meaning which pins lag, the version
each lift moves to, the day it is dated to, the rewrites it carries, and the
advisories it clears, beside the error an answer that is no JSON raises.
"""

from collections.abc import Callable
from common.sample   import Sample
from datetime        import UTC, datetime, timedelta
from hashlib         import sha256
from json            import dumps, loads as from_json
from pathlib         import Path
from pydantic        import ValidationError
from pytest          import mark, param, raises
from pytest_subprocess.fake_popen   import FakePopen
from pytest_subprocess.fake_process import FakeProcess
from subprocess import CalledProcessError
from tomllib    import loads

from scotch.pins.managers import (
    ActionPins, BunPins, CargoPins, ChromePins, MisePins, UvPins
)
from scotch.pins.schemas import Advisory, Edit, Exemption, Lift, Pardon, Spelling
from scotch.pins.trees   import Tree
from scotch.repo.checks  import NodeTypesCheck, PinCheck, ScriptCheck


def crossing(outdated: Callable[..., None], releases: Callable[..., None]):
    """
    Answers `mise outdated` with `node` lagging `28.1.0` from the `26.11.1`
    the sample pins, and `mise ls-remote` with the releases of `node`, none
    newer inside the major `26`, `27.2.0` and `28.1.0` dated, `27.3.0` a
    prerelease, and one alpha mise leaves unflagged under a version PEP
    440 refuses.
    """
    outdated(node=("26.11.1", "28.1.0"))
    releases(
        "node",
        {"version": "26.10.0"},
        {"version": "26.11.1"},
        {"version": "27.2.0-alpha.0.4.0"},
        {"created_at": "2026-10-20T00:00:00Z", "version": "27.2.0"},
        {"prerelease": True, "version": "27.3.0"},
        {"created_at": "2026-10-21T00:00:00Z", "version": "28.1.0"}
    )


def current_release(commit: str, fp: FakeProcess, repository: str, tag: str):
    """
    Registers the latest release of the GitHub repository `repository` as
    the tag `tag`, naming the commit `commit`.
    """
    fp.register(
        ["gh", "api", f"repos/{repository}/releases/latest"],
        stdout = dumps({"published_at": "2026-10-01T00:00:00Z", "tag_name": tag})
    )
    fp.register(
        ["git", "ls-remote", "--tags", f"https://github.com/{repository}"],
        stdout = f"{commit}\trefs/tags/{tag}\n"
    )


def target(process: FakePopen) -> Path:
    """
    Reads the scratch project a stand-in `uv` command names after
    `--project`.
    """
    return Path(process.args[process.args.index("--project") + 1])


@mark.parametrize(
    ("types", "lifted"),
    [
        param("26.9.0", [], id="unpublished"),
        param(
            "27.0.3",
            [("27.2.0", datetime(2026, 10, 20, tzinfo=UTC))],
            id = "behind"
        ),
        param(
            "28.0.0",
            [("28.1.0", datetime(2026, 10, 21, tzinfo=UTC))],
            id = "caught-up"
        )
    ]
)
def test_node_stops_inside_the_major_of_the_newest_types(
    fp       : FakeProcess,
    lifted   : list[tuple[str, datetime]],
    outdated : Callable[..., None],
    releases : Callable[..., None],
    sample   : Sample,
    tree     : Tree,
    types    : str
):
    """
    Asserts that `node` lifts to its newest release inside the major the
    newest `@types/node` carries, passing over a prerelease and dated
    by `mise ls-remote`, naming the release to `mise lock`, stays where
    it stands where no release inside that major is newer, and lifts
    to its newest release once `@types/node` reaches that major, so
    `NodeTypesCheck` passes once both are written.
    """
    crossing(outdated, releases)
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "bun", "info",
            f"--cwd={tree.root / 'docs'}",
            "@types/node", "version", "--json"
        ],
        stdout = dumps(types)
    )
    lifts = list(MisePins(tree=tree).lifts())

    assert [(lift.newest, lift.released) for lift in lifts] == lifted
    assert [lift.bump for lift in lifts] == [f"node@{lift.newest}" for lift in lifts]

    for lift in lifts:
        sample.edit(
            ".mise/config.toml",
            new = f'node   = "{lift.newest}"',
            old = 'node   = "26.11.1"'
        )

    Edit(
        name     = "@types/node",
        path     = Path("docs/package.json"),
        spelling = Spelling.MEMBER,
        version  = types
    ).apply(tree.root)

    assert list(NodeTypesCheck(checkout=sample.checkout).scan()) == []


def test_a_bun_answer_that_is_no_json_fails_naming_bun_info(
    fp   : FakeProcess,
    tree : Tree
):
    """
    Asserts that `bun info` printing something other than JSON raises the
    validation error titled `bun info`, which `scotch lift pins` exits with.
    """
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "bun", "info",
            f"--cwd={tree.root / 'docs'}",
            "wrangler", "version", "--json"
        ],
        stdout = "error: no such package\n"
    )

    with raises(ValidationError, match=r"^1 validation error for bun info\n"):
        BunPins(tree=tree).info("version", "wrangler")


def test_a_cargo_deny_exit_other_than_one_raises(fp: FakeProcess, tree: Tree):
    """
    Asserts that `cargo-deny` exiting with a status other than 0 and 1
    raises the error of the command.
    """
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "cargo-deny", "--manifest-path",
            tree.root / "rust" / "Cargo.toml",
            "--format", "json", "check", "advisories"
        ],
        returncode = 2
    )

    with raises(CalledProcessError):
        CargoPins(tree=tree).audit(tree.root / "rust")


def test_a_crate_at_its_newest_release_lifts_nothing(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that a crate whose requirement names the release `cargo update`
    reports as no newer than the lock yields no lift, an operator opening
    the requirement included.
    """
    sample.edit(
        "rust/Cargo.toml",
        new = 'shakmaty = "=0.30.2"\n',
        old = 'shakmaty = "0.30.2"\n'
    )
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "cargo", "update", "--manifest-path",
            tree.root / "rust" / "Cargo.toml",
            "--workspace", "--dry-run", "--verbose"
        ],
        stderr = "   Unchanged shakmaty v0.30.2\n"
    )

    assert list(CargoPins(tree=tree).lifts()) == []


@mark.parametrize(
    ("floor", "lifted"),
    [
        param("2026.9.18", True, id="lagging"),
        param("2026.10.17", False, id="newest")
    ]
)
def test_the_floor_lifts_to_the_newest_release_of_mise(
    floor    : str,
    lifted   : bool,
    outdated : Callable[..., None],
    releases : Callable[..., None],
    sample   : Sample,
    tree     : Tree
):
    """
    Asserts that the floor `min_version` sets lifts to the newest release
    mise lists for itself, passing over a prerelease, and stays where it
    stands at that release.
    """
    sample.edit(".mise/config.toml", new=f'min_version = "{floor}"\n[env]', old="[env]")
    outdated()
    releases(
        "github:jdx/mise",
        {"created_at": "2026-10-21T01:29:26Z", "version": "2026.10.17"},
        {"prerelease": True, "version": "2026.11.0"},
        {"version": "2026.9.18"}
    )
    floor = Lift(
        current = "2026.9.18",
        edits   = (
            Edit(
                name     = "min_version",
                path     = Path(".mise/config.toml"),
                spelling = Spelling.ASSIGNMENT,
                version  = "2026.10.17"
            ),
        ),
        name     = "mise",
        newest   = "2026.10.17",
        path     = Path(".mise/config.toml"),
        released = datetime(2026, 10, 21, 1, 29, 26, tzinfo=UTC)
    )

    assert list(MisePins(tree=tree).lifts()) == ([floor] if lifted else [])


def test_a_crate_index_reads_from_the_lowercase_index_path(
    fp   : FakeProcess,
    tree : Tree
):
    """
    Asserts that the sparse index is read at the lowercase name's path for
    a crate whose name carries capitals, since the index keys every path
    in lowercase.
    """
    fp.register(
        ["curl", "--fail", "--silent", "https://index.crates.io/py/o3/pyo3"],
        stdout = dumps({"pubtime": "2026-10-20T00:00:00Z", "vers": "0.1.0"}) + "\n"
    )

    assert CargoPins(tree=tree).index("PyO3") == (
        {"pubtime": "2026-10-20T00:00:00Z", "vers": "0.1.0"},
    )


def test_a_crate_inside_the_window_is_held_or_lifted_through_its_exemption(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that a crate whose newest release the index dates less than the
    window before now stays where it stands and names the instant the window
    ends, unless `cargo-deny` reports an advisory against the lockfile that
    a copy relocked on the release no longer reports, which lifts the crate
    carrying an exemption that names its version, and that the sparse index
    path of a crate name shortens as Cargo shortens it.
    """
    sample.edit(
        "rust/Cargo.toml",
        new = 'shakmaty = "0.30.2"\nzoo = "1.0.0"\n',
        old = 'shakmaty = "0.30.2"\n'
    )
    tool = ["mise", "-C", tree.root, "exec", "--"]

    fp.register(
        [
            *tool,
            "cargo", "update", "--manifest-path",
            tree.root / "rust" / "Cargo.toml",
            "--workspace", "--dry-run", "--verbose"
        ],
        stderr =
            "   Unchanged shakmaty v0.30.2 (available: v0.31.0, published 1 day ago)\n"
            "   Unchanged zoo v1.0.0 (available: v1.1.0)\n"
    )

    for index, name, newest in (
        ("sh/ak", "shakmaty", "0.31.0"),
        ("3/z", "zoo", "1.1.0")
    ):
        fp.register(
            ["curl", "--fail", "--silent", f"https://index.crates.io/{index}/{name}"],
            stdout = dumps({"pubtime": "2026-10-23T00:00:00Z", "vers": newest}) + "\n"
        )

    def audit(*ids: str) -> str:
        """
        Writes what `cargo-deny` prints to its standard error, a log line, a
        warning, and one error for each of `ids`.
        """
        return "\n".join(
            dumps(line)
            for line in (
                {"type": "log", "fields": {"message": "log"}},
                {
                    "type"   : "diagnostic",
                    "fields" : {
                        "severity" : "warning",
                        "advisory" : {"id": "RUSTSEC-warn", "url": "https://warn"},
                        "graphs"   : [{"Krate": {"name": "zoo", "version": "1.0.0"}}]
                    }
                },
                *(
                    {
                        "type"   : "diagnostic",
                        "fields" : {
                            "severity" : "error",
                            "advisory" : {
                                "id"  : identifier,
                                "url" : f"https://{identifier}"
                            },
                            "graphs": [{"Krate": {"name": "zoo", "version": "1.0.0"}}]
                        }
                    }
                    for identifier in ids
                )
            )
        )

    deny = [
        *tool,
        "cargo-deny", "--manifest-path",
        fp.any(max=1, min=1),
        "--format", "json", "check", "advisories"
    ]
    fp.register(
        [*deny],
        occurrences = 1,
        stderr      = audit("RUSTSEC-zoo"),
        returncode  = 1
    )
    fp.register([*deny], stderr=audit())
    fp.register(
        [
            *tool,
            "cargo", "update", "--manifest-path",
            fp.any(max=1, min=1),
            "--workspace", "--config", 'resolver.incompatible-publish-age="allow"'
        ]
    )

    lifts = list(CargoPins(now=NOW, tree=tree).lifts())

    assert [lift.name for lift in lifts] == ["shakmaty", "zoo"]
    assert (
        lifts[0].held,
        lifts[0].edits,
        lifts[0].pardons,
        lifts[0].relocked
    ) == (datetime(2026, 10, 26, tzinfo=UTC), (), (), False)
    assert lifts[1].relocked
    assert (lifts[1].held, len(lifts[1].edits), lifts[1].advisories) == (
        None, 1,
        (
            Advisory(
                id      = "RUSTSEC-zoo",
                link    = "https://RUSTSEC-zoo",
                package = "zoo"
            ),
        )
    )
    assert lifts[1].pardons == (
        Pardon(
            kind  = Exemption.CARGO,
            name  = "zoo",
            path  = Path("rust/Cargo.toml"),
            value = "1.1.0"
        ),
    )


def test_a_crate_lifts_across_a_major_the_index_lists_past_cargo_update(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that a crate whose newest compatible release `cargo update
    --dry-run` reports lifts to the newest release the sparse index lists
    across a major, skipping a yanked or prerelease entry.
    """
    sample.edit(
        "rust/Cargo.toml",
        new = 'shakmaty = "0.30.2"\nzoo = "0.29.0"\n',
        old = 'shakmaty = "0.30.2"\n'
    )
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "cargo", "update", "--manifest-path",
            tree.root / "rust" / "Cargo.toml",
            "--workspace", "--dry-run", "--verbose"
        ],
        stderr = "   Unchanged zoo v0.29.0 (available: v0.29.3)\n"
    )
    fp.register(
        ["curl", "--fail", "--silent", "https://index.crates.io/3/z/zoo"],
        stdout = "".join(
            dumps(entry) + "\n"
            for entry in (
                {"pubtime": "2026-10-01T00:00:00Z", "vers": "0.29.3", "yanked": False},
                {"pubtime": "2026-10-14T00:00:00Z", "vers": "0.30.1", "yanked": False},
                {"pubtime": "2026-10-15T00:00:00Z", "vers": "0.30.2", "yanked": True},
                {
                    "pubtime" : "2026-10-16T00:00:00Z",
                    "vers"    : "0.31.0-rc.1",
                    "yanked"  : False
                }
            )
        )
    )

    [lift] = CargoPins(tree=tree).lifts()

    assert (lift.name, lift.current, lift.newest, lift.released) == (
        "zoo", "0.29.0", "0.30.1",
        datetime(2026, 10, 14, tzinfo=UTC)
    )


def test_a_package_inside_the_window_clearing_no_advisory_stays_where_it_stands(
    answered : Sample,
    fp       : FakeProcess,
    locks    : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that a newest release younger than the window that clears no
    advisory yields a lift with no edit, no upgrade, and no exemption,
    naming the instant the window ends beside the release's upload.
    """
    locks(
        lambda process: (target(process) / "uv.lock").write_text("package = []\n"),
        lambda process: (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "minijinja"\nversion = "3.0.3"\n'
            'sdist = { upload-time = "2026-10-23T08:00:00Z" }\n'
        )
    )
    fp.register(
        ["mise", "-C", tree.root, "exec", "--", "uv", "audit", fp.any()],
        occurrences = 4,
        stdout      = dumps({"vulnerabilities": []})
    )

    package, script = UvPins(now=NOW, tree=tree).lifts()

    assert (package.held, package.pardons, package.upgraded, package.edits) == (
        datetime(2026, 10, 26, 8, tzinfo=UTC),
        (),
        False,
        ()
    )
    assert (script.held, script.pardons, script.edits) == (
        datetime(2026, 10, 26, 8, tzinfo=UTC),
        (),
        ()
    )


@mark.parametrize(
    ("warm", "expected"),
    [
        param(
            "3d3c42e5aac5ba805825da76410c181273ba90b1",
            [(".github/actions/provision/action.yml", "jdx/mise-action", "v5.0.1")],
            id = "pinned-to-a-tag"
        ),
        param(
            "e" * 40,
            [
                (".github/workflows/warm.yml", "actions/checkout", "e" * 40),
                (".github/actions/provision/action.yml", "jdx/mise-action", "v5.0.1")
            ],
            id = "pinned-to-no-tag"
        )
    ]
)
def test_the_actions_lift_to_the_commit_of_their_latest_release(
    expected : list[tuple[str, str, str]],
    fp       : FakeProcess,
    sample   : Sample,
    tree     : Tree,
    warm     : str
):
    """
    Asserts that each file pinning an action to a commit other than the one
    its latest release's tag names lifts to that commit, read through the
    peeled entry of an annotated tag, named for the most specific tag naming
    the pinned commit or for the commit where no tag names it, and that a
    file pinned to the latest release's commit stays out.
    """
    checkout = "3d3c42e5aac5ba805825da76410c181273ba90b1"
    newest   = "c" * 40
    sample.edit(
        ".github/workflows/warm.yml",
        new = f"checkout@{warm}",
        old = f"checkout@{checkout}"
    )
    current_release(
        commit     = "55cc8345863c7cc4c66a329aec7e433d2d1c52a9",
        fp         = fp,
        repository = "actions/cache",
        tag        = "v5.0.0"
    )
    current_release(
        commit     = "b3ef673bd77c5426927fe8836c6185cdae04c2dd",
        fp         = fp,
        repository = "jdx/mr-boxington-action",
        tag        = "v1.0.0"
    )
    fp.register(
        ["gh", "api", "repos/actions/checkout/releases/latest"],
        stdout = dumps({"published_at": "2026-07-20T15:10:05Z", "tag_name": "v7.0.1"})
    )
    fp.register(
        ["git", "ls-remote", "--tags", "https://github.com/actions/checkout"],
        stdout = f"{checkout}\trefs/tags/v7\n{checkout}\trefs/tags/v7.0.1\n"
    )
    fp.register(
        ["gh", "api", "repos/jdx/mise-action/releases/latest"],
        stdout = dumps({"published_at": "2026-10-21T10:00:00Z", "tag_name": "v5.2.2"})
    )
    fp.register(
        ["git", "ls-remote", "--tags", "https://github.com/jdx/mise-action"],
        stdout = (
            "7a4e45a543138629540c9a1616d08632b893e492\trefs/tags/v5.0.1\n"
            f"{'d' * 40}\trefs/tags/v5.2.2\n"
            f"{newest}\trefs/tags/v5.2.2^{{}}\n"
        )
    )
    lifts = list(ActionPins(tree=tree).lifts())
    mise  = next(lift for lift in lifts if lift.name == "jdx/mise-action")

    assert [(str(lift.path), lift.name, lift.current) for lift in lifts] == expected
    assert mise.edits == (
        Edit(
            name     = "jdx/mise-action",
            path     = Path(".github/actions/provision/action.yml"),
            spelling = Spelling.REF,
            version  = newest
        ),
    )
    assert (mise.newest, mise.released) == (
        "v5.2.2",
        datetime(2026, 10, 21, 10, tzinfo=UTC)
    )


def test_a_package_inside_the_window_is_held_or_exempted_by_its_clearing_an_advisory(
    answered : Sample,
    fp       : FakeProcess,
    locks    : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that `uv lock --upgrade` runs with the window lifted to now,
    that a newest release younger than the window leaves the pin where it
    stands and names the instant the window ends, and that one clearing
    an advisory lifts carrying an exemption admitting the release and none
    uploaded after it, written into `pyproject.toml`, and into the script's
    file for a pin the script declares.
    """
    stamps = []

    def upgrade(process: FakePopen):
        """
        Notes the instant the lock lifts the window to, and writes a
        lockfile moving `minijinja` to a release uploaded in the window.
        """
        stamps.append(process.args[process.args.index("--exclude-newer") + 1])
        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "minijinja"\nversion = "3.0.3"\n'
            'sdist = { upload-time = "2026-10-23T08:00:00.500Z" }\n\n'
            '[[package]]\nname = "sample"\nsource = { editable = "." }\n'
        )

    def resolve(process: FakePopen):
        """
        Writes the lockfile of the scratch project, resolving `hatchling`
        below its pin and `setuptools` at its pinned release, spelled
        shorter.
        """
        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "hatchling"\nversion = "1.32.3"\n\n'
            '[[package]]\nname = "setuptools"\nversion = "84.0"\n'
        )

    locks(resolve, upgrade)
    audit = [
        "mise", "-C", tree.root, "exec",
        "--", "uv", "audit", "--locked",
        "--output-format", "json", "--preview-features", "audit-command,json-output"
    ]
    fp.register(
        [*audit, "--project", tree.root],
        returncode = 1,
        stdout     = dumps(
            {"vulnerabilities": [{"id": "GHSA-m", "dependency": {"name": "minijinja"}}]}
        )
    )
    fp.register(
        [*audit, "--script", fp.any(max=1, min=1)],
        stdout = dumps({"vulnerabilities": []})
    )
    fp.register(
        [
            *audit,
            "--exclude-newer", "2026-10-24T00:00:00Z", "--project",
            fp.any(max=1, min=1)
        ],
        stdout = dumps({"vulnerabilities": []})
    )
    fp.register(
        [*audit, "--project", fp.any(max=1, min=1)],
        stdout = dumps({"vulnerabilities": []})
    )

    package, script = list(UvPins(now=NOW, tree=tree).lifts())

    assert stamps == ["2026-10-24T00:00:00Z"]
    assert (package.name, package.path, package.upgraded) == (
        "minijinja",
        Path("uv.lock"),
        True
    )
    assert package.pardons == (
        Pardon(
            kind  = Exemption.UV,
            name  = "minijinja",
            path  = Path("pyproject.toml"),
            value = "2026-10-23T08:00:01Z"
        ),
    )
    assert (package.held, script.path, script.held) == (
        None,
        Path(".mise/tasks/gha/scoresheet"),
        None
    )
    assert script.pardons[0].path == Path(".mise/tasks/gha/scoresheet")


@mark.parametrize(
    ("kept", "expected"),
    [
        param((), ("GHSA-minijinja", "GHSA-scoresheet"), id="script-advisory-cleared"),
        param(("GHSA-scoresheet",), ("GHSA-minijinja",), id="script-advisory-kept")
    ]
)
def test_the_python_packages_lift_through_uv_with_the_advisories_they_clear(
    answered : Sample,
    expected : tuple[str, ...],
    fp       : FakeProcess,
    kept     : tuple[str, ...],
    locks    : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that each package `uv lock --upgrade` moves lifts by upgrading
    it, that a task script's pin of a package `uv.lock` resolves follows
    `uv.lock`, that the build requirement lifts to the release a scratch
    project depending on it resolves, and that each lift carries each
    advisory the audits of the project and its task scripts report and the
    audits of the upgraded copy and the scratch project do not.
    """

    def upgrade(process: FakePopen):
        """
        Writes the lockfile `uv lock --upgrade` would, moving `minijinja`.
        """
        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "minijinja"\nversion = "3.0.3"\n'
            'sdist = { upload-time = "2026-10-23T08:00:00Z" }\n\n'
            '[[package]]\nname = "sample"\nsource = { editable = "." }\n'
        )

    def resolve(process: FakePopen):
        """
        Asserts that the scratch project depends on each exact pin no
        lockfile resolves, and writes the lockfile resolving them.
        """
        manifest = loads((target(process) / "pyproject.toml").read_text())

        assert manifest["project"]["dependencies"] == ["hatchling", "setuptools"]
        assert manifest["project"]["requires-python"] == ">=3.14"

        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "hatchling"\nversion = "1.33.0"\n\n'
            '[[package]]\nname = "setuptools"\nversion = "84.0.0"\n'
        )

    def audited(*ids: str) -> str:
        """
        Writes the report `uv audit` prints, flagging `minijinja` under each
        of `ids`.
        """
        return dumps(
            {
                "vulnerabilities": [
                    {"id": identifier, "dependency": {"name": "minijinja"}}
                    for identifier in ids
                ]
            }
        )

    audit = [
        "mise", "-C", tree.root, "exec",
        "--", "uv", "audit", "--locked",
        "--output-format", "json", "--preview-features", "audit-command,json-output"
    ]
    locks(resolve, upgrade)
    fp.register(
        [*audit, "--project", tree.root],
        returncode = 1,
        stdout     = audited("GHSA-minijinja")
    )
    fp.register(
        [*audit, "--script", fp.any(max=1, min=1)],
        returncode = 1,
        stdout     = audited("GHSA-scoresheet")
    )
    fp.register(
        [
            *audit,
            "--exclude-newer",
            fp.any(max=1, min=1),
            "--project",
            fp.any(max=1, min=1)
        ],
        stdout = audited()
    )
    fp.register([*audit, "--project", fp.any(max=1, min=1)], stdout=audited(*kept))
    cleared = tuple(
        Advisory(
            id      = identifier,
            link    = f"https://osv.dev/vulnerability/{identifier}",
            package = "minijinja"
        )
        for identifier in expected
    )

    assert list(UvPins(tree=tree).lifts()) == [
        Lift(
            advisories = cleared,
            current    = "2.24.0",
            name       = "minijinja",
            newest     = "3.0.3",
            path       = Path("uv.lock"),
            released   = datetime(2026, 10, 23, 8, tzinfo=UTC),
            upgraded   = True
        ),
        Lift(
            current = "1.32.4",
            edits   = (
                Edit(
                    name     = "hatchling",
                    path     = Path("pyproject.toml"),
                    spelling = Spelling.REQUIREMENT,
                    version  = "1.33.0"
                ),
            ),
            name   = "hatchling",
            newest = "1.33.0",
            path   = Path("pyproject.toml")
        ),
        Lift(
            advisories = cleared,
            current    = "2.24.0",
            edits      = (
                Edit(
                    name     = "minijinja",
                    path     = Path(".mise/tasks/gha/scoresheet"),
                    spelling = Spelling.REQUIREMENT,
                    version  = "3.0.3"
                ),
            ),
            name     = "minijinja",
            newest   = "3.0.3",
            path     = Path(".mise/tasks/gha/scoresheet"),
            released = datetime(2026, 10, 23, 8, tzinfo=UTC)
        )
    ]


def test_a_pin_follows_uv_lock_only_from_a_script_and_only_where_it_resolves(
    answered : Sample,
    fp       : FakeProcess,
    locks    : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that a build constraint resolves through the scratch project
    even where `uv.lock` resolves its package, that a task script's pin of
    a package `uv.lock` resolves nowhere resolves there too, and that a task
    script's pin of a package `uv.lock` resolves follows `uv.lock`.
    """
    answered.edit(
        "pyproject.toml",
        new = '["minijinja==2.24.0", "setuptools==84.0.0"]',
        old = '["setuptools==84.0.0"]'
    )
    answered.edit(
        ".mise/tasks/gha/scoresheet",
        new = '["minijinja==2.24.0", "rich==13.0.0"]',
        old = '["minijinja==2.24.0"]'
    )

    def upgrade(process: FakePopen):
        """
        Writes the lockfile `uv lock --upgrade` would, moving `minijinja`.
        """
        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "minijinja"\nversion = "3.0.3"\n'
        )

    def resolve(process: FakePopen):
        """
        Asserts that the scratch project depends on the build's pins and on
        the script's pin `uv.lock` resolves nowhere, and writes the lockfile
        resolving each to a release of its own.
        """
        assert loads((target(process) / "pyproject.toml").read_text())["project"][
            "dependencies"
        ] == ["hatchling", "minijinja", "rich", "setuptools"]

        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "hatchling"\nversion = "1.32.4"\n\n'
            '[[package]]\nname = "minijinja"\nversion = "3.1.0"\n\n'
            '[[package]]\nname = "rich"\nversion = "14.0.0"\n\n'
            '[[package]]\nname = "setuptools"\nversion = "84.0.0"\n'
        )

    locks(resolve, upgrade)
    fp.register(
        ["mise", "-C", tree.root, "exec", "--", "uv", "audit", fp.any()],
        occurrences = 4,
        stdout      = dumps({"vulnerabilities": []})
    )

    assert [
        (str(lift.path), lift.name, lift.newest) for lift in UvPins(tree=tree).lifts()
    ] == [
        ("uv.lock", "minijinja", "3.0.3"),
        ("pyproject.toml", "minijinja", "3.1.0"),
        (".mise/tasks/gha/scoresheet", "minijinja", "3.0.3"),
        (".mise/tasks/gha/scoresheet", "rich", "14.0.0")
    ]


def test_a_scripts_build_constraint_lifts_with_the_manifests(
    answered : Sample,
    fp       : FakeProcess,
    locks    : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that a task script's build constraint resolves through the
    scratch project as the manifest's does, even where `uv.lock` resolves
    its package, so `ScriptCheck` passes once both lifts are written.
    """
    answered.edit(
        "pyproject.toml",
        new = '["minijinja==2.24.0", "setuptools==84.0.0"]',
        old = '["setuptools==84.0.0"]'
    )
    answered.edit(
        ".mise/tasks/gha/scoresheet",
        new = "dependencies = []",
        old = 'dependencies = ["minijinja==2.24.0"]'
    )
    answered.edit(
        ".mise/tasks/gha/scoresheet",
        new = (
            "# build-constraint-dependencies = "
            '["minijinja==2.24.0"]\n# exclude-newer'
        ),
        old = "# exclude-newer"
    )

    def upgrade(process: FakePopen):
        """
        Writes the lockfile `uv lock --upgrade` would, moving nothing.
        """
        (target(process) / "uv.lock").write_text("package = []\n")

    def resolve(process: FakePopen):
        """
        Writes the lockfile of the scratch project, moving `minijinja`
        alone.
        """
        (target(process) / "uv.lock").write_text(
            '[[package]]\nname = "hatchling"\nversion = "1.32.4"\n\n'
            '[[package]]\nname = "minijinja"\nversion = "3.1.0"\n\n'
            '[[package]]\nname = "setuptools"\nversion = "84.0.0"\n'
        )

    locks(resolve, upgrade)
    fp.register(
        ["mise", "-C", tree.root, "exec", "--", "uv", "audit", fp.any()],
        occurrences = 4,
        stdout      = dumps({"vulnerabilities": []})
    )
    lifts = list(UvPins(tree=tree).lifts())

    assert [(str(lift.path), lift.name, lift.newest) for lift in lifts] == [
        ("pyproject.toml", "minijinja", "3.1.0"),
        (".mise/tasks/gha/scoresheet", "minijinja", "3.1.0")
    ]

    for lift in lifts:
        lift.write(tree.root)

    answered.answer(fp)

    assert list(ScriptCheck(checkout=answered.checkout).scan()) == []


def test_a_site_lagging_nowhere_relocks_and_audits_nothing(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that where `bun outdated` reports no package and the site holds
    no override and no step passes a Wrangler version, nothing lifts and no
    copy of the site is relocked or audited.
    """
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "bun", "outdated",
            f"--cwd={tree.root / 'docs'}",
            "--minimum-release-age=259200"
        ],
        stdout = "| Package | Current | Update | Latest |\n"
    )

    assert list(BunPins(tree=tree).lifts()) == []
    assert len(fp.calls) == 1


def test_a_tool_other_than_node_lifts_past_a_major_reading_no_types(
    outdated : Callable[..., None],
    releases : Callable[..., None],
    sample   : Sample,
    tree     : Tree
):
    """
    Asserts that a tool other than `node` lifts to its newest release
    past a major where the site pins `@types/node`, reading no release of
    `@types/node`.
    """
    outdated(uv=("0.12.13", "1.0.0"))
    releases("uv", {"version": "1.0.0"})

    assert [(lift.name, lift.newest) for lift in MisePins(tree=tree).lifts()] == [
        ("uv", "1.0.0")
    ]


def test_a_tool_whose_newest_release_the_window_holds_stays_where_it_stands(
    outdated : Callable[..., None],
    releases : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that a tool `mise outdated` reports no release for, whose newest
    release the window alone holds back, lists as a held pin carrying the
    instant the window ends and no rewrite, and that a tool both calls leave
    at its release lists nothing.
    """
    released = datetime.now(UTC).replace(microsecond=0) - timedelta(days=1)
    outdated(
        unwindowed = {"node": ("26.11.1", "26.12.1"), "uv": ("0.12.13", "0.12.13")},
        uv         = ("0.12.13", "0.12.13")
    )
    releases(
        "node",
        {"created_at": released.isoformat(), "version": "26.12.1"},
        young = True
    )
    releases("uv", {"version": "0.12.13"})

    [lift] = MisePins(tree=tree).lifts()

    assert (lift.name, lift.newest, lift.held, lift.bump, lift.edits) == (
        "node", "26.12.1",
        released + timedelta(days=3),
        "",
        ()
    )


NOW = datetime(2026, 10, 24, tzinfo=UTC)


def test_an_action_in_a_repository_folder_reads_that_repository(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that an action a step names by a folder inside its repository
    lifts to the commit the latest release of that repository names, the
    rewrite finding the pin beside the action's full name.
    """
    (sample.root / ".github" / "workflows" / "scan.yml").write_text(
        "jobs:\n  scan:\n    runs-on: ubuntu-26.04\n    steps:\n"
        "      - name: Scan\n"
        f"        uses: github/codeql-action/init@{'1' * 40}\n"
        "name: Scan\non:\n  push:\n"
    )
    pinned = {
        "actions/cache"           : (
            "v5.0.0", "55cc8345863c7cc4c66a329aec7e433d2d1c52a9"
        ),
        "actions/checkout"        : (
            "v7.0.1", "3d3c42e5aac5ba805825da76410c181273ba90b1"
        ),
        "github/codeql-action"    : ("v4.1.0", "2" * 40),
        "jdx/mise-action"         : (
            "v5.0.1", "7a4e45a543138629540c9a1616d08632b893e492"
        ),
        "jdx/mr-boxington-action" : (
            "v1.0.0", "b3ef673bd77c5426927fe8836c6185cdae04c2dd"
        )
    }

    for repository, (tag, commit) in pinned.items():
        current_release(
            commit     = commit,
            fp         = fp,
            repository = repository,
            tag        = tag
        )

    assert [
        (str(lift.path), lift.name, lift.current, lift.newest, lift.edits)
        for lift in ActionPins(tree=tree).lifts()
    ] == [
        (
            ".github/workflows/scan.yml", "github/codeql-action/init",
            "1" * 40,
            "v4.1.0",
            (
                Edit(
                    name     = "github/codeql-action/init",
                    path     = Path(".github/workflows/scan.yml"),
                    spelling = Spelling.REF,
                    version  = "2" * 40
                ),
            )
        )
    ]


def test_an_npm_package_the_window_holds_back_is_held_or_exempted(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that a latest release `bun outdated` marks with `*`, which the
    window holds back, reads the true latest from `bun info`, and that a
    release younger than the window stays where it stands unless it clears
    an advisory, which lifts carrying an exemption naming that version in
    the lift's `--minimum-release-age-excludes` argument, which no file
    holds.
    """
    (tree.root / "docs" / "bun.lock").write_text("{}")
    tool = ["mise", "-C", tree.root, "exec", "--", "bun"]
    docs = f"--cwd={tree.root / 'docs'}"
    fp.register(
        [*tool, "outdated", docs, "--minimum-release-age=259200"],
        stdout = (
            "| Package                   | Current | Update | Latest  |\n"
            "|---------------------------|---------|--------|---------|\n"
            "| @vitest/coverage-v8 (dev) | 5.0.5   | 5.0.5  | 5.0.9 * |\n"
            "| vitest (dev)              | 5.0.5   | 5.0.5  | 5.0.9 * |\n"
        )
    )

    for name in ("@vitest/coverage-v8", "vitest"):
        fp.register(
            [*tool, "info", docs, name, "version", "--json"],
            stdout = dumps("5.1.0")
        )
        fp.register(
            [*tool, "info", docs, name, "time", "--json"],
            stdout = dumps({"5.1.0": "2026-10-23T00:00:00Z"})
        )

    fp.register(
        [
            *tool,
            "install",
            fp.any(max=1, min=1),
            "--minimum-release-age=0", "--lockfile-only"
        ]
    )
    fp.register(
        [*tool, "audit", docs, "--json"],
        returncode = 1,
        stdout = dumps({"vitest": [{"url": "https://github.com/advisories/GHSA-v"}]})
    )
    fp.register([*tool, "audit", fp.any(max=1, min=1), "--json"], stdout="{}")

    held, pardoned = BunPins(now=NOW, tree=tree).lifts()

    assert (held.name, held.newest, held.held, held.edits, held.pardons) == (
        "@vitest/coverage-v8", "5.1.0",
        datetime(2026, 10, 26, tzinfo=UTC),
        (),
        ()
    )
    assert (pardoned.name, pardoned.held, len(pardoned.edits)) == ("vitest", None, 1)
    assert pardoned.pardons == (
        Pardon(
            kind  = Exemption.BUN,
            name  = "vitest",
            path  = Path("docs/package.json"),
            value = "5.1.0"
        ),
    )


def test_chrome_lifts_the_archive_and_its_digest_together(fp: FakeProcess, tree: Tree):
    """
    Checks a patch release, a stale listing, and a malformed response.
    """
    action = tree.root / ".github/actions/provision/action.yml"
    action.write_text("CHROME_REVISION: '159.0.1.9'\nCHROME_SHA256: 'old'\n")
    pins = ChromePins(tree=tree)

    def download(process: FakePopen):
        """
        Writes the archive where curl would have saved it.
        """
        Path(process.args[-2]).write_bytes(b"archive")

    for version in ("159.0.1.10", "159.0.1.9", "invalid"):
        fp.register(
            [
                "curl",
                "--fail",
                "--silent",
                "https://googlechromelabs.github.io/chrome-for-testing/"
                "LATEST_RELEASE_STABLE"
            ],
            stdout = version
        )

    fp.register(
        [
            "curl", "--fail", "--location", "--silent", "--output",
            fp.any(),
            "https://storage.googleapis.com/chrome-for-testing-public/159.0.1.10/"
            "linux64/chrome-headless-shell-linux64.zip"
        ],
        callback = download
    )

    [lift] = pins.lifts()
    lift.write(tree.root)

    assert lift.name == "chrome"
    assert action.read_text() == (
        "CHROME_REVISION: '159.0.1.10'\n"
        f"CHROME_SHA256: '{sha256(b'archive').hexdigest()}'\n"
    )
    assert list(pins.lifts()) == []

    with raises(ValueError, match="Invalid Chrome"):
        list(pins.lifts())

    action.write_text("")
    assert list(pins.lifts()) == []


def test_hk_lifts_without_rewriting_built_in_pkl_imports(
    outdated : Callable[..., None],
    releases : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that lifting `hk` bumps the tool pin alone without rewriting
    `hk.pkl`, since `hk` v2 resolves `hk:/Config.pkl` and `hk:/Builtins.pkl`
    from the installed binary.
    """
    config = tree.root / "hk.pkl"
    text   = 'amends "hk:/Config.pkl"\nimport "hk:/Builtins.pkl"'
    config.write_text(text)
    outdated(hk=("2.18.0", "2.19.0"))
    releases("hk", {"version": "2.19.0"})

    [lift] = MisePins(tree=tree).lifts()
    lift.write(tree.root)

    assert lift.bump == "hk@2.19.0"
    assert lift.edits == ()
    assert config.read_text() == text


def test_node_inside_the_major_of_the_newest_types_waits_out_the_window(
    fp       : FakeProcess,
    outdated : Callable[..., None],
    releases : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that a release of `node` inside the major the newest
    `@types/node` carries, dated inside the window, lifts held with no
    edits, so its `bump` never reaches `mise lock`.
    """
    outdated(node=("26.11.1", "28.1.0"))
    pins = MisePins(tree=tree)
    releases(
        "node",
        {"version": "26.11.1"},
        {
            "created_at" : (pins.now - timedelta(days=1)).isoformat(),
            "version"    : "27.2.0"
        },
        {"created_at": "2026-10-21T00:00:00Z", "version": "28.1.0"}
    )
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "bun", "info",
            f"--cwd={tree.root / 'docs'}",
            "@types/node", "version", "--json"
        ],
        stdout = dumps("27.0.3")
    )

    (lift,) = pins.lifts()

    assert lift.newest == "27.2.0"
    assert lift.held == lift.released + timedelta(days=3)
    assert not lift.edits


def test_node_lifts_to_its_newest_release_where_the_site_pins_no_types(
    outdated : Callable[..., None],
    releases : Callable[..., None],
    sample   : Sample,
    tree     : Tree
):
    """
    Asserts that `node` lifts to its newest release, past any major, where
    the site pins no `@types/node`, reading no release of `@types/node`.
    """
    sample.edit("docs/package.json", new="", old='"@types/node"         : "26.6.5",')
    crossing(outdated, releases)

    assert [(lift.name, lift.newest) for lift in MisePins(tree=tree).lifts()] == [
        ("node", "28.1.0")
    ]


def test_the_crates_lift_to_the_newest_release_cargo_update_reports(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that each crate the crate's `Cargo.toml` requires lifts to
    the newest release `cargo update --dry-run` reports as available, its
    requirement rewritten in place and the lift marked for `cargo update`
    to relock, whereas `wasm-bindgen` takes no lift, since it lifts with the
    command line `.mise/config.toml` pins.
    """
    sample.edit(
        "rust/Cargo.toml",
        new = 'shakmaty = "0.30.2"\nwasm-bindgen = { version = "=0.2.130" }\n',
        old = 'shakmaty = "0.30.2"\n'
    )
    fp.register(
        [
            "mise", "-C", tree.root, "exec", "--", "cargo", "update", "--manifest-path",
            tree.root / "rust" / "Cargo.toml",
            "--workspace", "--dry-run", "--verbose"
        ],
        stderr =
            "   Unchanged shakmaty v0.30.2 (available: v0.31.0)\n"
            "   Unchanged wasm-bindgen v0.2.130 (available: v0.2.131)\n"
    )
    fp.register(
        ["curl", "--fail", "--silent", "https://index.crates.io/sh/ak/shakmaty"],
        stdout =
            dumps({"pubtime": "2026-10-20T00:00:00Z", "vers": "0.30.2"}) + "\n"
            + dumps({"pubtime": "2026-10-21T00:00:00Z", "vers": "0.31.0"}) + "\n"
    )

    [lift] = CargoPins(tree=tree).lifts()
    lift.write(tree.root)

    assert (lift.name, lift.current, lift.newest, lift.released, lift.relocked) == (
        "shakmaty", "0.30.2", "0.31.0",
        datetime(2026, 10, 21, tzinfo=UTC),
        True
    )
    assert 'shakmaty = "0.31.0"' in (tree.root / "rust" / "Cargo.toml").read_text()


def test_the_npm_packages_lift_through_bun_with_the_advisories_they_clear(
    fp     : FakeProcess,
    sample : Sample,
    tree   : Tree
):
    """
    Asserts that each package of the site's manifest `bun outdated` reports
    lifts to its latest release and each override to the release `bun info`
    tags latest, dated by `bun info`, that a Wrangler version a step passes
    lifts the same way, and that each of the site's lifts carries the
    advisory `bun audit` reports against the site's lockfile and not against
    a copy relocked on the newest releases.
    """
    sample.edit(
        "docs/package.json",
        new = '"overrides": {"fflate": "0.7.5"},\n    "private"',
        old = '"private"'
    )
    (sample.root / "docs" / "bun.lock").write_text("{}")
    (sample.root / ".github" / "workflows" / "deploy.yml").write_text(
        "jobs:\n  deploy:\n    runs-on: ubuntu-26.04\n    steps:\n"
        "      - name: Deploy\n"
        f"        uses: cloudflare/wrangler-action@{'a' * 40}\n"
        "        with:\n          wranglerVersion: 4.149.0\n"
        "name: Deploy\non:\n  push:\n"
    )
    tool = ["mise", "-C", tree.root, "exec", "--", "bun"]

    def relock(process: FakePopen):
        """
        Asserts that the copy of the site's manifest carries each lift of
        the site before it is relocked.
        """
        copied = from_json(
            (Path(process.args[-3].removeprefix("--cwd=")) / "package.json").read_text()
        )

        assert copied["devDependencies"]["vitest"] == "5.1.0"
        assert copied["overrides"] == {"fflate": "0.8.3"}

    fp.register(
        [
            *tool,
            "outdated",
            f"--cwd={tree.root / 'docs'}",
            "--minimum-release-age=259200"
        ],
        stdout = (
            "| Package                   | Current | Update | Latest |\n"
            "|---------------------------|---------|--------|--------|\n"
            "| @vitest/coverage-v8 (dev) | 5.0.5   | 5.0.5  | 5.1.0  |\n"
            "|---------------------------|---------|--------|--------|\n"
            "| vitest (dev)              | 5.0.5   | 5.0.5  | 5.1.0  |\n"
        )
    )

    for name, version in {"fflate": "0.8.3", "wrangler": "4.152.0"}.items():
        fp.register(
            [*tool, "info", f"--cwd={tree.root / 'docs'}", name, "version", "--json"],
            stdout = dumps(version)
        )

    for name, version in {
        "@vitest/coverage-v8" : "5.1.0",
        "fflate"              : "0.8.3",
        "vitest"              : "5.1.0",
        "wrangler"            : "4.152.0"
    }.items():
        fp.register(
            [*tool, "info", f"--cwd={tree.root / 'docs'}", name, "time", "--json"],
            stdout = dumps(
                {"created": "2020-01-01T00:00:00Z", version: "2026-10-20T00:00:00Z"}
            )
        )

    fp.register(
        [
            *tool,
            "install",
            fp.any(max=1, min=1),
            "--minimum-release-age=0", "--lockfile-only"
        ],
        callback = relock
    )
    fp.register(
        [*tool, "audit", f"--cwd={tree.root / 'docs'}", "--json"],
        returncode = 1,
        stdout = dumps({"fflate": [{"url": "https://github.com/advisories/GHSA-f"}]})
    )
    fp.register([*tool, "audit", fp.any(max=1, min=1), "--json"], stdout="{}")
    lifts = list(BunPins(tree=tree).lifts())

    assert [
        (str(lift.path), lift.name, lift.current, lift.newest, lift.advisories)
        for lift in lifts
    ] == [
        ("docs/package.json", "@vitest/coverage-v8", "5.0.5", "5.1.0", ()),
        ("docs/package.json", "vitest", "5.0.5", "5.1.0", ()),
        (
            "docs/package.json", "fflate", "0.7.5", "0.8.3",
            (
                Advisory(
                    id      = "GHSA-f",
                    link    = "https://github.com/advisories/GHSA-f",
                    package = "fflate"
                ),
            )
        ),
        (".github/workflows/deploy.yml", "wrangler", "4.149.0", "4.152.0", ())
    ]
    assert {lift.released for lift in lifts} == {datetime(2026, 10, 20, tzinfo=UTC)}

    for lift in lifts:
        lift.write(tree.root)

    assert sample.checkout.site.packages == {
        "@types/node"         : "26.6.5",
        "@vitest/coverage-v8" : "5.1.0",
        "vitest"              : "5.1.0"
    }
    assert "wranglerVersion: 4.152.0" in (
        tree.root / ".github" / "workflows" / "deploy.yml"
    ).read_text()


def test_the_tools_lagging_their_newest_release_lift_with_every_restatement(
    answered : Sample,
    fp       : FakeProcess,
    outdated : Callable[..., None],
    releases : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that each tool `mise outdated` reports against the checkout's
    config lifts through `mise lock` to its newest release, dated by `mise
    ls-remote`, carrying the rewrites of the Python minor and the uv version
    the manifest and the task scripts restate, so the audit's pin and script
    checks pass once they are written beside the pins `mise lock` writes,
    that a tool nothing restates carries no rewrite, and that a tool another
    config requests stays out.
    """
    outdated(
        elsewhere = ("pnpm",),
        node      = ("26.11.1", "26.12.1"),
        pnpm      = ("10.0.0", "11.0.0"),
        python    = ("3.14.6", "3.15.1"),
        uv        = ("0.12.13", "0.13.5")
    )
    releases(
        "python",
        {"created_at": "2026-10-07T00:00:00Z", "version": "3.15.0"},
        {"created_at": "2026-10-21T00:00:00Z", "version": "3.15.1"}
    )
    releases("node", {"version": "26.12.1"})
    releases("uv", {"version": "0.13.5"})
    lifts = list(MisePins(tree=tree).lifts())

    assert [
        (lift.name, lift.current, lift.newest, lift.released) for lift in lifts
    ] == [
        ("node", "26.11.1", "26.12.1", None),
        ("python", "3.14.6", "3.15.1", datetime(2026, 10, 21, tzinfo=UTC)),
        ("uv", "0.12.13", "0.13.5", None)
    ]
    assert [lift.bump for lift in lifts] == [
        "node@26.12.1", "python@3.15.1", "uv@0.13.5"
    ]
    assert lifts[0].edits == ()

    for lift in lifts:
        lift.write(tree.root)

    for name, old, new in (
        ("node", "26.11.1", "26.12.1"),
        ("python", "3.14.6", "3.15.1"),
        ("uv", "0.12.13", "0.13.5")
    ):
        answered.edit(
            ".mise/config.toml",
            new = f'{name:<6} = "{new}"',
            old = f'{name:<6} = "{old}"'
        )

    answered.answer(fp)
    checkout = answered.checkout

    assert (checkout.mise.python, checkout.mise.uv) == ("3.15.1", "0.13.5")
    assert [
        *PinCheck(checkout=checkout).scan(),
        *ScriptCheck(checkout=checkout).scan()
    ] == []


def test_wasm_bindgen_lifts_with_the_requirement_the_crate_restates(
    outdated : Callable[..., None],
    releases : Callable[..., None],
    sample   : Sample,
    tree     : Tree
):
    """
    Asserts that lifting the `wasm-bindgen` command line `.mise/config.toml`
    pins rewrites the exact requirement the crate's `Cargo.toml` holds the
    library to, so `PinCheck` passes on the lifted tree.
    """
    sample.edit(
        ".mise/config.toml",
        new = 'node   = "26.11.1"\n"github:wasm-bindgen/wasm-bindgen" = "0.2.130"\n',
        old = 'node   = "26.11.1"\n'
    )
    sample.edit(
        "rust/Cargo.toml",
        new = 'wasm-bindgen = { version = "=0.2.130" }\n',
        old = 'shakmaty = "0.30.2"\n'
    )
    outdated(**{"github:wasm-bindgen/wasm-bindgen": ("0.2.130", "0.2.131")})
    releases("github:wasm-bindgen/wasm-bindgen", {"version": "0.2.131"})

    [lift] = MisePins(tree=tree).lifts()
    lift.write(tree.root)
    sample.edit(
        ".mise/config.toml",
        new = '"github:wasm-bindgen/wasm-bindgen" = "0.2.131"',
        old = '"github:wasm-bindgen/wasm-bindgen" = "0.2.130"'
    )

    assert list(PinCheck(checkout=sample.checkout).scan()) == []
    assert 'version = "=0.2.131"' in (tree.root / "rust" / "Cargo.toml").read_text()


@mark.parametrize(
    ("current", "newest", "expected"),
    [
        ("1.2", "1.2.0", False),
        ("1.2", "1.2rc1", False),
        ("1.1", "1.2rc1", True),
        ("1.2rc1", "1.2", True),
        ("1.2.0.1", "1.2.0.2", True)
    ]
)
def test_mise_only_lifts_python_to_a_newer_release(
    answered : Sample,
    current  : str,
    expected : bool,
    newest   : str,
    outdated : Callable[..., None],
    releases : Callable[..., None],
    tree     : Tree
):
    """
    Asserts that the Python pin lifts only to a release newer than it.
    """
    outdated(python=(current, newest))
    releases("python", {"version": newest})
    lifts = list(MisePins(tree=tree).lifts())
    assert bool(lifts) is expected
    for lift in lifts:
        assert {edit.version for edit in lift.edits} == {"1.2"}
