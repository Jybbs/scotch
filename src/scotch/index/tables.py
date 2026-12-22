"""
Holds `PositionIndex`, what a match reads, meaning the Apache Parquet table
of the stored games' tags beside the file of every position they reach and
their moves and the table of the games the fetched files hold that it leaves
out, and the `Batch` of games each fetched file holds, which `scotch index
games` merges into one index.
"""

from collections.abc    import Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib         import closing
from dataclasses        import dataclass, field
from functools          import partial
from hashlib            import blake2b, sha256
from importlib.metadata import version
from io                 import DEFAULT_BUFFER_SIZE
from itertools          import chain
from json               import dumps, loads
from pathlib            import Path
from polars             import __version__ as polars_version
from polars          import (
    DataFrame,
    LazyFrame,
    Schema,
    String,
    UInt8,
    col,
    concat,
    from_arrow,
    lit,
    read_parquet_schema,
    scan_parquet,
    struct
)
from polars.exceptions import ComputeError, SchemaError
from re                import fullmatch
from sqlite3           import Connection, connect
from struct            import pack
from tempfile          import TemporaryFile
from typing            import Any, Self
from zlib              import compress

from scotch.games         import readers
from scotch.games.boards  import STARTING_FEN
from scotch.games.schemas import Game, Origin
from scotch.index.schemas   import (
    Answer,
    GAMES,
    LEFT,
    Match,
    Note,
    REASONS,
    RESULTS,
    ROWS,
    RUNS,
    Reply,
    Span
)
from scotch.sources.schemas import Source
from scotch.sources.writers import locked, recovered, replaced, staged


@dataclass(frozen=True, kw_only=True)
class PositionIndex:
    """
    Holds the stored games' tags as the Polars `LazyFrame` `GAMES`
    declares, beside every position the games reach and their moves as
    the `readers.Positions` the crate maps from its file and each game the
    fetched files hold that the index leaves out, under the columns `LEFT`
    declares.
    """

    games     : LazyFrame
    positions : readers.Positions
    left      : LazyFrame = field(default_factory=lambda: LazyFrame(schema=LEFT))

    def answer(self, position: str, top: int) -> Answer:
        """
        Reads what the stored games did from `position`, a Forsyth–Edwards
        Notation (FEN) or a line of moves from the start or from the
        position a `FEN` tag pair ahead of them sets up, listing the newest
        `top` games reaching it.

        Raises:
            ValueError: Where a FEN stops short of its first four fields or
                        names no position, or where a line of moves carries
                        a problem, a word naming no move, or more past the
                        blank line or the result ending its moves.
        """
        fen, moves, fields = None, (), position.split()
        reached            = STARTING_FEN

        if fields and "/" in fields[0]:
            fen = reached = " ".join(fields)

            if len(fields) < 4:
                raise ValueError(
                    f"The FEN {position} stops short of its first four fields, the"
                    " placement, the side to move, the castling rights, and the"
                    " en passant square, which together name a position"
                )
        elif line := next(Game.parse(position), None):
            fen, moves = line.tags.get("FEN"), list(line.moves)
            reached    = line.at(len(moves)) if line.fens else reached
            problems   = (
                *line.problems,
                *(f"names no move: {word!r}" for word in readers.skipped(position)),
                *(("holds more past the end of its moves",) if readers.trails(
                    position
                ) else ())
            )

            if problems:
                raise ValueError(
                    "\n".join((f"Found problems in {position}:", *problems))
                )

        replies, ended, games = self.positions.tally(moves, fen, top)

        return Answer(
            ended   = Reply(outcomes=ended, san="end"),
            fen     = reached,
            games   = self.listed(games),
            replies = [Reply(outcomes=outcomes, san=san) for san, outcomes in replies]
        )

    def block(self, at: int, tagged: Connection) -> bytes:
        """
        Pairs a game piece with the JSON headers of its slots in order.
        """
        piece   = self.positions.part(False, at)
        headers = (
            (
                tagged.execute("SELECT tags FROM games WHERE game = ?", (number,))
                      .fetchone()
            )[0]
            for number in self.positions.numbers(at)
        )
        return b"".join(
            (
                len(piece).to_bytes(4, "little"),
                piece, b"[",
                b",".join(headers),
                b"]"
            )
        )

    def blocks(self) -> Iterator[bytes]:
        """
        Yields the compressed block of each game piece in order, reading its
        tags from a database on disk keyed by game number, since the order
        of the slots differs from the order of the rows. Only one batch
        of rows and a bounded queue of blocks being deflated need to fit
        in memory.
        """
        with closing(connect("")) as tagged, ThreadPoolExecutor() as pool:
            tagged.execute("CREATE TABLE games (game INTEGER PRIMARY KEY, tags BLOB)")
            tagged.executemany(
                "INSERT INTO games VALUES (?, ?)",
                (
                    (
                        row["game"],
                        dumps(self.headers(row), separators=(",", ":")).encode()
                    )
                    for frame in self.games.select(
                        "game",
                        "result",
                        "tags"
                    ).collect_batches(
                        chunk_size = 4096
                    )
                    for row in frame.iter_rows(named=True)
                )
            )
            yield from pool.map(
                partial(compress, level=9, wbits=-15),
                (self.block(at, tagged) for at in range(self.positions.pieces[1])),
                buffersize = 16
            )

    @classmethod
    def build(cls, games: Iterable[Game]) -> Self:
        """
        Builds the index from `games` in the order it yields them. A
        game whose `keys` hold none keeps its row in `games`, its errors
        included, and reaches no position.
        """
        return cls.number(cls.rows(games).lazy())

    @staticmethod
    def confirm(rows: DataFrame):
        """
        Checks that every set of rows sharing a `key` holds one set of
        `fen`, `moves`, `plies`, `roster`, and `variant` values, since the
        merge keeps one row of each such set as the repeats of one game.

        Raises:
            ValueError: Where two rows share a key and differ in a field.
        """
        fields  = struct("fen", "moves", "plies", "roster", "variant")
        clashes = (
            rows.lazy()
                .filter(col("key").is_duplicated())
                .group_by("key")
                .agg(fields.n_unique().alias("kinds"))
                .filter(col("kinds") > 1)
                .collect()
        )

        if clashes.height:
            raise ValueError(
                f"{clashes.height} keys are shared by different games"
            )

    @staticmethod
    def digested(
        fen     : str | None,
        moves   : bytes,
        roster  : Iterable[str],
        variant : str | None
    ) -> int:
        """
        Hashes the fields `keyed` names, given as their values.
        """
        digest = blake2b(digest_size=8)

        for part in (variant, *roster, fen, moves):
            data = (
                b"\0"
                if part is None
                else part if isinstance(part, bytes) else part.encode()
            )
            digest.update(len(data).to_bytes(4, "little"))
            digest.update(data)

        return int.from_bytes(digest.digest(), "little")

    def game(self, number: int) -> Game:
        """
        Reads back the stored game at `number` in the order the index holds
        them.
        """
        return self.listed([number])[0]

    @staticmethod
    def hashed(digest: Any, pieces: Iterable[bytes]) -> Iterator[bytes]:
        """
        Yields each of `pieces` after adding it to `digest`, so the file
        that writes them is hashed in the same pass.
        """
        for piece in pieces:
            digest.update(piece)

            yield piece

    @staticmethod
    def headers(row: Mapping[str, Any]) -> dict[str, str]:
        """
        Reads the tags of the stored game the row `row` of `games` holds,
        its `Result` read from the row's own column.
        """
        return {pair["name"]: pair["value"] for pair in row["tags"]} | {
            "Result": row["result"]
        }

    @staticmethod
    def keyed(game: Game) -> int:
        """
        Hashes the fields that tell two games apart, which are the `Variant`
        tag, the Seven Tag Roster, the `FEN` tag, and the mainline as
        `Game.encoded` writes it, each led by its length so no two games
        share the bytes hashed, into 64 bits.
        """
        return PositionIndex.digested(
            game.tags.get("FEN"),
            game.encoded,
            game.roster,
            game.tags.get("Variant")
        )

    def listed(self, numbers: Iterable[int]) -> list[Game]:
        """
        Reads back the stored game at each of `numbers`, in that order,
        through one filter on `game` that decodes only the row groups
        holding them.
        """
        numbers = list(numbers)
        rows    = (
            self.games.filter(col("game").is_in(numbers))
                .collect()
                .rows_by_key("game", include_key=True, named=True, unique=True)
        )

        return [
            Game(
                errors = row["errors"],
                moves  = self.positions.moves(row["game"]),
                origin = row["origin"],
                tags   = self.headers(row)
            )
            for row in map(rows.__getitem__, numbers)
        ]

    def match(self, submitted: Game) -> Match | None:
        """
        Finds the stored game sharing the longest unbroken run of positions
        with `submitted`, or `None` for a game reaching no position the
        index holds.
        """
        return next(iter(self.matches(submitted, top=1)), None)

    def matches(self, submitted: Game, top: int) -> tuple[Match, ...]:
        """
        Finds at most `top` stored games, each at its longest run with
        `submitted`, the longest first, then by the mean of the players'
        ratings from the highest, then by the one rating a game carries,
        then in the order the index holds the games.
        """
        (games, offsets, starts, lengths), ties = self.positions.best(
            submitted.keys,
            top
        )

        return tuple(
            Match(
                game      = game,
                span      = Span(length=length, offset=offset, start=start),
                submitted = submitted,
                ties      = ties
            )
            for game, offset, start, length in zip(
                self.listed(games),
                offsets,
                starts,
                lengths,
                strict = True
            )
        )

    @classmethod
    def merge(cls, batches: Iterable[Batch]) -> Self:
        """
        Builds the index from the games each batch lays out, in the order
        `batches` yields them, keeping a game several batches repeat once,
        in the first batch holding it, and recording each repeat beside
        the games each batch leaves out. Two games are the same where their
        Seven Tag Roster, the position they start from, and their moves are.
        """
        batches = list(batches)
        # `concat` raises on no frame, so an empty frame leads each list.
        rows = concat(
            (LazyFrame(schema=ROWS), *(batch.rows.lazy() for batch in batches))
        ).with_columns(first=col("key").is_first_distinct()).collect()

        cls.confirm(rows)

        return cls.number(
            (
                rows.filter("first")
                    .drop("first")
                    .lazy()
            ),
            left = concat(
                (
                    LazyFrame(schema=LEFT),
                    *(batch.omitted.lazy() for batch in batches),
                    rows.lazy()
                        .filter(~col("first"))
                        .select(
                            address = col("origin").struct.field("address"),
                            place   = col("origin").struct.field("place"),
                            reason  = lit("repeat", dtype=LEFT["reason"]),
                            dated   = "dated",
                            rating  = "rating"
                        )
                        .select(LEFT.names())
                )
            )
        )

    @classmethod
    def number(cls, rows: LazyFrame, left: LazyFrame | None = None) -> Self:
        """
        Numbers the games `rows` holds in order as the `game` column and
        splits them into the table of their tags and the file of their
        positions, beside the games `left` records as left out, or none.
        """
        frame = rows.with_row_index("game").collect()

        return cls(
            games     = frame.select(GAMES.names()).lazy(),
            left      = LazyFrame(schema=LEFT) if left is None else left,
            positions = readers.Positions.build(
                *(
                    column.to_list()
                    for column in frame.select(
                        "moves",
                        "fen",
                        "variant",
                        "standing",
                        "dated",
                        col("result").replace_strict(
                            RESULTS,
                            range(len(RESULTS)),
                            default      = len(RESULTS) - 1,
                            return_dtype = UInt8
                        ),
                        "positions"
                    )
                )
            )
        )

    @staticmethod
    def omitted(directory: Path) -> Path:
        """
        Names the Parquet file in `directory` holding the games the fetched
        files hold that the index leaves out.
        """
        return directory / "left.parquet"

    @staticmethod
    def path(directory: Path) -> Path:
        """
        Names the file in `directory` holding every position the stored
        games reach and their moves.
        """
        return directory / "positions.bin"

    def publish(self, directory: Path) -> Path:
        """
        Writes the index as the one file the site reads a piece at a time
        through range requests, into `directory` under a name hashed from
        its bytes, beside a `manifest.json` naming it and the bytes its head
        takes, and returns its path. The manifest is the commit point. Only
        the store named by its predecessor can be retired.

        The file opens on a head naming where each piece starts, then holds
        each key piece as `positions.bin` holds it, then each game piece
        as a block of raw DEFLATE holding the piece's length as 4 bytes in
        little-endian order, the piece, and the tags of each game it holds
        in the order of their slots as a JSON array.
        """
        directory.mkdir(exist_ok=True, parents=True)
        manifest = directory / "manifest.json"

        with staged(directory) as folder, TemporaryFile(dir=folder) as spool:
            sizes = [spool.write(block) for block in self.blocks()]
            spool.seek(0)
            head   = self.positions.rehead(sizes)
            pieces = chain(
                (head,),
                (self.positions.part(True, at) for at in range(
                    self.positions.pieces[0]
                )),
                iter(partial(spool.read, DEFAULT_BUFFER_SIZE), b"")
            )
            digest = sha256()
            store  = replaced(self.hashed(digest, pieces), folder / "store")
            path   = directory / f"{digest.hexdigest()[:16]}.bin"
            named  = replaced(
                [f"{dumps({"head": len(head), "store": path.name})}\n".encode()],
                folder / manifest.name
            )

            # No other writer can retire this store between the two renames.
            with locked(directory):
                previous = (
                    loads(manifest.read_bytes()).get("store")
                    if manifest.exists()
                    else None
                )
                created = not path.exists()
                store.replace(path)
                try:
                    named.replace(manifest)
                except OSError:
                    if created and named.exists():
                        path.unlink(missing_ok=True)
                    raise

                if isinstance(previous, str) and fullmatch(
                    r"[0-9a-f]{16}\.bin",
                    previous
                ):
                    retired = directory / previous
                    if (
                        retired != path
                        and retired.is_file()
                        and not retired.is_symlink()
                    ):
                        retired.unlink()

        return path

    @classmethod
    def read(cls, directory: Path) -> Self:
        """
        Scans the table of the stored games under `GAMES` and the table of
        the games left out under `LEFT`, which each file's own columns are
        held to first, and maps the file of their positions in `directory`.

        Raises:
            FileNotFoundError : Where a file is missing.
            SchemaError       : Where a file holds another layout.
        """
        def scanned(schema: Schema, table: Path) -> LazyFrame:
            """
            Binds the scan to the opened file before another build can
            replace its path, keeping the tags paired with the mapped moves.
            """
            if (found := read_parquet_schema(table)) != schema:
                raise SchemaError(f"{table} holds {found} rather than {schema}")

            with table.open("rb") as handle:
                return scan_parquet(handle, schema=schema)

        try:
            with recovered(directory):
                return cls(
                    games     = scanned(GAMES, cls.table(directory)),
                    left      = scanned(LEFT, cls.omitted(directory)),
                    positions = readers.Positions.read(cls.path(directory))
                )
        except (ComputeError, ValueError) as error:
            raise SchemaError(f"{directory}: {error}") from error

    def referenced(self, reference: str) -> Game | None:
        """
        Finds the stored game `reference` names as `<file>:<n>`, or `None`
        where the index holds no such game.
        """
        file, _, place = reference.rpartition(":")
        placed         = (
            self.games.filter(col("origin").struct.field("place").cast(String) == place)
                .select("game", "origin")
                .collect()
        )

        return next(
            (
                self.game(number)
                for number, origin in placed.iter_rows()
                if Origin(**origin).file == file
            ),
            None
        )

    @staticmethod
    def rows(games: Iterable[Game]) -> DataFrame:
        """
        Lays `games` out one row each under the columns `ROWS` declares,
        reading the `Result` tag the reader fills where a file leaves it
        out.
        """
        return DataFrame(
            [
                {
                    "dated"     : game.dated,
                    "errors"    : game.errors,
                    "fen"       : game.tags.get("FEN"),
                    "key"       : PositionIndex.keyed(game),
                    "moves"     : game.encoded,
                    "rating"    : game.rating,
                    "origin"    : game.origin.model_dump() if game.origin else None,
                    "plies"     : max(len(game.keys) - 1, 0),
                    "positions" : pack(f"<{len(game.keys)}Q", *game.keys),
                    "result"    : game.tags["Result"],
                    "roster"    : game.roster,
                    "standing"  : game.standing,
                    "tags"      : [
                        {"name": name, "value": value}
                        for name, value in game.tags.items()
                        if name != "Result"
                    ],
                    "variant"   : game.tags.get("Variant")
                }
                for game in games
            ],
            schema = ROWS
        )

    def runs(self, submitted: Game) -> DataFrame:
        """
        Finds every unbroken run of positions a stored game shares with
        `submitted`, along which the two games' plies advance together.

        Returns:
            One row per run under the columns `RUNS` declares, its stored
            `game` beside the fields of its `Span`, the longest first, then
            the game whose ratings rank highest, then the game the index holds
            first, then the earliest in `submitted`, then the earliest in the
            stored game.
        """
        return DataFrame(
            self.positions.runs(submitted.keys),
            orient = "col",
            schema = RUNS
        )

    def spans(self, game: int, submitted: Game) -> tuple[Span, ...]:
        """
        Lists every run the stored game numbered `game` shares with
        `submitted`, in the order `runs` ranks them.
        """
        return tuple(
            Span(**run)
            for run in (
                self.runs(submitted)
                    .filter(col("game") == game)
                    .drop("game")
                    .iter_rows(named=True)
            )
        )

    @staticmethod
    def table(directory: Path) -> Path:
        """
        Names the Parquet file in `directory` holding the stored games'
        tags.
        """
        return directory / "games.parquet"

    def write(self, directory: Path):
        """
        Writes the table of the stored games, the table of the games left
        out, and the file of their positions to `directory`, creating it
        where it is missing.
        """
        directory.mkdir(exist_ok=True, parents=True)

        with ThreadPoolExecutor() as pool:
            for written in (
                # A filter on `game` decodes one row group alone.
                pool.submit(
                    self.games.sink_parquet,
                    self.table(directory),
                    row_group_size = 4096
                ),
                pool.submit(self.left.sink_parquet, self.omitted(directory)),
                pool.submit(self.positions.write, self.path(directory))
            ):
                written.result()


@dataclass(frozen=True, kw_only=True)
class Batch:
    """
    The games the fetched file of `source` holds, those read with no problem
    and rated at or above the `floor` its section sets laid out as `rows`
    under the columns `ROWS` declares, each game rated below the floor
    or read with a problem recorded in `omitted` under the columns `LEFT`
    declares, and the problems of those games as structured `notes`. A batch
    read from its file holds both tables in memory, whereas one `scan` opens
    holds each as a lazy scan of the file that keeps it.
    """

    floor   : int
    notes   : tuple[Note, ...]
    omitted : DataFrame | LazyFrame
    rows    : DataFrame | LazyFrame
    source  : Source

    @property
    def below(self) -> int:
        """
        Counts the games the file holds rated below the floor.
        """
        return self.left("below")

    @property
    def games(self) -> int:
        """
        Counts the games the file holds, those laid out as rows and those
        left out.
        """
        return self.held + self.left(*REASONS.categories)

    @property
    def held(self) -> int:
        """
        Counts the games the file holds that the batch lays out as rows.
        """
        return (
            self.rows.lazy()
                .select(col("dated").len())
                .collect()
                .item()
        )

    @property
    def unread(self) -> int:
        """
        Counts the games the file holds that the reader recorded a problem
        for or whose `Variant` tag names a variant other than standard
        chess.
        """
        return self.left("unread", "variant")

    @classmethod
    def cached(
        cls,
        digest    : str,
        floor     : int,
        source    : Source,
        *,
        directory : Path,
        folder    : Path
    ) -> Path:
        """
        Names the folder `folder` keeps the batch of the file `source`
        declares in, under the SHA-256 `digest` of its bytes and the
        `floor`. Where it keeps none, reads the file fetched under
        `directory` through `read` and keeps the batch there, in a folder
        beside the one it names that it moves onto it once whole, so a read
        cut off partway keeps no batch.
        """
        kept = cls.kept(digest, floor, folder, source)

        if kept.is_dir():
            return kept

        batch = cls.read(directory, source, floor)
        with staged(kept) as part:
            batch.omitted.write_parquet(part / "omitted.parquet")
            batch.rows.write_parquet(part / "rows.parquet")
            (part / "notes.json").write_text(
                dumps([note.model_dump(mode="json") for note in batch.notes])
            )

            with locked(folder):
                if not kept.is_dir():
                    part.replace(kept)

        return kept

    @staticmethod
    def kept(digest: str, floor: int, folder: Path, source: Source) -> Path:
        """
        Names the folder under `folder` that keeps the batch of the file
        `source` declares, holding the bytes `digest` names, read at
        `floor`. The key includes the source address, the schemas and the
        versions of Scotch and Polars that produced the batch.
        """
        producer = (
            str(source.address),
            repr(ROWS),
            repr(LEFT),
            polars_version,
            version("scotch"),
            Note.model_json_schema()
        )
        key = sha256(dumps(producer, sort_keys=True).encode()).hexdigest()

        return folder / f"{key}-{digest}-{floor}"

    def left(self, *reasons: str) -> int:
        """
        Counts the games the file holds left out for any of `reasons`.
        """
        return (
            self.omitted.lazy()
                .select(col("reason").is_in(reasons).sum())
                .collect()
                .item()
        )

    @classmethod
    def read(cls, directory: Path, source: Source, floor: int = 0) -> Self:
        """
        Reads the games of the file `source` declares, fetched under
        `directory`, leaving out each game rated below `floor`, which keeps
        no moves, and each game whose `problems` hold anything.
        """
        laid  = []
        first = 1

        for text in source.texts(directory):
            part   = readers.rows(text, str(source.address), floor, first)
            first += part.games
            laid.append(part)

        address = str(source.address)

        return cls(
            floor = floor,
            notes = tuple(
                Note(
                    origin  = Origin(address=address, place=place),
                    players = players,
                    problem = problem
                )
                for part in laid
                for place, players, problems in part.notes
                for problem in problems
            ),
            omitted = concat(
                [
                    DataFrame(schema=LEFT),
                    *(
                        DataFrame(
                            {
                                "address" : [address] * len(places),
                                "dated"   : dates,
                                "place"   : places,
                                "rating"  : ratings,
                                "reason"  : [reason] * len(places)
                            },
                            schema = LEFT
                        )
                        for reason in ("below", "unread", "variant")
                        for part in laid
                        for places, dates, ratings in (getattr(part, reason),)
                    )
                ]
            ),
            rows = concat(
                [
                    DataFrame(schema=ROWS),
                    *(from_arrow(part.kept).struct.unnest().select(
                        ROWS.names()
                    ) for part in laid)
                ]
            ),
            source = source
        )

    @classmethod
    def scan(cls, floor: int, kept: Path, source: Source) -> Self:
        """
        Opens the batch the folder `kept` holds for the file `source`
        declares, read at `floor`, as a scan of each table.
        """
        return cls(
            floor = floor,
            notes = tuple(
                Note.model_validate(note) for note in loads(
                    (kept / "notes.json").read_bytes()
                )
            ),
            omitted = scan_parquet(kept / "omitted.parquet"),
            rows    = scan_parquet(kept / "rows.parquet"),
            source  = source
        )
