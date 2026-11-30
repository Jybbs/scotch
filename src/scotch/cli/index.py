"""
Holds `games`, the `scotch index games` command, which builds the index
of stored games from the files `scotch fetch games` downloaded, run by the
`data:index` task. `index_group` registers it as the group the app imports
by its path.
"""

from collections.abc    import Sequence
from concurrent.futures import ThreadPoolExecutor
from copy               import copy
from cyclopts           import App
from functools          import partial
from hashlib            import sha256
from operator           import add
from pathlib            import Path
from polars             import col
from re                 import fullmatch
from rich.console       import Console, ConsoleOptions, Group, RenderResult
from rich.measure       import Measurement
from rich.progress      import BarColumn, Progress, TextColumn
from rich.table         import Column, Table
from rich.text          import Text
from shutil             import rmtree
from typing             import NamedTuple

from scotch.cli.settings    import Settings, root
from scotch.cli.style       import (
    PALETTE, console, counted, gutter, place, sheet
)
from scotch.games.schemas   import Origin
from scotch.index.tables    import Batch, PositionIndex
from scotch.sources.schemas import Manifest, Sources
from scotch.sources.writers import swapped

NONE = "–"
"""
What a count of none is written as, which keeps the column its digits.
"""


class Tally(NamedTuple):
    """
    The games of the files of one section, counted as the index meets them.
    """

    below   : int = 0
    files   : int = 0
    indexed : int = 0
    read    : int = 0
    repeats : int = 0
    unread  : int = 0

    def __add__(self, other: Tally) -> Tally:
        return Tally(*map(add, self, other))

    @property
    def cells(self) -> tuple[Text, ...]:
        """
        Writes each count with its thousands separated, a dash where it
        is none.
        """
        return tuple(
            Text(f"{count:,}" if count else NONE)
            for count in (
                self.files, self.read, self.below,
                self.repeats, self.unread, self.indexed
            )
        )


class Indexed:
    """
    What `scotch index games` prints once it has built the index: a row of
    counts for each section the files fall in and one for all of them, where
    the index went, then each game left out for an illegal move beside that
    move and each other note the reader kept. A console too narrow for the
    columns gets each section as a short list.
    """

    def __init__(
        self,
        directory : Path,
        floors    : dict[str, int],
        notes     : Sequence[str],
        tallies   : dict[str, Tally]
    ):
        self.directory = directory
        self.floors    = floors
        self.notes     = notes
        self.tallies   = tallies

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        room     = options.max_width - 10
        total    = sum(self.tallies.values(), Tally())
        left     = [found for note in self.notes if (found := reached(note))]
        other    = [note for note in self.notes if not reached(note)]
        sections = self.table(total)
        narrow   = not fits(
            console    = console,
            options    = options,
            renderable = sections,
            room       = room
        )

        yield gutter(
            (
                "sections",
                Group(
                    *(
                        self.listing(section, tally)
                        for section, tally in self.tallies.items()
                    )
                )
                if narrow
                else sections
            ),
            (
                "indexed",
                Text.assemble(
                    counted(total.indexed, "game"),
                    (" into ", PALETTE["mute"]),
                    place(self.directory)
                )
            ),
            *(
                [
                    (
                        "left out",
                        Group(
                            Text.assemble(
                                counted(len(left), "game"),
                                (
                                    " whose moves the reader cannot play\n",
                                    PALETTE["mute"]
                                )
                            ),
                            self.leftovers(
                                left,
                                console = console,
                                options = options,
                                room    = room
                            )
                        )
                    )
                ]
                if left else []
            ),
            *(
                [("other", Group(*(Text(note, PALETTE["alert"]) for note in other)))]
                if other else []
            )
        )

    @staticmethod
    def leftovers(
        left    : Sequence[tuple[str, str, str, str]],
        *,
        console : Console,
        options : ConsoleOptions,
        room    : int
    ) -> Table:
        """
        Lists each game with the move the reader found illegal in it, in
        columns where they fit in `room` cells and one to a line where not.
        """
        table = sheet(expand=True)
        table.add_column("game", no_wrap=True, style=PALETTE["light"])
        table.add_column("players", overflow="fold")
        table.add_column("move", justify="right", no_wrap=True, style=PALETTE["mute"])
        table.add_column(
            "illegal",
            no_wrap = True,
            style   = PALETTE["stored"] + PALETTE["strong"]
        )

        for row in left:
            table.add_row(*row)

        if fits(
            console    = console,
            options    = options,
            renderable = table,
            room       = room
        ):
            return table

        table = Table.grid(expand=True)
        table.add_column(overflow="fold")

        for game, players, number, move in left:
            table.add_row(Text(game, PALETTE["light"]))
            table.add_row(Text(f"  {players}"))
            table.add_row(
                Text.assemble(
                    ("  illegal ", PALETTE["mute"]),
                    (f"{number} ", PALETTE["mute"]),
                    (move, PALETTE["stored"] + PALETTE["strong"])
                )
            )

        return table

    def listing(self, section: str, tally: Tally) -> Table:
        """
        Lists a section's counts one to a line, its name above them and each
        count that is none left out.
        """
        table = Table.grid(expand=True)
        table.add_column(style=PALETTE["mute"])
        table.add_column(justify="right")
        table.add_row(Text(section, PALETTE["light"]))

        for label, count, style in (
            ("read", tally.read, ""),
            (f"below {self.floors.get(section)}", tally.below, PALETTE["mute"]),
            ("repeats", tally.repeats, PALETTE["mute"]),
            ("unread", tally.unread, PALETTE["stored"]),
            ("indexed", tally.indexed, PALETTE["strong"])
        ):
            if count or label in {"indexed", "read"}:
                table.add_row(label, Text(f"{count:,}", style))

        return table

    def table(self, total: Tally) -> Table:
        """
        Sets the counts of each section and of all of them in columns.
        """
        floors = set(self.floors.values())
        table  = sheet(expand=True)
        table.collapse_padding = True
        table.add_column("section", no_wrap=True, style=PALETTE["light"])

        for name, style in (
            ("files", PALETTE["mute"]),
            ("read", ""),
            (
                f"below {floors.pop()}" if len(floors) == 1 else "below floor",
                PALETTE["mute"]
            ),
            ("repeats", PALETTE["mute"]),
            ("unread", PALETTE["stored"]),
            ("indexed", PALETTE["strong"])
        ):
            table.add_column(name, justify="right", no_wrap=True, style=style)

        for section, tally in self.tallies.items():
            table.add_row(section, *tally.cells)

        table.add_row()
        table.add_row(
            *(Text(f"{cell}", PALETTE["strong"]) for cell in ("all", *total.cells))
        )

        return table


def code() -> str:
    """
    Digests the code a batch runs under, the crate's manifest, lockfile,
    and sources apart from `wasm.rs`, the modules of `scotch.games` and
    `scotch.index`, `scotch.sources.schemas`, and `uv.lock`, each read from
    the project's root, so a batch kept under one digest is never read as
    another's and a built extension, which two builds of one source do not
    share bytes in, never enters it.
    """
    base   = root()
    digest = sha256()
    paths  = {
        path
        for pattern in (
            "rust/Cargo.lock", "rust/Cargo.toml", "rust/src/*.rs",
            "src/scotch/games/*.py", "src/scotch/index/*.py",
            "src/scotch/sources/schemas.py", "uv.lock"
        )
        for path in base.glob(pattern)
    } - {base / "rust" / "src" / "wasm.rs"}

    for path in sorted(paths):
        digest.update(
            (
                path.relative_to(base)
                    .as_posix()
                    .encode()
            )
        )
        digest.update(path.read_bytes())

    return digest.hexdigest()


def fits(
    console    : Console,
    options    : ConsoleOptions,
    renderable : Table,
    room       : int
) -> bool:
    """
    Reads whether `renderable` holds every cell of its columns in `room`
    cells.
    """
    flat        = copy(renderable)
    flat.expand = False

    return Measurement.get(console, options.update_width(10_000), flat).maximum <= room


def games():
    """
    Reads the games of every file `scotch fetch games` downloaded into the
    `downloads` folder of the data directory, handing the files with no
    batch kept to a pool of threads that read each and return the folder
    they keep its batch in, and writes the index of them to its `index`
    folder beside a copy of the manifest the files were read under, writing
    them beside that folder first and replacing it only once every file is
    written, so a build cut off partway leaves the earlier index readable.
    Each file's games are kept under the `batches` folder of the data
    directory, in a folder named for the code that reads them, so a file
    whose bytes and floor are unchanged is read from there rather than
    parsed again, and a batch no file reads is removed. Files are parsed
    largest first and merged in the order `sources.toml` declares them, so
    a game several files repeat is indexed under the first, and a game rated
    below the floor `sources.toml` sets for its file's section, a game the
    reader records an error for, or one whose `Variant` tag names a variant
    other than standard chess is left out.

    Prints a bar for each section the files fall in while they are read,
    then for each section and for all of them the count of files, games
    read, games left below a floor where a section sets one, repeats of
    a game another file holds, games the reader could not read, and games
    indexed, the folder the index is written to, and each game left out for
    an illegal move with its file, its place there, its players, and the
    move, then each other note the reader kept. Exits nonzero where no file
    has been fetched, or naming each file to parse whose copy on disk no
    longer holds the bytes the manifest records.
    """
    settings = Settings()
    manifest = Manifest.read(settings.downloads)
    declared = Sources.read()
    sources  = [
        source
        for source in declared.sources
        if source.address in manifest.downloads
    ]

    if not sources:
        raise SystemExit(f"No file has been fetched under {settings.downloads}")

    folder = settings.batches / code()
    rows   = [
        (manifest.downloads[source.address].sha256, declared.floor(source), source)
        for source in sources
    ]
    paths = [
        Batch.kept(digest, floor, folder, source) for digest, floor, source in rows
    ]
    absent = [at for at, path in enumerate(paths) if not path.is_dir()]

    if stale := manifest.stale(settings.downloads, (sources[at] for at in absent)):
        raise SystemExit(
            "\n".join(
                (
                    "These files changed on disk since their fetch, which"
                    " `scotch fetch games` downloads again:",
                    *map(str, stale)
                )
            )
        )

    absent.sort(
        key     = lambda at: sources[at].path(settings.downloads).stat().st_size,
        reverse = True
    )

    out      = console()
    sections = dict.fromkeys(source.section for source in sources)
    progress = Progress(
        TextColumn(
            "{task.description}",
            style        = PALETTE["mute"],
            table_column = Column(min_width=max(map(len, sections)))
        ),
        BarColumn(
            bar_width      = None,
            complete_style = PALETTE["light"],
            finished_style = PALETTE["light"],
            style          = PALETTE["rule"]
        ),
        TextColumn("{task.completed}/{task.total} files", style=PALETTE["mute"]),
        console   = out,
        disable   = not out.is_terminal,
        expand    = True,
        transient = False
    )
    tasks = {
        section: progress.add_task(
            section,
            total = sum(source.section == section for source in sources)
        )
        for section in sections
    }

    with progress:
        for at, source in enumerate(sources):
            if at not in absent:
                progress.advance(tasks[source.section])

        with ThreadPoolExecutor() as pool:
            kept = pool.map(
                partial(Batch.cached, directory=settings.downloads, folder=folder),
                *zip(*(rows[at] for at in absent))
            )

            for at, path in zip(absent, kept):
                paths[at] = path
                progress.advance(tasks[sources[at].section])

    wanted = {*paths}

    for path in (*settings.batches.glob("*"), *folder.glob("*")):
        if path not in wanted and path != folder:
            rmtree(path) if path.is_dir() else path.unlink()

    batches = [
        Batch.scan(floor, path, source)
        for path, (_, floor, source) in zip(paths, rows)
    ]
    index   = PositionIndex.merge(batches)
    repeats = dict(
        (
            index.left.filter(col("reason") == "repeat")
                 .group_by("address")
                 .len()
                 .collect()
                 .iter_rows()
        )
    )
    tallies = {}

    for batch in batches:
        repeated = repeats.get(str(batch.source.address), 0)
        tallies[batch.source.section] = tallies.get(
            batch.source.section,
            Tally()
        ) + Tally(
            below   = batch.below,
            files   = 1,
            indexed = batch.held - repeated,
            read    = batch.games,
            repeats = repeated,
            unread  = batch.unread
        )

    part = settings.index.with_name(f"{settings.index.name}.part")
    rmtree(part, ignore_errors=True)
    index.write(part)
    manifest.write(part)
    out.print(
        Indexed(
            swapped(part, settings.index),
            declared.floors,
            [note for batch in batches for note in batch.notes],
            tallies
        )
    )


def reached(note: str) -> tuple[str, str, str, str] | None:
    """
    Reads the place, the players, the move number, and the move out of the
    note a batch keeps for a game left out for an illegal move, or nothing
    where the note names another problem.
    """
    if not (
        found := fullmatch(
            r"Left out game ([\d,]+) of (\S+), (.*?): illegal san: '(.+)' in"
            r" \S+ ([wb]) \S+ \S+ \d+ (\d+)",
            note
        )
    ):
        return None

    place, address, players, move, side, number = found.groups()

    return (
        f"{Origin(address=address, place=1).file}:{place}",
        players,
        f"{number}{'.' if side == 'w' else '...'}",
        move
    )


index_group = App(name="index")
index_group.command(games)
