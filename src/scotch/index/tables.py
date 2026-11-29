"""
Holds `PositionIndex`, what a match reads, meaning the Apache Parquet table
of the stored games' tags beside the file of every position they reach and
their moves and the table of the games the fetched files hold that it leaves
out, and the `Batch` of games each fetched file holds, which `scotch index
games` merges into one index.
"""

from chess              import Move
from collections.abc    import Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses        import dataclass, field
from functools          import partial
from hashlib            import blake2b, sha256
from json               import dumps, loads
from pathlib            import Path
from polars          import (
    DataFrame,
    LazyFrame,
    String,
    UInt8,
    col,
    concat,
    lit,
    read_parquet_schema,
    scan_parquet,
    struct
)
from polars.exceptions import ComputeError, SchemaError
from shutil            import rmtree
from typing            import Any, Self
from zlib              import compress

from scotch.games         import readers
from scotch.games.schemas import Game, Origin
from scotch.index.schemas   import (
    Answer,
    GAMES,
    LEFT,
    Match,
    RESULTS,
    ROWS,
    RUNS,
    Reply,
    Span,
    counted
)
from scotch.sources.schemas import Source
from scotch.sources.writers import replaced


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

        if fields and "/" in fields[0]:
            fen = " ".join(fields)

            if len(fields) < 4:
                raise ValueError(
                    f"The FEN {position} stops short of its first four fields, the"
                    " placement, the side to move, the castling rights, and the"
                    " en passant square, which together name a position"
                )
        elif line := next(Game.parse(position), None):
            fen, moves = line.tags.get("FEN"), [move.uci() for move in line.moves]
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
            games   = self.listed(games),
            replies = [Reply(outcomes=outcomes, san=san) for san, outcomes in replies]
        )

    def block(self, at: int, *, tagged: Mapping[int, Mapping[str, Any]]) -> bytes:
        """
        Compresses the game piece `at` as a block of raw DEFLATE holding
        the piece's length as 4 bytes in little-endian order, the piece,
        and the tags of each game it holds in the order of their slots as a
        JSON array.
        """
        return compress(
            b"".join(
                (
                    len(piece := self.positions.part(False, at)).to_bytes(
                        4,
                        "little"
                    ),
                    piece,
                    dumps(
                        [self.headers(
                            tagged[number]
                        ) for number in self.positions.numbers(at)],
                        separators = (",", ":")
                    ).encode()
                )
            ),
            level = 9,
            wbits = -15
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

    @staticmethod
    def laid(address: str, part: Any) -> DataFrame:
        """
        Lays out the games `readers.rows` read with no problem, as `part`,
        one row each under the columns `ROWS` declares, the file they came
        from named `address`.
        """
        tags = [[] for _ in part.place]

        for row, name, value in zip(*part.tags):
            tags[row].append({"name": name, "value": value})

        return DataFrame(
            {
                "dated"    : part.dated,
                "errors"   : [[] for _ in part.place],
                "fen"      : part.fen,
                "key"      : list(
                    map(
                        PositionIndex.digested,
                        part.fen,
                        part.moves,
                        part.roster,
                        part.variant_tag
                    )
                ),
                "moves"    : part.moves,
                "origin"   : [
                    {"address": address, "place": place} for place in part.place
                ],
                "plies"    : part.plies,
                "rating"   : part.rating,
                "result"   : part.result,
                "roster"   : part.roster,
                "standing" : part.standing,
                "tags"     : tags,
                "variant"  : part.variant_tag
            },
            schema = ROWS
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
                moves  = map(Move.from_uci, self.positions.moves(row["game"])),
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
                        "plies",
                        "fen",
                        "variant",
                        "standing",
                        "dated",
                        col("result").replace_strict(
                            RESULTS,
                            range(len(RESULTS)),
                            default      = len(RESULTS) - 1,
                            return_dtype = UInt8
                        )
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
        takes, and returns its path. Each file lands through `replaced`, and
        the files of the store `directory` held before are removed only once
        the new `manifest.json` names the new file, so a reader finds the
        earlier store or the new one whole.

        The file opens on a head naming where each piece starts, then holds
        each key piece as `positions.bin` holds it, then each game piece
        as a block of raw DEFLATE holding the piece's length as 4 bytes in
        little-endian order, the piece, and the tags of each game it holds
        in the order of their slots as a JSON array.
        """
        tagged = (
            self.games.select("game", "result", "tags")
                .collect()
                .rows_by_key("game", named=True, unique=True)
        )
        with ThreadPoolExecutor() as pool:
            blocks = list(
                pool.map(
                    partial(self.block, tagged=tagged),
                    range(self.positions.pieces[1])
                )
            )

        head   = self.positions.rehead(list(map(len, blocks)))
        pieces = [
            head,
            *map(
                partial(self.positions.part, True),
                range(self.positions.pieces[0])
            ),
            *blocks
        ]
        digest = sha256()
        path   = replaced(
            self.hashed(digest, pieces),
            directory / "store.part"
        ).replace(directory / f"{digest.hexdigest()[:16]}.bin")
        manifest = replaced(
            [f"{dumps({"head": len(head), "store": path.name})}\n".encode()],
            directory / "manifest.json"
        )

        for file in directory.iterdir():
            if file not in {manifest, path}:
                file.unlink()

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
        games, left = (
            (cls.table(directory), GAMES),
            (cls.omitted(directory), LEFT)
        )

        try:
            for table, schema in (games, left):
                if (found := read_parquet_schema(table)) != schema:
                    raise SchemaError(f"{table} holds {found} rather than {schema}")

            positions = readers.Positions.read(cls.path(directory))
        except (ComputeError, ValueError) as error:
            raise SchemaError(f"{directory}: {error}") from error

        return cls(
            games     = scan_parquet(games[0], schema=GAMES),
            left      = scan_parquet(left[0], schema=LEFT),
            positions = positions
        )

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
                    "dated"    : game.dated,
                    "errors"   : game.errors,
                    "fen"      : game.tags.get("FEN"),
                    "key"      : PositionIndex.keyed(game),
                    "moves"    : game.encoded,
                    "rating"   : game.rating,
                    "origin"   : game.origin.model_dump() if game.origin else None,
                    "plies"    : max(len(game.keys) - 1, 0),
                    "result"   : game.tags["Result"],
                    "roster"   : game.roster,
                    "standing" : game.standing,
                    "tags"     : [
                        {"name": name, "value": value}
                        for name, value in game.tags.items()
                        if name != "Result"
                    ],
                    "variant"  : game.tags.get("Variant")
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

    def written(self, directory: Path) -> str:
        """
        Writes the count of games the index holds beside `directory`, as
        `scotch index games` prints it once it writes the index there.
        """
        return f"Indexed {counted(self.positions.games)} into {directory}"


@dataclass(frozen=True, kw_only=True)
class Batch:
    """
    The games the fetched file of `source` holds, those read with no problem
    and rated at or above the `floor` its section sets laid out as `rows`
    under the columns `ROWS` declares, each game rated below the floor
    or read with a problem recorded in `omitted` under the columns `LEFT`
    declares, and the line naming each problem of a game left out for a
    report as `notes`. A batch read from its file holds both tables in
    memory, whereas one `scan` opens holds each as a lazy scan of the file
    that keeps it.
    """

    floor   : int
    notes   : tuple[str, ...]
    omitted : DataFrame | LazyFrame
    rows    : DataFrame | LazyFrame
    source  : Source

    @property
    def below(self) -> int:
        """
        Counts the games the file holds rated below the floor.
        """
        return (
            self.omitted.lazy()
                .select((col("reason") == "below").sum())
                .collect()
                .item()
        )

    @property
    def summary(self) -> str:
        """
        Writes the count of games read from the file beside the count left
        below its floor where it has one, then one line for each problem of
        a game left out naming its place in the file and its players.
        """
        count = counted(
            sum(
                (
                    frame.lazy()
                         .select(col("dated").len())
                         .collect()
                         .item()
                )
                for frame in (self.omitted, self.rows)
            )
        )
        floor = f", {self.below:,} left below {self.floor}" if self.floor else ""

        return "\n".join(
            (f"Read {count} from {self.source.address}{floor}", *self.notes)
        )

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
        part  = kept.with_name(f"{kept.name}.part")
        rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        batch.omitted.write_parquet(part / "omitted.parquet")
        batch.rows.write_parquet(part / "rows.parquet")
        (part / "notes.json").write_text(dumps(batch.notes))

        part.replace(kept)

        return kept

    @staticmethod
    def kept(digest: str, floor: int, folder: Path, source: Source) -> Path:
        """
        Names the folder under `folder` that keeps the batch of the file
        `source` declares, holding the bytes `digest` names, read at
        `floor`, which carries the address the batch's rows and notes name.
        """
        address = sha256(str(source.address).encode()).hexdigest()

        return folder / f"{address}-{digest}-{floor}"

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
            part   = readers.rows(text, floor, first)
            first += part.games
            laid.append(part)

        address = str(source.address)

        return cls(
            floor = floor,
            notes = tuple(
                f"Left out game {place:,} of {address}, {players}: {problem}"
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
                    *(PositionIndex.laid(address, part) for part in laid)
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
            floor   = floor,
            notes   = tuple(loads((kept / "notes.json").read_bytes())),
            omitted = scan_parquet(kept / "omitted.parquet"),
            rows    = scan_parquet(kept / "rows.parquet"),
            source  = source
        )
