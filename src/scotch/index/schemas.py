"""
Holds the records a command reads a match or a position through:

- `Span`, the positions two games share
- `Match`, what a `PositionIndex` finds for a submitted game
- `Export`, what `scotch match game --json` writes for the Viewer
- `Answer`, what `scotch show position` prints for a position
- `Holding`, what `scotch show store` prints for the store

The Polars schemas sit beside them, meaning `GAMES`, the index's Parquet
table of stored games, built from the type and the meaning `COLUMNS`
gives each column, `ROWS`, the games `PositionIndex.rows` lays out before
the index numbers them, `LEFT`, the games a fetched file holds that the
index leaves out, each under one of the `REASONS`, and `RUNS`, the runs
`PositionIndex.runs` finds.
"""

from base64             import urlsafe_b64encode
from importlib.metadata import metadata
from pathlib            import Path
from polars             import Binary, Enum, Int64, List, Schema, String, Struct, UInt16, UInt32, UInt64
from pydantic           import BaseModel, NonNegativeInt, PositiveInt
from re                 import fullmatch
from typing             import Self
from zlib               import compress

from scotch.games.schemas    import Game, Origin
from scotch.imports.metadata import addresses
from scotch.sources.schemas  import Download

COLUMNS = {
    "game"   : (UInt32, "The game's place in the index's order, from 0"),
    "errors" : (List(String), "Each error the reader recorded"),
    "origin" : (
        Struct({"address": String, "place": UInt32}),
        "The address of the file the game was read from and its place there,"
        " counting from 1, as `Origin` holds them"
    ),
    "plies"  : (
        UInt16, "The count of the mainline's plies, whose positions the index keys"
    ),
    "result" : (String, "The `Result` tag"),
    "tags"   : (
        List(Struct({"name": String, "value": String})),
        "Every other tag pair, each as a `name` and a `value`"
    )
}
GAMES = Schema({name: dtype for name, (dtype, _) in COLUMNS.items()})
ROWS  = Schema(
    {
        **{name: dtype for name, dtype in GAMES.items() if name != "game"},
        # The `Date` tag as `Game.dated` reads it
        "dated": UInt32,
        # The `FEN` tag
        "fen": String,
        # The 64-bit hash `PositionIndex.keyed` sets
        "key": UInt64,
        # The higher rating `Game.rating` reads
        "rating": UInt32,
        # The mainline as `Game.encoded` writes it
        "moves": Binary,
        # The key of each position the mainline reaches, each as 8 little-endian
        # bytes, the first being the position the game starts from
        "positions": Binary,
        # The values of the Seven Tag Roster, as `Game.roster` reads them
        "roster": List(String),
        # The rank `Game.standing` gives the game
        "standing": UInt16,
        # The `Variant` tag
        "variant": String
    }
)
# `REASONS` names why the index leaves a game out, meaning a repeat of a game
# a file declared earlier holds, a rating under its section's floor, a problem
# reading its moves, or a variant other than standard chess, and `LEFT` holds
# one row per game left out, by its file's address and its place there.
REASONS = Enum(("repeat", "below", "unread", "variant"))
LEFT    = Schema(
    {
        "address" : String,
        "dated"   : ROWS["dated"],
        "place"   : UInt32,
        "rating"  : ROWS["rating"],
        "reason"  : REASONS
    }
)
RUNS = Schema(
    [
        ("game", GAMES["game"]),
        ("offset", Int64),
        ("start", Int64),
        ("length", UInt32)
    ]
)
# The order `readers.Positions` counts outcomes in.
RESULTS = ("1-0", "1/2-1/2", "0-1", "*")


class Holding(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    What the store holds, as `scotch show store` reports it.
    """

    fetched: tuple[tuple[str, Download | None], ...]
    """
    Each file `sources.toml` declares, by its name, beside its download, or
    `None` where it has not been fetched.
    """

    folder: Path
    """
    The folder the index is read from.
    """

    held: tuple[NonNegativeInt, NonNegativeInt] | None
    """
    The count of games and of positions the index holds, or `None` where no
    index in this layout has been built.
    """

    stale: bool
    """
    Whether a fetch since the index was built recorded other bytes for the
    files than the ones the index was read from.
    """


class Note(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One diagnostic from the reader. Player names and the origin stay
    separate from the error even when they contain punctuation from it.
    """

    origin: Origin
    """
    The address of the game's file and the game's place in it.
    """

    players: str
    """
    The two players' names as the line prints them.
    """

    problem: str
    """
    The error the reader recorded for the game.
    """

    def __str__(self) -> str:
        """
        Writes the line `scotch index games` prints for the game.
        """
        return (
            f"Left out game {self.origin.place:,} of {self.origin.address}, "
            f"{self.players}: {self.problem}"
        )

    @property
    def illegal(self) -> tuple[str, str, str, str] | None:
        """
        Reads the illegal move and its number from the reader's error.
        """
        found = fullmatch(
            r"illegal san: '(.+)' in \S+ ([wb]) \S+ \S+ \d+ (\d+)",
            self.problem
        )
        if not found:
            return None

        move, side, number = found.groups()
        return (
            f"{self.origin.file}:{self.origin.place:,}",
            self.players,
            f"{number}{'.' if side == 'w' else '...'}",
            move
        )


class Reply(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One move the stored games played from a position, beside how the games
    playing it ended.
    """

    outcomes: tuple[NonNegativeInt, ...]
    """
    The count of games ending in each result `RESULTS` names, in that order.
    """

    san: str
    """
    The move in Standard Algebraic Notation (SAN).
    """

    @property
    def games(self) -> int:
        """
        Counts the games playing the move.
        """
        return sum(self.outcomes)


class Side(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One game of a match as the Viewer reads it.
    """

    headers: frozendict[str, str]
    """
    The value of each tag pair keyed by its name.
    """

    moves: tuple[str, ...]
    """
    The moves of the mainline in Standard Algebraic Notation (SAN).
    """

    placements: tuple[str, ...]
    """
    The piece placement of each position from the start, one more than the
    moves.
    """

    @classmethod
    def from_game(cls, game: Game) -> Self:
        """
        Reads the headers, the moves, and the placements of `game`.
        """
        return cls(headers=game.tags, moves=game.sans, placements=game.placements)


class Span(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The unbroken run of positions two games share, along which the submitted
    game's ply and the stored game's ply advance together.
    """

    length: PositiveInt
    """
    The number of positions the run holds.
    """

    offset: int
    """
    The stored game's ply minus the submitted game's ply, the same at every
    position of the run.
    """

    start: NonNegativeInt
    """
    The submitted game's ply at the first position of the run.
    """

    @property
    def stored(self) -> range:
        """
        Lists the stored game's plies along the run.
        """
        return range(self.start + self.offset, self.start + self.offset + self.length)

    @property
    def submitted(self) -> range:
        """
        Lists the submitted game's plies along the run.
        """
        return range(self.start, self.start + self.length)


class Answer(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    What the stored games did from one position, each game reaching it
    counted once.
    """

    ended: Reply
    """
    The games ending at the position, under the name `end`.
    """

    fen: str
    """
    The position the games are counted from, in Forsyth–Edwards Notation
    (FEN).
    """

    games: tuple[Game, ...]
    """
    The newest games reaching the position, the newest first.
    """

    replies: tuple[Reply, ...]
    """
    Each move the games played from the position, the most played first.
    """


class Match(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A stored game beside the longest unbroken run of positions it shares
    with a submitted game.
    """

    game: Game
    """
    The stored game.
    """

    span: Span
    """
    The run of positions the stored game shares with the submitted game.
    """

    submitted: Game
    """
    The submitted game.
    """

    ties: NonNegativeInt
    """
    The number of stored games, past the first the index ranks for the
    submitted game, sharing a run as long as that first game's.
    """

    @property
    def parting(self) -> str | None:
        """
        Writes the move the stored game played from the last position the
        two games share behind its move number, or `None` where the stored
        game ends there.
        """
        return self.game.numbered(self.span.stored[-1]) or None

    @property
    def played(self) -> str | None:
        """
        Writes the move the submitted game played from the last position
        the two games share behind its move number, or `None` where the
        submitted game ends there.
        """
        return self.submitted.numbered(self.span.submitted[-1]) or None

    def continuation(self, plies: int | None = None) -> str:
        """
        Writes the stored game's moves from the last position the two games
        share, at most `plies` of them, behind the game's result where they
        reach its end.
        """
        ply = self.span.stored[-1]

        return " ".join(
            filter(
                None,
                (
                    self.game.numbered(ply, plies),
                    self.game.tags["Result"]
                    if plies is None or ply + plies >= len(self.game.moves)
                    else None
                )
            )
        )


class Export(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    A submitted game beside the stored game it matched, as the Viewer reads
    it from JSON.
    """

    submitted: Side
    """
    The submitted game.
    """

    span: Span | None = None
    """
    The run of positions the two games share, left empty where no stored
    game shares a position with the submitted game.
    """

    stored: Side | None = None
    """
    The stored game, left empty where no stored game shares a position with
    the submitted game.
    """

    ties: NonNegativeInt = 0
    """
    The count of other stored games sharing a run as long as the stored
    game's, 0 where none does or where no stored game shares a position.
    """

    @property
    def link(self) -> str:
        """
        Writes the address of the Viewer with the export in its fragment,
        as the JSON deflated into a ZLIB stream and encoded in unpadded
        base64url, so a browser opens the match without a file and sends a
        server none of it.
        """
        packed = urlsafe_b64encode(
            compress(self.model_dump_json().encode()),
            padded = False
        )

        homepage = addresses(metadata("scotch"))["Homepage"]
        return f"{homepage}/viewer#match={packed.decode()}"

    @classmethod
    def from_match(cls, match: Match | None, submitted: Game) -> Self:
        """
        Reads `submitted` and the stored game `match` holds beside the games
        tied with it, leaving the stored side and the span empty and the
        ties at 0 where `match` is `None`.
        """
        if match is None:
            return cls(submitted=Side.from_game(submitted))

        return cls(
            span      = match.span,
            stored    = Side.from_game(match.game),
            submitted = Side.from_game(submitted),
            ties      = match.ties
        )
