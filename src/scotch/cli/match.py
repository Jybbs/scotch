"""
Holds the `scotch match` commands, meaning `game`, which matches one game of
a Portable Game Notation (PGN) file or of standard input against the index
of stored games and prints how the stored game continued, and `games`, which
matches every game a file holds. `match_group` registers them as the group
the app imports by its path.
"""

from cyclopts       import App, Parameter
from cyclopts.types import ExistingFile, NonNegativeInt, PositiveInt
from pathlib        import Path
from rich.console   import Console, ConsoleOptions, Group, RenderResult
from rich.style     import Style
from rich.table     import Table, box
from rich.text      import Text
from sys            import stdin
from typing         import Annotated

from scotch.cli.boards    import Chessboard
from scotch.cli.settings  import Settings
from scotch.cli.style     import PALETTE, Width, console, gutter, moves, reference
from scotch.games.schemas import Game
from scotch.index.schemas import Export, Match

STORED_SQUARE    = "#917113"
SUBMITTED_SQUARE = "#4a79a8"


class Pairing:
    """
    One game of a file as `scotch match games` prints it: the game's place
    in its file beside its players, a row of dots standing for the positions
    it reaches beside how many of them it shares with the stored game
    closest to it, and that stored game or the problem beneath.
    """

    def __init__(
        self,
        file      : str,
        match     : Match | None,
        place     : int,
        scale     : int,
        submitted : Game
    ):
        self.file      = file
        self.match     = match
        self.place     = place
        self.scale     = scale
        self.submitted = submitted

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        game   = self.submitted
        narrow = options.max_width < Width.MEDIUM
        stored = self.match.game if self.match else None
        shared = f"{self.match.span.length}" if self.match else "0"
        yield Text.assemble(
            (f"{self.file}:{self.place}", PALETTE["light"]),
            "  ",
            f"{game.tags['White']} – {game.tags['Black']}"
        )

        if game.problems:
            count = Text(
                f"unreadable after {self.positions}{' positions' if narrow else ''}",
                PALETTE["alert"]
            )
            note = Text(", ".join(game.problems), PALETTE["alert"])
            tail = Text("×", PALETTE["alert"] + PALETTE["strong"])
        else:
            count = Text(
                f"{shared} of {self.positions} positions{' shared' if narrow else ''}",
                PALETTE["stored"] + PALETTE["strong"] if stored else PALETTE["mute"]
            )
            note = (
                Text.assemble(
                    reference(stored.origin),
                    "  ",
                    f"{stored.tags['White']} – {stored.tags['Black']}",
                    (
                        ", parts at move"
                        f" {game.at(self.match.span.submitted[-1]).fullmove_number}",
                        PALETTE["mute"]
                    )
                )
                if stored
                else Text("no stored game shares a position", PALETTE["mute"])
            )
            tail = Text()

        room = options.max_width - (0 if narrow else len(count) + 2)
        dots = Text(
            "·" * max(1, round(self.positions * room / self.scale)),
            PALETTE["rule"]
        ) + tail

        if narrow:
            yield dots
            yield count
        else:
            line = Table.grid(expand=True)
            line.add_column(ratio=1)
            line.add_column(justify="right", no_wrap=True)
            line.add_row(dots, count)
            yield line

        below = Table.grid(padding=(0, 1))
        below.add_column(style=PALETTE["rule"], width=1)
        below.add_column()
        below.add_row("└", note)
        yield below

    @property
    def positions(self) -> int:
        """
        Counts the positions the game reaches before its moves end or the
        reader meets a problem.
        """
        return len(self.submitted.moves) + 1


"""
The colors of the squares the submitted game and the stored game move to from
the position where they part, whose contrast against a white piece and a
black piece is at least 4.5 to 1.
"""


class Report:
    """
    What `scotch match game` prints for a match: the stored game, the
    positions it shares, the board where the two games part with the move
    each played from it, the stored game's moves from there, the stored
    games tied with it, and the next closest games.
    """

    def __init__(
        self,
        match   : Match,
        closest : tuple[Match, ...] = (),
        plies   : int | None        = None
    ):
        self.closest = closest
        self.match   = match
        self.plies   = plies

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        match, span = self.match, self.match.span
        narrow      = options.max_width < Width.MEDIUM
        wide        = options.max_width >= Width.WIDE
        pad         = max(len(move) for move, _, _ in self.moves) + 2
        beside      = Text("\n").join(
            Text.assemble((move.ljust(pad), style), (name, PALETTE["mute"]))
            for move, name, style in self.moves
        )
        board = Chessboard(
            match.submitted.at(span.submitted[-1]),
            {
                move.to_square: color
                for game, ply, color in (
                    (match.submitted, span.submitted[-1], SUBMITTED_SQUARE),
                    (match.game, span.stored[-1], STORED_SQUARE)
                )
                for move in game.moves[ply : ply + 1]
            }
        )
        parts = Table.grid(padding=(0, 4))
        parts.add_column()

        if narrow:
            parts.add_row(Group(board, Text(), beside))
        else:
            parts.add_column()
            parts.add_row(board, Text("\n\n\n") + beside)

        rows = [
            ("stored", self.stored(narrow=narrow, wide=wide)),
            ("shares", self.shares()),
            ("parts", parts),
            ("continues", self.continuation),
            ("ties", self.tied(narrow))
        ]

        if self.closest and not narrow:
            rows.append(("next", self.nearby(narrow, wide)))

        yield gutter(*rows)

        if self.closest and narrow:
            yield Text()
            yield self.nearby(narrow, wide)

    @property
    def continuation(self) -> Text:
        """
        Writes the stored game's moves from the last position the two games
        share.
        """
        return moves(self.match.continuation(self.plies), bold=True)

    @property
    def moves(self) -> tuple[tuple[str, str, Style], tuple[str, str, Style]]:
        """
        Names the move each game played from the last position the two share
        beside the game, or that the game ends there, and the color that
        game takes.
        """
        match = self.match

        return (
            (match.played or "ends", "submitted", PALETTE["submitted"]),
            (match.parting or "ends", "stored", PALETTE["stored"])
        )

    def lines(self) -> tuple[str, ...]:
        """
        Writes each part of the report as one line of text, the board of the
        parting position standing as the move each game played from it.
        """
        stored, shares, tied = self.stored(wide=True), self.shares(), self.tied(False)

        return (
            f"stored {stored.plain}",
            f"shares {shares.plain}",
            "parts " + ", ".join(f"{move} {name}" for move, name, _ in self.moves),
            f"continues {self.continuation.plain}",
            f"ties {tied.plain}"
        )

    def nearby(self, narrow: bool, wide: bool) -> Table:
        """
        Lists the next closest games, each beside its players where the
        console is not narrow, its event where it is wide, and the positions
        its run holds.
        """
        table = Table(
            border_style = PALETTE["rule"],
            box          = box.SIMPLE_HEAD,
            header_style = PALETTE["accent"],
            pad_edge     = False,
            show_edge    = False
        )
        table.add_column("game", no_wrap=True, style=PALETTE["light"])

        if not narrow:
            table.add_column("players", no_wrap=True, overflow="ellipsis")

        if wide:
            table.add_column("event", style=PALETTE["mute"])

        table.add_column("run", justify="right", style=PALETTE["strong"])

        for match in self.closest:
            tags = match.game.tags
            table.add_row(
                reference(match.game.origin),
                *[f"{tags['White']} vs. {tags['Black']}"] if not narrow else [],
                *[f"{tags['Event']} {year(match.game)}".rstrip()] if wide else [],
                str(match.span.length)
            )

        return table

    def shares(self) -> Text:
        """
        Writes the count of positions the two games share beside the plies
        of each game the run spans.
        """
        span   = self.match.span
        plural = span.length > 1

        return Text.assemble(
            (
                f"{span.length} {'positions' if plural else 'position'}",
                PALETTE["strong"]
            ),
            (", plies " if plural else ", ply ", PALETTE["mute"]),
            (
                f"{span.submitted[0]}–{span.submitted[-1]}"
                if plural
                else str(span.submitted[0]),
                PALETTE["submitted"]
            ),
            (" and ", PALETTE["mute"]),
            (
                f"{span.stored[0]}–{span.stored[-1]}" if plural else str(
                    span.stored[0]
                ),
                PALETTE["stored"]
            )
        )

    def stored(self, *, wide: bool, narrow: bool = False) -> Text:
        """
        Writes the stored game as its file and place, its players, and its
        event and year, on one line where the console is wide.
        """
        game = self.match.game

        return Text.assemble(
            reference(game.origin),
            "  " if wide else "\n",
            (game.tags["White"], PALETTE["strong"]),
            ("\nvs. " if narrow else " vs. ", PALETTE["mute"]),
            (game.tags["Black"], PALETTE["light"]),
            "  " if wide else "\n",
            game.tags["Event"],
            *[(f" {year(game)}", PALETTE["mute"])] if year(game) else []
        )

    def tied(self, narrow: bool) -> Text:
        """
        Writes the count of other stored games sharing a run as long.
        """
        ties = self.match.ties
        word = "others" if narrow and ties != 1 else "other"
        unit = "" if narrow else " stored game" if ties == 1 else " stored games"

        return Text.assemble(
            (f"{ties:,}", PALETTE["strong"]),
            (
                f" {word}{unit} share{'s' if ties == 1 else ''}"
                f" all {self.match.span.length}",
                PALETTE["mute"]
            )
        )


def game(
    pgn    : Annotated[
        Path,
        Parameter(
            allow_leading_hyphen = True,
            help = "The PGN file holding the game, or - for standard input."
        )
    ],
    *,
    chosen : Annotated[
        PositiveInt | None,
        Parameter(
            help = "The game to match, counting from 1, where the file holds several.",
            name = "--game"
        )
    ] = None,
    json   : Annotated[
        Path | None,
        Parameter(
            allow_leading_hyphen = True,
            help                 = (
                "The file the match is written to as JSON, or - to print the JSON"
                " alone."
            )
        )
    ] = None,
    link   : Annotated[
        bool, Parameter(help="Prints the address of the Viewer opening the match.")
    ] = False,
    plies  : Annotated[
        PositiveInt | None,
        Parameter(help="The most plies of the stored game's continuation to print.")
    ] = None,
    top    : Annotated[
        NonNegativeInt,
        Parameter(help="The count of further stored games to list after the match.")
    ] = 0
):
    """
    Finds the stored game sharing the longest unbroken run of positions with
    one game of a PGN file.

    Prints the stored game as `<file>:<n>` beside its players, event, and
    date, the plies the two games share, the Forsyth–Edwards Notation of the
    position where they part with the move each played from it, the stored
    game's moves from there through its result, and the count of other
    stored games sharing a run as long, or a line saying no stored game
    shares a position with it. Stored games tied on the run rank by the mean
    of their players' ratings, highest first, then by the one rating a game
    carries, then in the order the index holds them.

    Reads the index from the `index` folder of the data directory, which is
    `.cache/data` under the project's root unless the `[tool.scotch]` table
    of its `pyproject.toml` or the `SCOTCH_DATA` variable moves it, and
    warns where a fetch since the index was built recorded other bytes for
    the files than the ones the index was read from.

    Exits nonzero naming the problem where the file cannot be read, holds
    no game, holds several with none chosen, or holds fewer than the one
    chosen, where reading the game recorded an error, such as a move illegal
    in the position it was played from or a `FEN` tag setting up a position
    no game reaches, where its `Variant` tag names a variant other than
    standard chess, where `--json` names a path opening on a hyphen other
    than `-`, or where no index has been built or the one built holds
    another layout.
    """
    if json and json != Path("-") and str(json).startswith("-"):
        raise SystemExit(f"Unknown option: {json}")

    try:
        submitted = (
            Game.chosen(
                Game.parse(stdin.buffer.read().decode(errors="replace")),
                "standard input",
                chosen
            )
            if pgn == Path("-")
            else Game.chosen(Game.read(pgn), pgn, chosen)
        )
    except OSError as error:
        raise SystemExit(f"Cannot read {pgn}: {error.strerror}")
    except ValueError as error:
        raise SystemExit(str(error))

    found  = Settings().opened().matches(submitted, top=top + 1)
    export = (
        Export.from_match(found[0] if found else None, submitted)
        if json or link
        else None
    )

    if json == Path("-"):
        print(export.model_dump_json(indent=2))
        return

    if found:
        console().print(Report(found[0], tuple(found[1:]), plies))
    else:
        print("No stored game shares a position with this game")

    if link:
        print(export.link)

    if json:
        json.parent.mkdir(exist_ok=True, parents=True)
        json.write_text(export.model_dump_json(indent=2) + "\n", encoding="utf-8")


def games(pgn: ExistingFile):
    """
    Matches every game of a PGN file against the index of stored games.

    Prints one line per game, naming it as `<file>:<n>` beside the stored
    game closest to it as `scotch match game` ranks them, or saying no
    stored game shares a position with it. Where reading a game recorded an
    error, or its `Variant` tag names a variant other than standard chess,
    its line holds the problem in place of a match, and the rest of the
    report still prints.

    Warns where the files changed since the index was built, and exits
    nonzero naming the problem where the file cannot be read or holds
    no game, where no index has been built, or where the one built holds
    another layout.

    Args:
        pgn: The PGN file holding the games.
    """
    try:
        read = Game.read(pgn)
    except OSError as error:
        raise SystemExit(f"Cannot read {pgn}: {error.strerror}")

    index = Settings().opened()
    read  = list(read)

    if not read:
        raise SystemExit(f"Found no game in {pgn}")

    out   = console()
    scale = max(len(submitted.moves) + 1 for submitted in read)

    for place, submitted in enumerate(read, start=1):
        if place > 1:
            out.print()

        out.print(
            Pairing(
                file      = pgn.name,
                match     = None if submitted.problems else index.match(submitted),
                place     = place,
                scale     = scale,
                submitted = submitted
            )
        )


def year(game: Game) -> str:
    """
    Reads the year of the game's `Date` tag, or nothing where it holds none.
    """
    return found if (found := game.tags["Date"][:4]).isdigit() else ""


match_group = App(name="match")
match_group.command(game)
match_group.command(games)
