"""
Holds `Outputs`, every file `scotch render docs` writes, which the command
and the audit's `RenderCheck` both read, so the list is declared once.
"""

from chess.svg       import PIECES
from collections.abc import Iterable, Iterator
from cyclopts        import App
from functools       import cache, partial
from pathlib         import Path
from pydantic        import RootModel
from rich.filesize   import decimal
from subprocess      import run
from typing          import ClassVar, Self

from scotch.citations.schemas import References
from scotch.cli.fetch         import Fetched
from scotch.cli.index         import Indexed, Tally
from scotch.cli.match         import Pairing, Report
from scotch.cli.settings      import Settings
from scotch.cli.show          import Position, Store
from scotch.cli.style         import plain
from scotch.docs.census       import Census
from scotch.docs.commands     import Commands, commands
from scotch.docs.examples     import Example
from scotch.docs.hashing      import Hashing
from scotch.docs.marks        import Marks
from scotch.docs.outputs      import Document, Figures, Footnotes, Output, Region
from scotch.docs.project      import Project
from scotch.docs.reference    import Reference
from scotch.docs.stops        import Stops
from scotch.docs.tallies      import markdown, numbered
from scotch.docs.terms        import Terms
from scotch.games             import readers
from scotch.games.schemas     import Game
from scotch.identity.schemas  import Identity
from scotch.index.schemas     import Holding, REASONS
from scotch.index.tables      import PositionIndex
from scotch.sources.schemas   import Manifest, Sources


class Outputs(RootModel[list[Output]]):
    """
    The files `scotch render docs` writes, in the order it writes them.
    """

    citing   : ClassVar[Path]            = Path("docs/pages/develop/citing.md")
    commands : ClassVar[Path]            = Path("docs/pages/reference/commands.md")
    games    : ClassVar[Path]            = Path("docs/public/games")
    glosses  : ClassVar[tuple[str, ...]] = (
        "names the stored game as its file and its place there, then its players,"
        " its event, and its year",
        "counts the positions of the run the two games share, then the plies of"
        " each game the run spans",
        "draws the last position of the run, and names the move each game played"
        " from it, the stored game's being the parting move",
        "lists the stored game's moves from the parting move through its result",
        "counts the other stored games sharing a run as long as the match's"
    )
    guide    : ClassVar[Path] = Path("docs/pages/guide")
    matches  : ClassVar[Path] = Path("docs/public/matches")
    plies    : ClassVar[int]  = 4
    position : ClassVar[str]  = "1. d4 Nf6 2. c4 e6"
    rendered : ClassVar[Path] = Path("docs/.vitepress/lib/rendered")
    top      : ClassVar[int]  = 3

    demo: ClassVar[Example] = Example(path=games / "demo.pgn", shown=0)

    def __iter__(self) -> Iterator[Output]:
        """
        Reads the outputs in the order they are written.
        """
        return iter(self.root)

    @staticmethod
    def measured(
        index    : PositionIndex,
        pages    : Iterable[Path],
        readme   : Path,
        root     : Path,
        settings : Settings
    ) -> list[Output]:
        """
        Lists the files written from `index`, meaning the store the Data
        pages, the Guide's store page, the Palette and Roles page, and the
        Viewer read, the examples the front page, the Methods page, and the
        link cards draw, the match the Viewer opens on beside the demo game
        alone, the demo's match file, the file list the Source Files page
        draws, each file `sources.toml` declares beside the games the store
        holds from it, the figures each Markdown file of `pages` sets inside
        its sentences, the example run the README and the Guide carry, the
        example runs the commands page and the Guide's walkthroughs set, and
        the same runs as the lines each prints, the disk the downloads and
        the index take, the lines of the demo's match the Guide glosses, and
        the tables the Data pages, the Guide's store page, and the Palette
        and Roles page set beneath their widgets, the disk the store takes
        under the data directory `settings` names among the figures.
        """
        census   = Census(index=index)
        viewer   = Example(path=Outputs.games / "viewer.pgn", shown=0)
        examples = {
            "demo": Outputs.demo,
            **{
                name: Example(path=Outputs.games / f"{name}.pgn", shown=18)
                for name in ("front", "methods")
            }
        }
        drawn = cache(
            lambda: {name: example.drawn(
                index,
                root
            ) for name, example in examples.items()}
        )
        demo    = cache(lambda: examples["demo"].exported(root, index))
        figures = cache(
            lambda: {
                **census.omissions.figures,
                **census.rules.figures,
                **census.shared.figures,
                **census.store.figures,
                **census.tags.figures,
                **census.tie.figures,
                **{
                    f"{name}-{part}": value
                    for name, showing in drawn().items()
                    for part, value in showing.figures.items()
                },
                "downloads-size" : decimal(occupied(settings.downloads)),
                "index-size"     : decimal(occupied(settings.index)),
                "link"           : f"{len(demo().link):,}"
            }
        )
        listed    = Sources.read().sources
        downloads = Manifest.read(settings.downloads).downloads
        submitted = cache(lambda: Outputs.demo.game(root))
        found     = cache(lambda: index.matches(submitted(), top=Outputs.top + 1))
        runs      = {
            "match-game": lambda: (
                f"scotch match game {Outputs.demo.path} --top {Outputs.top}",
                plain(Report(found()[0], tuple(found()[1:])))
            ),

            "match-games": lambda: (
                f"scotch match games {Outputs.demo.path}",
                plain(
                    Pairing(
                        file      = Outputs.demo.path.name,
                        match     = found()[0],
                        place     = 1,
                        scale     = len(submitted().moves) + 1,
                        submitted = submitted()
                    )
                )
            ),

            "plies": lambda: (
                f"scotch match game {Outputs.demo.path} --plies {Outputs.plies}",
                plain(Report(found()[0], plies=Outputs.plies))
            ),

            "show-game": lambda: (
                f"scotch show game {found()[0].game.origin.reference}",
                found()[0].game.pgn
            ),

            "show-position": lambda: (
                f"scotch show position {Outputs.position} --top {Outputs.top}",
                plain(Position(index.answer(Outputs.position, Outputs.top)))
            ),

            "show-store": lambda: (
                "scotch show store", "…",
                plain(
                    Store(
                        Holding(
                            fetched = (),
                            folder  = Settings.model_construct().index,
                            held    = (
                                index.positions.games, index.positions.positions
                            ),
                            stale = False
                        )
                    )
                )
            )
        }

        return [
            Document.from_value(
                path  = Outputs.rendered / "examples.json",
                value = lambda: {
                    name: drawn()[name].model_dump(mode="json")
                    for name, example in examples.items()
                    if example.shown
                }
            ),
            Document(
                path   = Outputs.matches / "demo.json",
                render = lambda: demo().model_dump_json(indent=2) + "\n"
            ),
            Document.from_value(
                path  = Outputs.rendered / "files.json",
                value = lambda: [
                    listed.model_dump(mode="json")
                    for listed in census.store.listed(Sources.read().sources)
                ]
            ),
            *(
                Document.from_value(
                    path  = Outputs.rendered / f"{name}.json",
                    value = lambda name=name: getattr(census, name).model_dump(
                        mode = "json"
                    )
                )
                for name in ("omissions", "rules", "shared", "store", "tags", "tie")
            ),
            Document.from_value(
                path  = Outputs.rendered / "runs.json",
                value = lambda: {name: printed(*run()) for name, run in runs.items()}
            ),
            Document.from_value(
                path  = Outputs.rendered / "disk.json",
                value = lambda: {
                    "downloads/" : figures()["downloads-size"],
                    "index/"     : figures()["index-size"]
                }
            ),
            Document.from_value(
                path  = Outputs.rendered / "viewer.json",
                value = lambda: {
                    "alone" : examples["demo"].exported(root).model_dump(mode="json"),
                    "match" : viewer.exported(root, index).model_dump(mode="json")
                }
            ),
            Region(
                name   = "example",
                path   = readme,
                render = lambda: (
                    f"```bash\nscotch match game {examples['demo'].path}\n```\n\n"
                    f"```text\n{drawn()['demo'].summary}\n```"
                )
            ),
            *(
                Region(
                    name   = name,
                    path   = Path(page),
                    render = lambda measure=measure, name=name: getattr(
                        getattr(census, measure),
                        name
                    )
                )
                for page, measure, name in (
                    ("docs/pages/data/index.md", "store", "decades"),
                    ("docs/pages/data/lengths.md", "store", "lengths"),
                    ("docs/pages/data/lengths.md", "store", "outcomes"),
                    ("docs/pages/data/omitted.md", "omissions", "floors"),
                    ("docs/pages/data/omitted.md", "omissions", "ledger"),
                    ("docs/pages/data/shared.md", "shared", "crowding"),
                    ("docs/pages/data/shared.md", "shared", "parting"),
                    ("docs/pages/data/shared.md", "shared", "partings"),
                    ("docs/pages/data/tags.md", "tags", "carried"),
                    ("docs/pages/data/tags.md", "tags", "dated"),
                    ("docs/pages/guide/store.md", "store", "archives"),
                    ("docs/pages/identity/palette.md", "store", "series")
                )
            ),
            Region(
                name   = "illegal",
                path   = Path("docs/pages/methods/reading.md"),
                render = lambda: (
                    f"```text\n{line}\n```"
                    if (line := census.illegal(settings.downloads))
                    else ""
                )
            ),
            Region(
                name   = "order",
                path   = Path("docs/pages/data/tags.md"),
                render = lambda: f"{census.tie.order}\n\n{census.tags.rated}"
            ),
            Region(
                name   = "run-fetch-games",
                path   = Outputs.commands,
                render = lambda: ran(
                    "scotch fetch games",
                    plain(
                        Fetched(
                            shown := tuple(
                                (source, downloads[source.address])
                                for source in [*listed[:3], listed[-1]]
                                if source.address in downloads
                            ),
                            len(listed) - len(shown)
                        )
                    )
                )
            ),
            Region(
                name   = "run-index-games",
                path   = Outputs.commands,
                render = lambda: ran(
                    "scotch index games",
                    "…",
                    plain(
                        Indexed(
                            Settings.model_construct().index,
                            census.sources.floors,
                            [census.illegal(settings.downloads)],
                            {
                                ledger.section: Tally(
                                    below   = ledger.below,
                                    files   = ledger.files,
                                    indexed = ledger.kept,
                                    read    = sum(
                                        getattr(ledger, reason)
                                        for reason in (*REASONS.categories, "kept")
                                    ),
                                    repeats = ledger.repeat,
                                    unread  = ledger.unread + ledger.variant
                                )
                                for ledger in census.omissions.sections
                            }
                        )
                    )
                )
            ),
            *(
                Region(
                    name   = f"run-{name}",
                    path   = Outputs.commands,
                    render = lambda run=run: ran(*run())
                )
                for name, run in runs.items()
                if name != "plies"
            ),
            Region(
                name   = "gloss",
                path   = Outputs.guide / "matching.md",
                render = lambda: numbered(
                    zip(
                        Report(found()[0]).lines(),
                        Outputs.glosses,
                        strict = True
                    )
                )
            ),
            *(
                Region(
                    name   = f"run-{name}",
                    path   = Outputs.guide / "studying.md",
                    render = lambda run=run: ran(*run())
                )
                for name, run in runs.items()
            ),
            *(Figures(path=page, values=figures) for page in pages)
        ]

    @classmethod
    def shipped(
        cls,
        app      : App,
        readme   : Path,
        root     : Path,
        index    : PositionIndex | None = None,
        settings : Settings | None      = None
    ) -> Self:
        """
        Lists every file the repository's declarations and, where `index`
        is given, the index render into under `root`, ending on the figures
        and the footnotes of every Markdown file git tracks or would track,
        since a region a file holds may set a figure or cite a source.

        Args:
            app      : The command line the commands page describes.
            readme   : The README `[project].readme` names, relative to
                       `root`.
            root     : The repository's root.
            index    : The index the measured files read, or `None` to leave
                       them out.
            settings : The settings naming the data directory `index` was
                       read from, its defaults where none are given.
        """
        identity = Identity()
        sources  = Sources.read()
        declared = sources.figures | {
            "rating-ceiling" : str(readers.CEILING),
            "tagline"        : identity.tagline
        }
        pages      = tracked(root)
        project    = Project.installed()
        references = cache(partial(References.shipped, root))
        palette    = identity.palette
        reference  = Reference(identity=identity, root=root)
        described  = Commands(app=app)
        stops      = Stops.read()

        return cls(
            [
                Document.from_value(
                    path  = cls.rendered / "identity.json",
                    value = lambda: identity.model_dump(mode="json")
                ),
                Document.from_value(
                    path  = cls.rendered / "commands.json",
                    value = lambda: {
                        "commands" : described.listed,
                        "files"    : reference.files
                    }
                ),
                Document.from_value(
                    path  = cls.rendered / "exported.json",
                    value = lambda: reference.exported
                ),
                Document.from_value(
                    path  = cls.rendered / "refused.json",
                    value = lambda: [
                        stop.model_dump(exclude={"commands"})
                        for stop in stops.printed("match game", naming="<pgn>")
                    ]
                ),
                Document.from_value(
                    path  = cls.rendered / "hashing.json",
                    value = lambda: Hashing.from_game(
                        Game.first(root / cls.games / "methods.pgn")
                    ).model_dump(mode="json")
                ),
                Document.from_value(
                    path  = cls.rendered / "homes.json",
                    value = lambda: Reference.homes
                ),
                Document.from_value(
                    path  = cls.rendered / "keys.json",
                    value = lambda: {
                        pgn.stem: list(map(str, Game.first(pgn).keys))
                        for pgn in sorted((root / cls.games).glob("*.pgn"))
                    }
                ),
                Document.from_value(
                    path  = cls.rendered / "marks.json",
                    value = lambda: Marks.read(root).model_dump(mode="json")
                ),
                Document.from_value(
                    path  = cls.rendered / "pieces.json",
                    value = lambda: dict(sorted(PIECES.items()))
                ),
                Document.from_value(
                    path  = cls.rendered / "ratings.json",
                    value = lambda: {"ceiling": readers.CEILING}
                ),
                Document.from_value(
                    path  = cls.rendered / "terms.json",
                    value = lambda: Terms.read().model_dump(mode="json")["terms"]
                ),
                Document(
                    path   = Path("docs/assets/favicon.svg"),
                    render = lambda: palette.schemed(
                        (root / "docs/assets/mark.svg").read_text(encoding="utf-8")
                    )
                ),
                *(
                    Document(
                        path   = Path(f"docs/assets/lockup-{scheme}.svg"),
                        render = lambda scheme=scheme: identity.filled(
                            scheme,
                            (root / "docs/assets/lockup.svg").read_text(
                                encoding = "utf-8"
                            )
                        )
                    )
                    for scheme in ("dark", "light")
                ),
                Region(
                    name   = "badges",
                    path   = readme,
                    render = partial(project.badges, readme)
                ),
                *(
                    Region(name="install", path=page, render=lambda: project.install)
                    for page in (readme, cls.guide / "setup.md")
                ),
                Region(
                    name   = "steps",
                    path   = cls.guide / "setup.md",
                    render = lambda: numbered(project.steps)
                ),
                Region(
                    name   = "checks",
                    path   = cls.guide / "setup.md",
                    render = lambda: reference.checks
                ),
                Region(
                    name   = "refused",
                    path   = cls.guide / "matching.md",
                    render = lambda: stops.table("match game", naming="<pgn>")
                ),
                Region(
                    name   = "sources",
                    path   = Path("docs/pages/data/sources.md"),
                    render = lambda: markdown(
                        headers = ("Provider", "Section", "File", "Name"),
                        right   = False,
                        rows    = (
                            (
                                f"[{source.provider}]({source.home})",
                                source.section,
                                f"[`{source.file}`]({source.address})",
                                source.title
                            )
                            for source in sources.sources
                        )
                    )
                ),
                Region(
                    name   = "source",
                    path   = Path("docs/pages/guide/store.md"),
                    render = lambda: "\n".join(
                        (
                            "```toml",
                            "\n\n".join(Sources.text().split("\n\n", 2)[:2]),
                            "```"
                        )
                    )
                ),
                *(
                    Region(
                        name   = name,
                        path   = Path("docs/pages") / page,
                        render = lambda name=name: getattr(reference, name)
                    )
                    for page, name in (
                        ("data/files.md", "layout"),
                        ("data/files.md", "manifest"),
                        ("data/files.md", "columns"),
                        ("data/files.md", "sections"),
                        ("data/files.md", "warning"),
                        ("develop/tasks.md", "tasks"),
                        ("identity/faces.md", "faces"),
                        ("identity/faces.md", "pieces"),
                        ("identity/marks.md", "marks"),
                        ("identity/marks.md", "construction"),
                        ("identity/palette.md", "palette"),
                        ("identity/palette.md", "roles"),
                        ("reference/match.md", "export"),
                        ("reference/match.md", "side"),
                        ("reference/match.md", "span"),
                        ("reference/settings.md", "settings"),
                        ("reference/settings.md", "order"),
                        ("reference/settings.md", "origin"),
                        ("reference/terms.md", "terms")
                    )
                ),
                *(
                    Region(
                        name   = f"command-{verb}-{noun}",
                        path   = cls.citing if verb == "cite" else cls.commands,
                        render = partial(described.section, verb, noun)
                    )
                    for verb, noun in commands(app)
                ),
                Region(
                    name   = "run-cite-source",
                    path   = cls.citing,
                    render = lambda: ran(
                        "scotch cite source zobrist1970",
                        references().cite("zobrist1970")
                    )
                ),
                Document(
                    path   = cls.matches / "alone.json",
                    render = lambda: cls.demo.exported(root).model_dump_json(indent=2)
                    + "\n"
                ),
                *(
                    cls.measured(
                        index,
                        pages,
                        readme,
                        root,
                        settings or Settings.model_construct()
                    )
                    if index
                    else []
                ),
                *(
                    *(
                        Figures(path=page, values=lambda: declared),
                        Footnotes(path=page, references=references)
                    )
                    for page in pages
                )
            ]
        )


def occupied(folder: Path) -> int:
    """
    Counts the bytes the files under `folder` take, or 0 where it holds
    none.
    """
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def printed(command: str, *lines: str) -> dict[str, str | list[str]]:
    """
    Writes `command` beside each line it prints, a line holding several
    split into each of them.
    """
    return {"command": command, "lines": "\n".join(lines).split("\n")}


def ran(command: str, *lines: str) -> str:
    """
    Writes `command` above the `lines` it prints, each in a block of its
    own.
    """
    return f"```bash\n{command}\n```\n\n```text\n{'\n'.join(lines)}\n```"


def tracked(root: Path) -> list[Path]:
    """
    Lists each Markdown file under `root` holding text, leaving out each
    file `.gitignore` names, through `git grep --no-index`, which reads the
    ignore files with or without a repository, so an export with no `.git`
    lists the pages a checkout does. An empty file holds no marker, so
    leaving it out changes nothing written.
    """
    listing = run(
        [
            "git", "grep", "--no-index", "--exclude-standard", "-l",
            "-z", "-e", "", "--", "*.md"
        ],
        capture_output = True,
        check          = True,
        cwd            = root,
        text           = True
    )

    return sorted(Path(name) for name in listing.stdout.split("\0") if name)
