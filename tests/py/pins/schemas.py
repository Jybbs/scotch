"""
Pins what each record in `scotch.pins.schemas` decides, meaning the text an
`Edit` rewrites in each spelling, whether a `Lift` is major under the caret
rule, the advisories it carries and the row it writes, the lift an `Exact`
pin builds, the table a `Report` prints, and the advisory each audit's own
record reads as.
"""

from datetime         import UTC, date, datetime, timedelta
from pathlib          import Path
from pytest           import MonkeyPatch, mark, param, raises
from re               import finditer
from syrupy.assertion import SnapshotAssertion
from tomllib          import loads

from scotch.pins.schemas import (
    Advisory,
    Bulletin,
    Edit,
    Exact,
    Exemption,
    Lift,
    Pardon,
    Report,
    Spelling,
    UvAdvisory,
    numbers as tag_numbers,
    release
)
from scotch.repo.schemas import Package


def lift(name: str, current: str = "1.0.0", newest: str = "1.1.0", **fields) -> Lift:
    """
    Builds the lift of the pin `name` declared in `pyproject.toml`, taking
    every other field from `fields`.
    """
    return Lift(
        **{"path": Path("pyproject.toml"), **fields},
        current = current,
        name    = name,
        newest  = newest
    )


@mark.parametrize("spelling", Spelling, ids=str)
def test_an_edit_rewrites_each_version_its_spelling_finds_beside_its_name(
    spelling : Spelling,
    tmp_path : Path
):
    """
    Asserts that an edit replaces the version each place the file spells it
    beside the edit's name, a TOML assignment inside PEP 723's comment block
    included, keeping the operator a specifier opens on and every other byte
    of the file, and leaves a version spelled beside a longer name that ends
    on the same one as it stood.
    """
    name, version, before, after = {
        Spelling.ASSIGNMENT: (
            "requires-python", "3.15",
            'name = "pins"\nrequires-python = ">=3.14"\n# requires-python = ">=3.14"\n',
            'name = "pins"\nrequires-python = ">=3.15"\n# requires-python = ">=3.15"\n'
        ),

        Spelling.INPUT: (
            "wranglerVersion", "4.152.0",
            "        with:\n          wranglerVersion: 4.149.0\n          name: x\n",
            "        with:\n          wranglerVersion: 4.152.0\n          name: x\n"
        ),

        Spelling.MEMBER: (
            "vitest", "5.1.0",
            '{"@vitest/coverage-v8": "5.0.5", "vitest" : "5.0.5"}',
            '{"@vitest/coverage-v8": "5.0.5", "vitest" : "5.1.0"}'
        ),

        Spelling.PACKAGE: (
            "hk", "2.0.0",
            "package://github.com/jdx/hk/releases/download/v1.2.3/hk@1.2.3#/Config.pkl",
            "package://github.com/jdx/hk/releases/download/v2.0.0/hk@2.0.0#/Config.pkl"
        ),

        Spelling.REF: (
            "actions/checkout",
            "b" * 40,
            f"uses: actions/checkout@{'a' * 40}\nuses: my/actions/checkout@{'a' * 40}",
            f"uses: actions/checkout@{'b' * 40}\nuses: my/actions/checkout@{'a' * 40}"
        ),

        Spelling.REQUIREMENT: (
            "pluggy", "1.7.0",
            'requires = ["pluggy==1.6.0-rc1", "not-pluggy==1.6.0"]\n',
            'requires = ["pluggy==1.7.0", "not-pluggy==1.6.0"]\n'
        )
    }[spelling]
    (tmp_path / "file").write_text(before)

    Edit(
        name     = name,
        path     = Path("file"),
        spelling = spelling,
        version  = version
    ).apply(
        tmp_path
    )

    assert (tmp_path / "file").read_text() == after


def test_a_bulletin_reads_as_the_advisory_its_address_names():
    """
    Asserts that an advisory `bun audit` reports takes the identifier its
    address closes on, the address itself, and the package it was listed
    under.
    """
    url = "https://github.com/advisories/GHSA-xvch-5gv4-984h"

    assert Bulletin(url=url).advisory("minimist") == Advisory(
        id      = "GHSA-xvch-5gv4-984h",
        link    = url,
        package = "minimist"
    )


def test_a_held_pin_leaves_the_pin_coupled_with_it_out_of_what_a_report_writes():
    """
    Asserts that `writable` leaves out `node` where the window holds
    `@types/node`, since the two pins have to move together.
    """
    report = Report(
        lifts = (
            lift("@types/node", held=datetime(2026, 10, 25, tzinfo=UTC)),
            lift("node"),
            lift("free")
        )
    )

    assert [lift.name for lift in report.writable] == ["free"]


@mark.parametrize(
    ("current", "newest", "major"),
    [
        param("0.33.1", "0.34.0", True, id="minor-under-a-zero-major"),
        param("0.33.1", "0.33.2", False, id="patch-under-a-zero-major"),
        param("0.0.3", "0.0.4", True, id="patch-under-zero-major-and-minor"),
        param("2026.7.0", "2026.9.0", False, id="calendar-minor"),
        param("1.44.2", "2.0.0", True, id="major"),
        param("3.14.6", "3.15.1", False, id="minor"),
        param("lychee-v0.24.2", "lychee-v0.25.0", True, id="tag-with-a-prefix"),
        param("v7.0.1", "v7.0.2", False, id="tag-patch"),
        param("3d3c42e5aac5ba805825da76410c181273ba90b1", "v8.0.0", False, id="commit"),
        param("latest", "8.0.0", False, id="no-number")
    ]
)
def test_a_lift_is_major_where_it_moves_the_leftmost_nonzero_part(
    current : str,
    major   : bool,
    newest  : str
):
    """
    Asserts that a lift is major exactly where the newest release leaves
    the range Cargo's caret requirement on the current version allows, from
    both sides of each threshold, and never where either version carries no
    release numbers.
    """
    assert lift("pin", current, newest).major is major


@mark.parametrize(
    ("version", "numbers"),
    [
        param("2026.9.21.13", (2026, 9, 21), id="four-parts"),
        param("v5.0.1", (5, 0, 1), id="v-prefix"),
        param("lychee-v0.24.2", (0, 24, 2), id="named-tag"),
        param("3.16.0a1", (3, 16, 0), id="prerelease"),
        param("v7", (7,), id="major-tag"),
        param("20261023", (20261023,), id="calendar-without-dots"),
        param("7a4e45a543138629540c9a1616d08632b893e492", (), id="commit"),
        param("main", (), id="branch")
    ]
)
def test_a_tag_names_the_first_run_of_dotted_numbers(
    numbers : tuple[int, ...],
    version : str
):
    """
    Asserts that a version reads as at most three numbers from its first run
    of dotted numbers, and that a commit or a name carrying no number reads
    as the empty tuple standing for no release.
    """
    assert tag_numbers(version) == numbers


def test_a_held_release_lifts_through_an_exemption_clearing_an_advisory():
    """
    Asserts that a lift whose newest release is younger than the window and
    clears an advisory keeps its edits and takes the exemptions it is given,
    naming no instant the window ends.
    """
    pardon = Pardon(
        kind  = Exemption.BUN,
        name  = "polars",
        path  = Path("docs/package.json"),
        value = "1.5.0"
    )
    lifted = lift(
        advisories = (Advisory(id="GHSA-x", link="https://x", package="polars"),),
        name       = "polars",
        released   = datetime(2026, 10, 22, tzinfo=UTC)
    ).holding(datetime(2026, 10, 24, tzinfo=UTC), (pardon,), timedelta(days=3))

    assert (lifted.pardons, lifted.held) == ((pardon,), None)


def test_a_lift_carries_the_advisories_concerning_its_package_in_order():
    """
    Asserts that a lift keeps each advisory naming its package, ordered by
    identifier, and leaves out every advisory naming another.
    """
    advisories = [
        Advisory(id="GHSA-b", link="https://b", package="polars"),
        Advisory(id="GHSA-c", link="https://c", package="pydantic"),
        Advisory(id="GHSA-a", link="https://a", package="polars")
    ]

    assert [
        advisory.id for advisory in lift("polars").clearing(advisories).advisories
    ] == ["GHSA-a", "GHSA-b"]


@mark.parametrize(
    ("hold", "left"),
    [
        param("@types/node", ("@vitest/coverage-v8", "vitest", "pluggy"), id="types"),
        param("node", ("@vitest/coverage-v8", "vitest", "pluggy"), id="node"),
        param("vitest", ("node", "@types/node", "pluggy"), id="vitest"),
        param("@vitest/coverage-v8", ("node", "@types/node", "pluggy"), id="coverage")
    ]
)
def test_a_hold_naming_one_pin_of_a_coupled_pair_holds_both(
    hold : str,
    left : tuple[str, ...]
):
    """
    Asserts that holding either pin of a pair `NodeTypesCheck` or
    `VitestCheck` holds together leaves out the lifts of both, and that the
    report lists one name for each such pair, so a failing trial tries the
    pair once.
    """
    report = Report(
        lifts = (
            lift(
                current = "26.11.1",
                name    = "node",
                newest  = "27.0.0",
                path    = Path(".mise/config.toml")
            ),
            lift(
                current = "26.6.5",
                name    = "@types/node",
                newest  = "27.0.1",
                path    = Path("docs/package.json")
            ),
            lift(
                current = "5.0.5",
                name    = "@vitest/coverage-v8",
                newest  = "6.0.0",
                path    = Path("docs/package.json")
            ),
            lift(
                current = "5.0.5",
                name    = "vitest",
                newest  = "6.0.0",
                path    = Path("docs/package.json")
            ),
            lift("pluggy", "1.6.0", "1.7.0")
        )
    )

    assert report.leads == ("node", "@vitest/coverage-v8", "pluggy")
    assert tuple(held.name for held in report.without({hold}).rows) == left


def test_a_lift_counts_its_age_in_days_up_to_today():
    """
    Asserts that a dated lift counts the whole days from the newest
    release's date to the day given, and that an undated one counts none.
    """
    dated = lift("pin", released=datetime(2026, 10, 1, 23, 30, tzinfo=UTC))

    assert dated.age(date(2026, 10, 23)) == 22
    assert lift("pin").age(date(2026, 10, 23)) is None


def test_a_package_settles_the_second_after_its_last_upload():
    """
    Asserts that the instant a package settles at is the second after the
    latest upload of any file it records, rounded up from the fraction, and
    that a package recording no upload settles at none.
    """
    package = Package.model_validate(
        {
            "name"    : "polars",
            "version" : "1.5.0",
            "sdist"   : {"upload-time": "2026-10-22T09:00:00.250Z"},
            "wheels"  : [{"upload-time": "2026-10-22T09:00:03.900Z"}]
        }
    )

    assert package.settled == datetime(2026, 10, 22, 9, 0, 4, tzinfo=UTC)
    assert Package(name="polars").settled is None


def test_a_release_the_window_holds_leaves_the_pin_where_it_stands():
    """
    Asserts that a lift whose newest release is younger than the window and
    clears no advisory loses its edits and its upgrade and names the instant
    the window ends, whereas a release the window has passed leaves the lift
    as it stands.
    """
    edit = Edit(
        name     = "polars",
        path     = Path("pyproject.toml"),
        spelling = Spelling.REQUIREMENT,
        version  = "1.5.0"
    )
    window = timedelta(days=3)
    young  = lift(
        edits    = (edit,),
        name     = "polars",
        released = datetime(2026, 10, 22, tzinfo=UTC),
        upgraded = True
    )

    held = young.holding(datetime(2026, 10, 24, tzinfo=UTC), (), window)

    assert (held.edits, held.held, held.upgraded) == (
        (),
        datetime(2026, 10, 25, tzinfo=UTC),
        False
    )
    assert young.holding(datetime(2026, 10, 25, tzinfo=UTC), (), window) == young
    assert lift("polars").holding(datetime(2026, 10, 24, tzinfo=UTC), (), window) == (
        lift("polars")
    )


def test_a_report_leaves_each_held_pin_out_of_what_it_writes_and_tries():
    """
    Asserts that `writable` and `leads` list no pin the window holds where
    it stands, while `rows` and the table list it.
    """
    report = Report(
        lifts = (
            lift("held", held=datetime(2026, 10, 25, tzinfo=UTC)),
            lift("free")
        )
    )

    assert [lift.name for lift in report.rows] == ["free", "held"]
    assert [lift.name for lift in report.writable] == ["free"]
    assert report.leads == ("free",)


@mark.parametrize(
    ("link", "expected"),
    [
        param(
            "https://nvd.nist.gov/vuln/detail/CVE-2026-45409",
            "https://nvd.nist.gov/vuln/detail/CVE-2026-45409",
            id = "given"
        ),
        param(None, "https://osv.dev/vulnerability/PYSEC-2026-215", id="missing")
    ]
)
def test_an_advisory_from_uv_links_to_its_address_or_to_osv(
    expected : str,
    link     : str | None
):
    """
    Asserts that an advisory `uv audit` reports links to the address the
    audit gives and to OSV's page for its identifier where it gives none.
    """
    advisory = UvAdvisory.model_validate(
        {"id": "PYSEC-2026-215", "link": link, "dependency": {"name": "idna"}}
    ).advisory

    assert advisory == Advisory(id="PYSEC-2026-215", link=expected, package="idna")
    assert advisory.cell == f"[PYSEC-2026-215]({expected})"


def test_a_report_names_its_pins_and_holds_every_lift_of_a_held_name():
    """
    Asserts that a report names each pin once, lists each lift's name once
    in the table's order, and leaves out every lift of a name it is told to
    hold, whichever file declares it.
    """
    report = Report(
        lifts = (
            lift(
                current = "2.24.0",
                name    = "minijinja",
                newest  = "3.0.3",
                path    = Path("uv.lock")
            ),
            lift(
                current = "2.24.0",
                name    = "minijinja",
                newest  = "3.0.3",
                path    = Path(".mise/tasks/gha/scoresheet.py")
            ),
            lift(
                current = "1.44.2",
                name    = "polars",
                newest  = "2.0.0",
                path    = Path("uv.lock")
            ),
            lift("pluggy", "1.6.0", "1.7.0")
        )
    )

    assert report.names == {"minijinja", "pluggy", "polars"}
    assert report.leads == ("minijinja", "pluggy", "polars")
    assert [
        (str(held.path), held.name) for held in report.without({"minijinja"}).rows
    ] == [("pyproject.toml", "pluggy"), ("uv.lock", "polars")]


@mark.parametrize(
    ("spelling", "version"),
    [
        param(spelling, version, id=f"{spelling}-{label}")
        for spelling in Spelling
        for label, version in (
            {
                "letters" : "f" * 40,
                "mixed"   : "0123456789abcdef" * 2 + "01234567",
                "zeros"   : "0" * 40
            }
            if spelling is Spelling.REF
            else {
                "four-parts"  : "9999.0.10.9999",
                "one-part"    : "7",
                "three-parts" : "3.14.7"
            }
        ).items()
    ]
)
def test_an_edit_reads_back_as_the_version_it_writes(
    spelling : Spelling,
    tmp_path : Path,
    version  : str
):
    """
    Asserts that, for a version of each shape a spelling's pattern holds,
    the pattern finds in the rewritten file the version the edit wrote and
    nothing else, so writing a lift and reading it back round-trips.
    """
    name, text = {
        Spelling.ASSIGNMENT  : ("python", 'python = "3.14.6"\n'),
        Spelling.INPUT       : ("wranglerVersion", "  wranglerVersion: 4.149.0\n"),
        Spelling.MEMBER      : ("vitest", '{"vitest": "5.0.5"}'),
        Spelling.PACKAGE     : ("hk", "/hk@1.2.3#/Builtins.pkl"),
        Spelling.REF         : (
            "actions/checkout",
            f"uses: actions/checkout@{'a' * 40}\n"
        ),
        Spelling.REQUIREMENT : ("pluggy", '["pluggy==1.6.0"]')
    }[spelling]
    (tmp_path / "file").write_text(text)
    Edit(
        name     = name,
        path     = Path("file"),
        spelling = spelling,
        version  = version
    ).apply(tmp_path)

    assert [
        found["version"]
        for found in finditer(spelling.pattern(name), (tmp_path / "file").read_text())
    ] == [version]


@mark.parametrize(
    ("name", "before", "after"),
    [
        param(
            "github:wasm-bindgen/wasm-bindgen",
            '"github:wasm-bindgen/wasm-bindgen" = "0.2.130"\n',
            '"github:wasm-bindgen/wasm-bindgen" = "0.2.131"\n',
            id = "quoted-key"
        ),
        param(
            "rust",
            'rust = { components = "clippy", version = "0.2.130" }\n',
            'rust = { components = "clippy", version = "0.2.131" }\n',
            id = "inline-table"
        ),
        param(
            "wasm-bindgen",
            'wasm-bindgen = { optional = true, version = "=0.2.130" }\n',
            'wasm-bindgen = { optional = true, version = "=0.2.131" }\n',
            id = "exact-requirement"
        ),
        param(
            "target-version",
            'target-version = "0.2.131"\n',
            'target-version = "0.2.131"\n',
            id = "version-already-held"
        )
    ]
)
def test_an_assignment_reaches_a_quoted_key_and_an_inline_table(
    after    : str,
    before   : str,
    name     : str,
    tmp_path : Path
):
    """
    Asserts that a TOML assignment finds the version beside a quoted key and
    the `version` of an inline table, keeping the operator an exact Cargo
    requirement opens on, and that writing the version the file already
    pins, as the restatement of a minor a patch lift leaves in place does,
    raises nothing and leaves the file's bytes as they stood.
    """
    (tmp_path / "config.toml").write_text(before)

    Edit(
        name     = name,
        path     = Path("config.toml"),
        spelling = Spelling.ASSIGNMENT,
        version  = "0.2.131"
    ).apply(tmp_path)

    assert (tmp_path / "config.toml").read_text() == after


def test_an_edit_raises_where_the_file_spells_no_version_beside_its_name(
    tmp_path: Path
):
    """
    Asserts that an edit finding no version beside its name raises
    `ValueError` naming the file and the name, rather than writing nothing
    unseen.
    """
    (tmp_path / "package.json").write_text('{"vite": "8.3.4"}')

    with raises(ValueError, match="package.json spells no version beside vitest"):
        Edit(
            name     = "vitest",
            path     = Path("package.json"),
            spelling = Spelling.MEMBER,
            version  = "5.1.0"
        ).apply(tmp_path)


def test_an_empty_report_says_every_pin_stands_at_its_newest_release():
    """
    Asserts that a report listing no lift prints one line saying so in place
    of an empty table.
    """
    assert Report(lifts=()).table(date(2026, 10, 23)) == (
        "Every pin stands at its newest release"
    )


def test_an_exact_pin_lifts_to_the_release_a_package_resolves():
    """
    Asserts that an exact pin lifts under the name PEP 503 normalizes it
    to, dated by the resolved package's earliest upload, and rewrites the
    version beside the name as the file spells it.
    """
    path = Path(".mise/tasks/gha/scoresheet.py")
    pin  = Exact(
        follows = True,
        path    = path,
        spelled = "MiniJinja",
        version = "2.24.0"
    )

    assert pin.lift(
        Package.model_validate(
            {
                "name"    : "minijinja",
                "version" : "3.0.3",
                "sdist"   : {"upload-time": "2026-10-23T08:00:00Z"}
            }
        )
    ) == Lift(
        current = "2.24.0",
        edits   = (
            Edit(
                name     = "MiniJinja",
                path     = path,
                spelling = Spelling.REQUIREMENT,
                version  = "3.0.3"
            ),
        ),
        name     = "minijinja",
        newest   = "3.0.3",
        path     = path,
        released = datetime(2026, 10, 23, 8, tzinfo=UTC)
    )


@mark.parametrize(
    ("kind", "path", "before", "pardon", "after"),
    [
        param(
            Exemption.UV,
            "pyproject.toml",
            '[tool.uv]\nexclude-newer = "3 days"\nrequired-version = "==0.13.13"\n',
            ("polars", "2026-10-22T09:00:01Z"),
            "[tool.uv]\n"
            'exclude-newer         = "3 days"\n'
            'exclude-newer-package = { polars = "2026-10-22T09:00:01Z" }\n'
            'required-version      = "==0.13.13"\n',
            id = "uv-first"
        ),
        param(
            Exemption.UV,
            "pyproject.toml",
            "[tool.uv]\n"
            'exclude-newer         = "3 days"\n'
            'exclude-newer-package = { polars = "2026-10-22T09:00:01Z" }\n',
            ("certifi", "2026-10-23T00:00:01Z"),
            "[tool.uv]\n"
            'exclude-newer         = "3 days"\n'
            'exclude-newer-package = { certifi = "2026-10-23T00:00:01Z", '
            'polars = "2026-10-22T09:00:01Z" }\n',
            id = "uv-merged"
        ),
        param(
            Exemption.UV,
            ".mise/tasks/gha/scoresheet",
            '# /// script\n# requires-python = ">=3.14"\n#\n# [tool.uv]\n'
            '# exclude-newer = "3 days"\n# ///\nprint(1)\n',
            ("minijinja", "2026-10-22T09:00:01Z"),
            '# /// script\n# requires-python = ">=3.14"\n#\n# [tool.uv]\n'
            '# exclude-newer         = "3 days"\n'
            '# exclude-newer-package = { minijinja = "2026-10-22T09:00:01Z" }\n'
            "# ///\nprint(1)\n",
            id = "uv-script"
        ),
        param(
            Exemption.UV,
            "pyproject.toml",
            '[tool.uv]\nexclude-newer = "3 days"\n\n'
            '[project]\nname = "sample"\n\n'
            "[tool.ruff]\nline-length = 88\n",
            ("polars", "2026-10-22T09:00:01Z"),
            "[tool.uv]\n"
            'exclude-newer         = "3 days"\n'
            'exclude-newer-package = { polars = "2026-10-22T09:00:01Z" }\n\n'
            '[project]\nname = "sample"\n\n'
            "[tool.ruff]\nline-length = 88\n",
            id = "uv-under-a-split-tool-table"
        ),
        param(
            Exemption.UV,
            "pyproject.toml",
            '[tool.uv]\nexclude-newer = "3 days"\n\n'
            "[tool.ruff]\nline-length = 88\n\n"
            '[tool.uv.sources]\nsample = { path = "." }\n',
            ("polars", "2026-10-22T09:00:01Z"),
            "[tool.uv]\n"
            'exclude-newer         = "3 days"\n'
            'exclude-newer-package = { polars = "2026-10-22T09:00:01Z" }\n\n'
            "[tool.ruff]\nline-length = 88\n\n"
            '[tool.uv.sources]\nsample = { path = "." }\n',
            id = "uv-split"
        ),
        param(
            Exemption.UV,
            "pyproject.toml",
            '[tool.uv.sources]\nsample = { path = "." }\n\n'
            "[tool.ruff]\nline-length = 88\n\n"
            '[tool.uv]\nexclude-newer = "3 days"\n',
            ("polars", "2026-10-22T09:00:01Z"),
            '[tool.uv.sources]\nsample = { path = "." }\n\n'
            "[tool.ruff]\nline-length = 88\n\n"
            "[tool.uv]\n"
            'exclude-newer         = "3 days"\n'
            'exclude-newer-package = { polars = "2026-10-22T09:00:01Z" }\n',
            id = "uv-split-ahead-of-its-window"
        ),
        param(
            Exemption.UV,
            "pyproject.toml",
            '[tool.uv]\nexclude-newer = "3 days"\n\n'
            "[tool.ruff]\nline-length = 88\n\n"
            "[tool.uv.exclude-newer-package]\n"
            'polars = "2026-10-22T09:00:01Z"\n',
            ("certifi", "2026-10-23T00:00:01Z"),
            '[tool.uv]\nexclude-newer = "3 days"\n\n'
            "[tool.ruff]\nline-length = 88\n\n"
            "[tool.uv.exclude-newer-package]\n"
            'polars = "2026-10-22T09:00:01Z"\n'
            'certifi = "2026-10-23T00:00:01Z"\n',
            id = "uv-split-from-its-exemptions"
        ),
        param(
            Exemption.BUN,
            "docs/package.json",
            '{"devDependencies": {"vitest": "5.0.5"}}\n',
            ("vitest", "5.1.0"),
            '{"devDependencies": {"vitest": "5.0.5"}}\n',
            id = "bun-writes-no-file"
        ),
        param(
            Exemption.CARGO,
            "rust/Cargo.toml",
            '[dependencies]\nshakmaty = "0.30.2"\n',
            ("shakmaty", "0.31.0"),
            '[dependencies]\nshakmaty = "0.30.2"\n',
            id = "cargo-writes-no-file"
        )
    ]
)
def test_a_pardon_writes_its_exemption_beside_the_key_it_sorts_behind(
    after    : str,
    before   : str,
    kind     : Exemption,
    pardon   : tuple[str, str],
    path     : str,
    tmp_path : Path
):
    """
    Asserts that each resolver's exemption lands in its own file, merged
    with the exemptions the file holds, on the line behind the key the
    window sets, with the table's keys realigned on `=` in a task script's
    comment block as in a TOML file, and that Bun's and Cargo's leave their
    manifests as they stand.
    """
    (tmp_path / path).parent.mkdir(exist_ok=True, parents=True)
    (tmp_path / path).write_text(before)

    Pardon(
        kind  = kind,
        name  = pardon[0],
        path  = Path(path),
        value = pardon[1]
    ).apply(tmp_path)

    assert (tmp_path / path).read_text() == after


def test_pardon_rename_failure_leaves_the_original_file(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that an exemption whose final rename fails leaves the file as it
    stood, with nothing beside it.
    """
    file = tmp_path / "pyproject.toml"
    text = '[tool.uv]\nexclude-newer = "3 days"\n'
    file.write_text(text)

    def fail(path: Path, target: Path):
        """
        Refuses to promote the temporary file.
        """
        assert path != target == file
        raise OSError("rename")

    monkeypatch.setattr(Path, "replace", fail)
    with raises(OSError, match="rename"):
        Pardon(
            kind  = Exemption.UV,
            name  = "pkg",
            path  = Path(file.name),
            value = "new"
        ).apply(tmp_path)
    assert file.read_text() == text
    assert list(tmp_path.iterdir()) == [file]


@mark.parametrize("script", [False, True])
@mark.parametrize(
    "table",
    [
        '"exclude-newer-package" = { "a.b" = "old" } # table\n',
        '"exclude-newer-package" = {\n  "a.b" = "old", # keep\n} # table\n',
        '[tool.uv.exclude-newer-package] # table\n"a.b" = "old" # keep\n'
    ]
)
def test_a_pardon_preserves_quoted_keys_comments_and_script_permissions(
    script   : bool,
    table    : str,
    tmp_path : Path
):
    """
    Asserts that replacing one dotted name and adding another keeps the
    comments, the unrelated content, and the file's permissions, in an
    inline table and a separate one.
    """
    content = (
        '[tool.other]\nexclude-newer = "untouched"\n'
            '[tool.uv]\n"exclude-newer" = "3 days" # age\n'
        + table
    )
    path = tmp_path / ("script.py" if script else "pyproject.toml")
    if script:
        content = "# /// script\n" + "".join(
            f"# {line}" for line in content.splitlines(keepends=True)
        ) + "# ///\nprint('unchanged')\n"

    path.write_text(content)
    path.chmod(0o755)
    for name in ("a.b", "next.pin"):
        Pardon(
            kind  = Exemption.UV,
            name  = name,
            path  = Path(path.name),
            value = "new"
        ).apply(tmp_path)

    text = path.read_text()
    assert '"a.b"' in text and '"next.pin"' in text
    assert "# table" in text and "# age" in text
    if "# keep" in table:
        assert "# keep" in text
    if script:
        assert text.endswith("# ///\nprint('unchanged')\n")
        text = "".join(
            line.removeprefix("# ") for line in text.splitlines(keepends=True)[1:-2]
        )
    tool = loads(text)["tool"]
    assert tool["other"] == {"exclude-newer": "untouched"}
    assert tool["uv"]["exclude-newer-package"] == {"a.b": "new", "next.pin": "new"}
    assert path.stat().st_mode & 0o777 == 0o755


@mark.parametrize(
    "content",
    [
        '[other]\nexclude-newer = "3 days"\n', '[tool.uv]\nrequired-version = "1"\n',
        '[tool.uv]\nexclude-newer = "3 days"\nexclude-newer-package = 1\n'
    ]
)
def test_a_missing_or_invalid_pardon_target_leaves_every_byte(
    content  : str,
    tmp_path : Path
):
    """
    Asserts that a target in another table, or one of another type, raises
    before anything is written.
    """
    path = Path("pyproject.toml")
    (tmp_path / path).write_text(content)
    with raises(ValueError):
        Pardon(
            kind  = Exemption.UV,
            name  = "pkg",
            path  = path,
            value = "new"
        ).apply(tmp_path)

    assert (tmp_path / path).read_text() == content


def test_python_releases_use_every_component_and_compare_prereleases():
    """
    Asserts that releases order by every component, a prerelease first, and
    that an empty component raises.
    """
    assert release("1.2rc1") < release("1.2") == release("1.2.0") < release("1.2.0.1")
    with raises(ValueError):
        release("1..2")


def test_the_table_lists_each_lift_by_file_then_name(snapshot: SnapshotAssertion):
    """
    Asserts that the table holds a row per lift ordered by the file
    declaring it and then by name, naming its age up to today, marking a
    major lift, linking each advisory it clears, and naming the time the
    window ends for a pin it holds where it stands.
    """
    report = Report(
        lifts = (
            lift(
                current  = "0.12.13",
                name     = "uv",
                newest   = "0.13.5",
                path     = Path(".mise/config.toml"),
                released = datetime(2026, 10, 20, tzinfo=UTC)
            ),
            lift(
                current    = "2026.10.19",
                name       = "certifi",
                newest     = "2026.10.23",
                advisories = (Advisory(
                    id      = "GHSA-x",
                    link    = "https://x",
                    package = "certifi"
                ),),
                path = Path("uv.lock")
            ),
            lift(
                held     = datetime(2026, 10, 25, 12, 30, tzinfo=UTC),
                name     = "polars",
                newest   = "1.5.0",
                path     = Path("uv.lock"),
                released = datetime(2026, 10, 22, tzinfo=UTC)
            ),
            lift(
                current = "1.4.3",
                name    = "bun",
                newest  = "1.4.4",
                path    = Path(".mise/config.toml")
            )
        )
    )

    assert report.table(date(2026, 10, 23)) == snapshot
