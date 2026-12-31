"""
Defines the fixtures the tests of `scotch.cli` share, each described where
it is defined.
"""

from collections.abc import Callable, Collection, Iterable
from common.games    import line
from common.sample   import Sample
from common.sources  import declare, land
from cyclopts        import App
from datetime        import date
from pathlib         import Path
from polars          import read_parquet
from pytest          import MonkeyPatch, fixture
from shutil          import copyfile
from subprocess      import run
from sys             import executable
from types           import SimpleNamespace
from typing          import Self

from scotch.citations.schemas import References
from scotch.cli.settings      import Settings, root
from scotch.docs.inventory    import Outputs
from scotch.docs.outputs      import Document
from scotch.games             import readers
from scotch.games.schemas     import Game, Origin
from scotch.index.tables      import PositionIndex
from scotch.pins.schemas      import Failure, Lift
from scotch.pins.trees        import Tree
from scotch.sources.schemas   import Download, Manifest, Source, Sources


@fixture
def bibliography(bibtex: Path, monkeypatch: MonkeyPatch, tmp_path: Path) -> Path:
    """
    Points the bibliography `scotch cite source` reads at a copy of
    `bibtex`, holding its three sources.
    """
    copyfile(bibtex, path := tmp_path / "references.bib")
    monkeypatch.setattr(
        References,
        "installed",
        classmethod(lambda cls: cls.read(path))
    )

    return path


@fixture(scope="module")
def help_modules() -> frozenset[str]:
    """
    Runs `scotch --help` in an interpreter of its own and reads back the
    name of every module that interpreter imported by its end.
    """
    source = (
        "import sys; from scotch.cli import app; "
        "app(['--help'], result_action='return_value'); "
        "print(*sys.modules, sep='\\n', file=sys.stderr)"
    )
    imported = run(
        [executable, "-c", source],
        capture_output = True,
        check          = True,
        text           = True
    )

    return frozenset(imported.stderr.split())


@fixture
def data(monkeypatch: MonkeyPatch, tmp_path: Path) -> Path:
    """
    Points `SCOTCH_DATA` at an empty directory, leaving no index built.
    """
    monkeypatch.setenv("SCOTCH_DATA", str(tmp_path))

    return tmp_path


@fixture
def indexed(data: Path) -> Game:
    """
    Builds an index holding one stored game under the data directory, read
    as the first game of a file on `example.com`.
    """
    game = line(
        "e4",
        "e5",
        "Nf3",
        "Nc6",
        "Bb5",
        Black  = "Black, B",
        Date   = "2000.01.02",
        Event  = "Event",
        Result = "1-0",
        Round  = "1",
        Site   = "Site",
        White  = "White, W",
        origin = Origin(address="https://example.com/players/White.zip", place=1)
    )
    PositionIndex.build([game]).write(data / "index")

    return game


@fixture
def inside(monkeypatch: MonkeyPatch, sample: Sample) -> Sample:
    """
    Points the project's root `scotch apply`, `scotch audit repo`, and
    `scotch lift pins` read at the sample checkout.
    """
    for command in ("apply", "audit", "lift"):
        monkeypatch.setattr(f"scotch.cli.{command}.root", lambda: sample.root)

    return sample


@fixture
def installed(monkeypatch: MonkeyPatch, tmp_path: Path) -> Path:
    """
    Poses an install of `scotch` under `site-packages`, holding the only
    `code.txt`, beside a checkout holding none, with the native reader and
    `scotch index games` read from the install and the project's root at
    the checkout.
    """
    package = tmp_path / "site-packages/scotch"
    listed  = (root() / "src/scotch/index/code.txt").read_bytes()

    for base in (package, tmp_path / "checkout/src/scotch"):
        (base / "games").mkdir(parents=True)
        (base / "index").mkdir()

    (package / "index/code.txt").write_bytes(listed)

    reader = package / "games" / Path(readers.__file__).name
    reader.write_bytes(b"reader")
    monkeypatch.setattr(readers, "__file__", str(reader))
    monkeypatch.setattr("scotch.cli.index.__file__", str(package / "cli/index.py"))
    monkeypatch.setattr("scotch.cli.index.root", lambda: tmp_path / "checkout")

    return package


@fixture
def project(monkeypatch: MonkeyPatch, tmp_path: Path) -> Path:
    """
    Points the project's root at a directory holding only a `pyproject.toml`
    whose `[tool.scotch]` table moves the data to `table`.
    """
    (tmp_path / "pyproject.toml").write_text('[tool.scotch]\ndata = "table"\n')
    monkeypatch.setattr("scotch.cli.settings.root", lambda: tmp_path)

    return tmp_path


@fixture
def relaid(data: Path, indexed: Game) -> Path:
    """
    Rewrites the games table of the index `indexed` builds without its
    `errors` column, a layout this version does not read, and returns the
    index's folder.
    """
    games = PositionIndex.table(data / "index")
    read_parquet(games).drop("errors").write_parquet(games)

    return data / "index"


@fixture
def shipped(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
) -> list[tuple[Path, Path, PositionIndex | None]]:
    """
    Points the project's root `scotch render docs` reads at a copy of the
    sample checkout and makes `Outputs.shipped` declare one file written
    from the declarations and one written from the index where one is given,
    recording the README, the root, and the index each call was given.
    """
    given = []
    root  = Sample.copy(tmp_path / "root").root

    def record(
        cls      : type[Outputs],
        app      : App,
        readme   : Path,
        root     : Path,
        index    : PositionIndex | None = None,
        settings : Settings | None      = None
    ) -> Self:
        """
        Records the README, the root, and the index it is given, and
        declares `declared.txt`, beside `measured.txt` where an index is
        given.
        """
        given.append((readme, root, index))

        return cls(
            [
                Document(path=Path("declared.txt"), render=lambda: "declared\n"),
                *(
                    [Document(path=Path("measured.txt"), render=lambda: "m\n")]
                    if index
                    else []
                )
            ]
        )

    monkeypatch.setattr("scotch.cli.render.root", lambda: root)
    monkeypatch.setattr(Outputs, "shipped", classmethod(record))

    return given


@fixture
def declared(monkeypatch: MonkeyPatch) -> Callable[..., tuple[Source, ...]]:
    """
    Builds a function that makes `Sources.read` return the sources of the
    files at the paths it is given on `example.com`, in that order, in place
    of the declarations `sources.toml` ships.
    """

    def declare_all(*paths: str) -> tuple[Source, ...]:
        """
        Makes `Sources.read` return the sources of `paths`, and returns
        them.
        """
        sources = tuple(map(declare, paths))
        monkeypatch.setattr(
            Sources,
            "read",
            classmethod(lambda cls: cls(sources=sources))
        )

        return sources

    return declare_all


@fixture
def fetched(
    data     : Path,
    declared : Callable[..., tuple[Source, ...]]
) -> Callable[..., tuple[Source, ...]]:
    """
    Builds a function that lands each file it is given, a path on
    `example.com` paired with its bytes, under the `downloads` folder of the
    data directory, records each in the manifest beside them, and declares
    them in that order, as `scotch fetch games` would leave them.
    """

    def fetch_all(*files: tuple[str, bytes]) -> tuple[Source, ...]:
        """
        Lands, records, and declares `files`, returning their sources.
        """
        downloads = data / "downloads"
        manifest  = Manifest()

        for path, body in files:
            source   = land(downloads, path, body=body)
            manifest = manifest.recording(
                source.address,
                Download.from_file(source.path(downloads), etag=None)
            )

        manifest.write(downloads)

        return declared(*(path for path, _ in files))

    return fetch_all


@fixture
def lagging(
    inside      : Sample,
    monkeypatch : MonkeyPatch
) -> Callable[..., tuple[list[tuple[tuple[str, ...], str, bool]], list[bytes]]]:
    """
    Builds a function that makes `scotch lift pins`, its root pointed at the
    sample checkout, read the lifts it is given on 2026-10-23, and stands
    in for each attempt at a lift, which fails on `mise run repo:ci` where
    it lifts a pin `breaking` names, or lifts nothing where `broken` is
    set, and otherwise returns the names it lifts as its diff. The function
    returns the attempts made, each as the names lifted, the log's name, and
    whether it was checked, beside each diff applied to the checkout.
    """

    def lag(
        lifts    : Iterable[Lift],
        breaking : Collection[str] = (),
        *,
        broken   : bool = False
    ) -> tuple[list[tuple[tuple[str, ...], str, bool]], list[bytes]]:
        """
        Makes the command read `lifts`, every attempt lifting a pin
        `breaking` names failing, as does the attempt lifting nothing where
        `broken` is set.
        """
        attempts, applied = [], []

        def attempt(
            self    : Tree,
            lifted  : Collection[Lift],
            log     : Path,
            *,
            checked : bool
        ) -> bytes | Failure:
            """
            Records the attempt and returns the names it lifts as its diff,
            or a failing `mise run repo:ci` where it lifts a breaking pin or
            lifts nothing on a broken checkout.
            """
            names = tuple(lift.name for lift in lifted)
            attempts.append((names, log.name, checked))

            if set(names) & set(breaking) or (broken and not names):
                return Failure(command="mise run repo:ci", log=log)

            return ",".join(names).encode()

        def apply(self: Tree, patch: bytes) -> tuple[str, ...]:
            """
            Records the diff and names the one file it changes.
            """
            applied.append(patch)

            return ("pyproject.toml",)

        listed = tuple(lifts)
        monkeypatch.setattr(
            "scotch.cli.lift.Pins",
            SimpleNamespace(
                __subclasses__ = lambda: [
                    lambda tree: SimpleNamespace(lifts=lambda: iter(listed))
                ]
            )
        )
        monkeypatch.setattr(
            "scotch.cli.lift.date",
            SimpleNamespace(today=lambda: date(2026, 10, 23))
        )
        monkeypatch.setattr(Tree, "apply", apply)
        monkeypatch.setattr(Tree, "attempt", attempt)

        return attempts, applied

    return lag
