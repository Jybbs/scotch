"""
Holds `Outputs`, every file `scotch render docs` writes, which the command
and the audit's `RenderCheck` both read, so the list is declared once.
"""

from collections.abc     import Iterable, Iterator
from cyclopts            import App
from functools           import cache, partial
from html                import escape
from importlib.resources import files
from pathlib             import Path
from pydantic            import RootModel
from rich.console        import Console, RenderableType
from rich.filesize       import decimal
from rich.segment        import Segment
from rich.style          import Style
from rich.text           import Text
from subprocess          import run
from typing              import ClassVar, NamedTuple, Self

from scotch.citations.schemas import References
from scotch.cli.fetch         import Fetched
from scotch.cli.index         import Indexed, Tally
from scotch.cli.match         import Pairing, Report
from scotch.cli.settings      import Settings
from scotch.cli.show          import Position, Store
from scotch.cli.style         import GUTTER, PALETTE, Width, gutter, plain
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
    guide    : ClassVar[Path]           = Path("docs/pages/guide")
    matches  : ClassVar[Path]           = Path("docs/public/matches")
    plies    : ClassVar[int]            = 4
    position : ClassVar[str]            = "1. d4 Nf6 2. c4 e6"
    rendered : ClassVar[Path]           = Path("docs/.vitepress/lib/rendered")
    tiers    : ClassVar[dict[str, int]] = {"medium": 72, "narrow": 38}
    top      : ClassVar[int]            = 3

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
            "match-game": lambda: Run(
                f"scotch match game {Outputs.demo.path} --top {Outputs.top}",
                Report(found()[0], tuple(found()[1:]))
            ),

            "match-games": lambda: Run(
                f"scotch match games {Outputs.demo.path}",
                Pairing(
                    file      = Outputs.demo.path.name,
                    match     = found()[0],
                    place     = 1,
                    scale     = len(submitted().moves) + 1,
                    submitted = submitted()
                )
            ),

            "plies": lambda: Run(
                f"scotch match game {Outputs.demo.path} --plies {Outputs.plies}",
                Report(found()[0], plies=Outputs.plies)
            ),

            "show-game": lambda: Run(
                f"scotch show game {found()[0].game.origin.reference}",
                found()[0].game.pgn
            ),

            "show-position": lambda: Run(
                f"scotch show position {Outputs.position} --top {Outputs.top}",
                Position(index.answer(Outputs.position, Outputs.top))
            ),

            "show-store": lambda: Run(
                "scotch show store",
                Store(
                    Holding(
                        fetched = (),
                        folder  = Settings.model_construct().index,
                        held    = (index.positions.games, index.positions.positions),
                        stale   = False
                    )
                ),
                elided = True
            )
        }
        fetched = tuple(
            (source, downloads[source.address])
            for source in [*listed[:3], listed[-1]]
            if source.address in downloads
        )
        front   = cache(lambda: examples["front"].game(root))
        matched = cache(lambda: index.matches(front(), top=1))
        bare    = {
            "match-demo": lambda: Run(
                f"scotch match game {Outputs.demo.path}",
                Report(found()[0])
            ),

            **{
                f"match-demo-{tier}": lambda columns=columns: Run(
                    f"scotch match game {Outputs.demo.path}",
                    Report(found()[0]),
                    width = columns
                )
                for tier, columns in Outputs.tiers.items()
            },

            "match-front": lambda: Run(
                f"scotch match game {examples['front'].path}",
                Report(matched()[0])
            )
        }
        sessions = {
            "fetch-clone": lambda: Run(
                "scotch fetch games",
                gutter(
                    ("fetched", Text("…", PALETTE["mute"])),
                    *Fetched(
                        tuple(
                            (source, downloads[source.address])
                            for source in listed
                            if source.address in downloads
                        ),
                        0
                    ).tally()
                )
            ),

            "fetch-games": lambda: Run(
                "scotch fetch games",
                Fetched(fetched, len(listed) - len(fetched))
            ),

            "index-games": lambda: Run(
                "scotch index games",
                Indexed(
                    Settings.model_construct().index,
                    census.sources.floors,
                    [note] if (note := census.illegal(settings.downloads)) else [],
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
                ),
                elided = True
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
                value = lambda: {
                    name: run().painted()
                    for name, run in {**sessions, **bare, **runs}.items()
                }
            ),
            Document.from_value(
                path  = Outputs.rendered / "palette.json",
                value = lambda: {
                    role: {
                        "bold"  : style.bold or False,
                        "color" : style.color and style.color.get_truecolor().hex
                    }
                    for role, style in PALETTE.items()
                }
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
                render = lambda: terminal(
                    command = f"scotch match game {examples['demo'].path}",
                    output  = drawn()["demo"].summary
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
            *(
                Region(
                    name   = f"run-{name}",
                    path   = Outputs.commands,
                    render = lambda run=run: ran(*run().text)
                )
                for name, run in sessions.items()
                if name != "fetch-clone"
            ),
            *(
                Region(
                    name   = f"run-{name}",
                    path   = Outputs.commands,
                    render = lambda run=run: ran(*run().text)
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
                    render = lambda run=run: ran(*run().text)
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
                    value = drawings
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
                    render = lambda: identity.schemed(
                        (root / "docs/assets/mark-small.svg").read_text(
                            encoding = "utf-8"
                        )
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
                    name   = "colors",
                    path   = Path("docs/assets/nameplate.svg"),
                    render = identity.nameplate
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


class Run(NamedTuple):
    """
    One command beside what it prints, a renderable or the text a pipe
    receives as it stands, and whether a line of an ellipsis opens the
    output, standing for the output the block leaves out.
    """

    command : str
    shown   : RenderableType | str
    elided  : bool = False
    width   : int  = Width.WIDE

    @property
    def lines(self) -> list[str]:
        """
        Writes each line the command prints as the text a pipe receives.
        """
        return [
            *["…"] * self.elided,
            *(
                self.shown
                if isinstance(self.shown, str)
                else plain(self.shown, self.width)
            ).split("\n")
        ]

    @property
    def text(self) -> tuple[str, ...]:
        """
        Writes the command ahead of each line it prints.
        """
        return self.command, *self.lines

    def painted(self) -> dict[str, object]:
        """
        Writes the command and each line it prints in plain text, beside
        the same lines as the runs of text a terminal colors, each a pair of
        the text and the index of its style among `styles`, which holds the
        color, background, and weight the console wrote it in, a run left in
        the terminal's own color carrying no index.
        """
        styles = list[dict[str, bool | str]]()
        rows   = list[list[list[int | str]]]()

        for line in self.segments():
            row = []

            for segment in Segment.simplify(line):
                if style := tint(segment.style):
                    if style not in styles:
                        styles.append(style)

                    row.append([segment.text, styles.index(style)])
                else:
                    row.append([segment.text])

            rows.append(row)

        return {
            "columns" : self.width,
            "command" : self.command,
            "hang"    : 0 if isinstance(self.shown, str) else GUTTER,
            "lines"   : self.lines,
            "spans"   : rows,
            "styles"  : styles
        }

    def segments(self) -> list[list[Segment]]:
        """
        Writes each line the command prints as the segments of a truecolor
        console at the width `plain` uses, leaving no trailing space that
        draws no background.
        """
        head = [[Segment("…")]] if self.elided else []

        if isinstance(self.shown, str):
            return [*head, *([Segment(line)] for line in self.shown.split("\n"))]

        page = Console(
            color_system   = "truecolor",
            force_terminal = True,
            highlight      = False,
            no_color       = False,
            width          = self.width
        )
        lines = list[list[Segment]]()

        for line in Segment.split_lines(
            page.render(self.shown, page.options.update_width(self.width))
        ):
            while line and not line[-1].text.strip() and not (
                line[-1].style and line[-1].style.bgcolor
            ):
                line.pop()

            if line and not (line[-1].style and line[-1].style.bgcolor):
                line[-1] = Segment(line[-1].text.rstrip(), line[-1].style)

            lines.append(line)

        return [*head, *lines]


def drawings() -> dict[str, str]:
    """
    Reads the drawing of each piece from the SVG file of Colin M.L.
    Burnett's set that `scotch.docs` carries for it, as its group of paths
    without the `svg` element around it, keyed by the piece's symbol in
    Forsyth–Edwards Notation and sorted by it.
    """
    return dict(
        sorted(
            (
                file.name[1].upper() if file.name[0] == "w" else file.name[1].lower(),
                file.read_text().partition("\n")[2].removesuffix("\n</svg>\n")
            )
            for file in (files("scotch.docs") / "pieces").iterdir()
            if file.name.endswith(".svg")
        )
    )


def occupied(folder: Path) -> int:
    """
    Counts the bytes the files under `folder` take, or 0 where it holds
    none.
    """
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def ran(command: str, *lines: str) -> str:
    """
    Writes `command` above the `lines` it prints, each in a block of its
    own.
    """
    return f"```bash\n{command}\n```\n\n```text\n{'\n'.join(lines)}\n```"


def terminal(command: str, output: str) -> str:
    """
    Writes the README's example as a picture of `command` typed into a
    terminal and its `output`, one image per color scheme and width tier,
    the finished run standing in for the animation where the reader asks for
    less motion, and the text of the run as the picture's description.
    """
    wide = {
        "medium" : " and (min-width: 768px)",
        "narrow" : "",
        "wide"   : " and (min-width: 1280px)"
    }
    images = [
        (tier, scheme, wide[tier])
        for tier in ("wide", "medium", "narrow")
        for scheme in ("dark", "light")
    ]
    base   = "../docs/assets/readme/terminal"
    alt    = escape(f"$ {command}\n{output}").replace("\n", "&#10;")
    stills = [
        f'  <source media="(prefers-reduced-motion: reduce) and '
        f'(prefers-color-scheme: {scheme}){width}" '
        f'srcset="{base}-{tier}-{scheme}.png">'
        for tier, scheme, width in images
    ]
    films = [
        f'  <source media="(prefers-color-scheme: {scheme}){width}" '
        f'srcset="{base}-{tier}-{scheme}.gif">'
        for tier, scheme, width in images[:-1]
    ]

    return "\n".join(
        (
            "<picture>",
            *stills,
            *films,
            f'  <img src="{base}-narrow-light.gif" alt="{alt}" width="100%">',
            "</picture>"
        )
    )


def tint(style: Style | None) -> dict[str, bool | str]:
    """
    Reads the color, the background, and the weight of `style` as what a
    stylesheet draws, leaving out each it leaves unset. A color `PALETTE`
    holds is named by its role under `role`, whereas any other is its hex
    under `color`.
    """
    if style is None:
        return {}

    color = style.color and style.color.get_truecolor().hex
    roles = {
        palette.color.get_truecolor().hex: role
        for role, palette in reversed(PALETTE.items())
        if palette.color
    }

    return {
        key: value
        for key, value in (
            ("background", style.bgcolor and style.bgcolor.get_truecolor().hex),
            ("bold",       style.bold or None),
            ("color",      color if color not in roles else None),
            ("role",       roles.get(color))
        )
        if value
    }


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
