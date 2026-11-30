"""
Holds the `scotch show` commands, meaning `game`, which prints a stored game
as Portable Game Notation (PGN), `position`, which reports what the stored
games played from one position, and `store`, which reports what the store
holds. `show_group` registers them as the group the app imports by its path.
"""

from chess             import Board, WHITE
from cyclopts          import App, Parameter
from cyclopts.types    import PositiveInt
from math              import ceil
from polars.exceptions import SchemaError
from re                import match
from rich.box          import HEAVY, ROUNDED
from rich.console      import Console, ConsoleOptions, Group, RenderResult
from rich.panel        import Panel
from rich.table        import Table
from rich.text         import Text
from typing            import Annotated

from scotch.cli.boards   import Chessboard
from scotch.cli.settings import Settings
from scotch.cli.style       import (
    GUTTER, PALETTE, Width, colored, console, counted, event, figure, gutter, moves,
    place, players, reference, sheet
)
from scotch.games.schemas   import Game
from scotch.index.schemas   import Answer, Holding, Reply
from scotch.index.tables    import PositionIndex
from scotch.sources.schemas import Manifest, Sources

SCORES = {"0-1": "0–1", "1-0": "1–0", "1/2-1/2": "½–½"}
"""
Each result as the card writes it, with an en dash.
"""

FRAME = 21
"""
The columns the framed board takes, its 18 cells, its border, and the cell
of padding before them, which the frame gives up where fewer are left.
"""

BOARD = FRAME + 3
"""
The columns the framed board takes beside the replies, with the 3 between
them.
"""

PERCENT = 30
"""
The columns the replies need for the shares beside each bar, below which the
bar takes the width and the shares are left out.
"""

TABLE = 43
"""
The columns the replies take at the narrowest, whose legend is 15 wide over
the move, the games, and the shares.
"""

MINIMUM = 20
"""
The fewest games a move needs for its outcomes to draw as a bar, since the
share of a smaller count shifts with each game.
"""


class Card:
    """
    A stored game as `scotch show game` prints it in a terminal: a card
    naming the event, the opening, the players with their ratings and the
    result beside its length, over the game's moves, each in the gutter.
    """

    def __init__(self, game: Game):
        self.game = game

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        tags   = self.game.tags
        narrow = options.max_width < Width.MEDIUM
        names  = [
            tags[side].partition(",")[0] if narrow else tags[side]
            for side in ("White", "Black")
        ]
        count = ceil(len(self.game.moves) / 2)
        title = Text.assemble(
            event(self.game),
            *((" · " + eco, PALETTE["mute"]) for eco in [tags.get("ECO", "")] if eco)
        )
        card = Table.grid(expand=True)
        card.add_column()
        card.add_column(justify="center")
        card.add_column(justify="right")
        card.add_row(
            Text.assemble("♔ ", (names[0], PALETTE["strong"])),
            Text(
                SCORES.get(tags["Result"], tags["Result"]),
                PALETTE["light"] + PALETTE["strong"]
            ),
            Text.assemble((names[1], PALETTE["light"]), " ♚")
        )

        if all(elo := [tags.get("WhiteElo", ""), tags.get("BlackElo", "")]):
            card.add_row(
                Text(elo[0], PALETTE["mute"]),
                "",
                Text(elo[1], PALETTE["mute"])
            )

        panel = Panel(
            card,
            border_style = PALETTE["rule"],
            box          = ROUNDED,
            subtitle     = Text(
                f"{count} {'move' if count == 1 else 'moves'}",
                PALETTE["mute"]
            ),
            subtitle_align = "right",
            title          = title,
            title_align    = "left",
            width          = min(options.max_width - GUTTER, 70)
        )

        yield gutter(("game", panel), ("moves", moves(self.game.numbered(0, None))))


class Position:
    """
    What `scotch show position` prints for an `Answer`: the count of games
    reaching it beside the side to move, the board at the position beside
    each move they played with how those games ended, then the newest games.
    """

    def __init__(self, answer: Answer):
        self.answer = answer

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        answer  = self.answer
        board   = Board(answer.fen)
        count   = sum(reply.games for reply in (*answer.replies, answer.ended))
        narrow  = options.max_width < Width.MEDIUM
        beside  = options.max_width >= GUTTER + BOARD + TABLE
        fits    = beside or options.max_width - GUTTER >= TABLE
        room    = options.max_width - GUTTER - (BOARD if beside else 0)
        percent = room >= PERCENT
        bar     = max(15 if fits else 2, min(36, room - 28)) if percent else room - 15
        rows    = [
            *answer.replies,
            *([answer.ended] if answer.ended.games else [])
        ]
        shown = rows[:7] if narrow else rows
        table = sheet()
        table.add_column("move", style=PALETTE["strong"])
        table.add_column("games", justify="right", style=PALETTE["light"])
        key = Text.assemble(
            ("■", PALETTE["bright"]),
            " 1-0 ",
            ("■", PALETTE["draw"]),
            " ½ ",
            ("■", PALETTE["copper"]),
            " 0-1"
        )
        table.add_column(key if fits else "")

        if percent:
            table.add_column("%", style=PALETTE["mute"])

        for reply in shown:
            cells = self.bar("███" if colored(console) else "█▒░", reply, bar)
            table.add_row(
                reply.san,
                f"{reply.games:,}",
                *cells if percent else cells[:1]
            )

        reaches = Text.assemble(
            figure(count),
            f" {'game reaches' if count == 1 else 'games reach'} it"
        )
        replies = Group(
            *(
                (key,)
                if rows and not fits else ()
            ),
            *(
                (table,)
                if rows else ()
            ),
            *(
                (Text(f"… {len(rows) - len(shown)} more", PALETTE["mute"]),)
                if len(shown) < len(rows) else ()
            )
        )
        framed = Panel(
            Chessboard(board),
            border_style = PALETTE["light"],
            box          = HEAVY,
            expand       = False,
            padding      = (0, 0, 0, int(options.max_width - GUTTER >= FRAME)),
            title        = Text(
                f"{'White' if board.turn == WHITE else 'Black'} to move",
                PALETTE["mute"]
            )
        )
        parts = Table.grid(padding=(0, 3))
        parts.add_column()

        if beside:
            parts.add_column()
            parts.add_row(framed, Group(reaches, Text(), replies))
        else:
            parts.add_row(Group(framed, reaches, replies))

        yield gutter(
            ("position", parts),
            *[("newest", self.newest(narrow))] if answer.games else []
        )

    @staticmethod
    def bar(cells: str, reply: Reply, width: int) -> tuple[Text, Text]:
        """
        Draws how the games playing `reply`'s move ended, White's wins, the
        draws, and Black's wins as runs of the three characters of `cells`
        filling `width` beside each share as a whole number, or dots where
        too few games played it.
        """
        wins = reply.outcomes[:3]

        if reply.games < MINIMUM or not sum(wins):
            return Text("·" * width, PALETTE["rule"]), Text()

        return (
            Text.assemble(
                *(
                    (cell * run, PALETTE[name])
                    for cell, run, name in zip(
                        cells,
                        shares(wins, width),
                        ("bright", "draw", "copper")
                    )
                )
            ),
            Text("·".join(map(str, shares(wins, 100))))
        )

    def newest(self, narrow: bool) -> Table:
        """
        Lists the games reaching the position, each as its file and place
        beside its players, the players beneath where the console is narrow.
        """
        games = Table.grid(padding=(0, 2))
        games.add_column(no_wrap=not narrow, overflow="fold")

        if not narrow:
            games.add_column(overflow="fold")

        for found in self.answer.games:
            where = Text.assemble(("◷ ", PALETTE["amber"]), reference(found.origin))

            if narrow:
                games.add_row(Text.assemble(where, "\n  ", players(found)))
            else:
                games.add_row(where, players(found))

        return games


class Store:
    """
    What `scotch show store` prints for a `Holding`: the files declared, the
    first two and the last two where the list runs long, then how many of
    them are fetched, what the index holds, and the command to run next.
    """

    LONG = 5
    """
    The most files listed in full, which a longer list cuts to its first
    two and its last two.
    """

    def __init__(self, holding: Holding):
        self.holding = holding

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        held    = self.holding
        narrow  = options.max_width < Width.MEDIUM
        fetched = sum(download is not None for _, download in held.fetched)
        current = held.held is not None and not held.stale
        listed  = list(held.fetched)

        if len(listed) > self.LONG:
            cut    = len(listed) - 4
            listed = [*listed[:2], None, *listed[-2:]]

        files = Table.grid(padding=(0, 2))
        files.add_column(no_wrap=not narrow, overflow="fold")

        if not narrow:
            files.add_column(overflow="fold")

        for entry in listed:
            if entry is None:
                files.add_row(Text(f"… {cut:,} more files", PALETTE["mute"]))
                continue

            name, download = entry
            summary        = Text(
                download.summary if download else "not fetched",
                PALETTE["mute"]
            )

            if narrow:
                files.add_row(Text.assemble((name, PALETTE["light"]), "\n  ", summary))
            else:
                files.add_row(Text(name, PALETTE["light"]), summary)

        yield gutter(
            *(
                [
                    ("files", files),
                    (
                        "fetch",
                        self.march(
                            "♙",
                            "e2",
                            Text.assemble(
                                figure(fetched),
                                (" of ", PALETTE["mute"]),
                                figure(len(held.fetched)),
                                (
                                    f" file{'' if len(held.fetched) == 1 else 's'}",
                                    PALETTE["mute"]
                                )
                            )
                        )
                    )
                ]
                if listed else []
            ),
            (
                "index",
                self.march(
                    "♙",
                    "e4",
                    *(
                        (
                            counted(held.held[0], "game"),
                            counted(held.held[1], "position"),
                            Text(
                                "built from the files as fetched"
                                if current
                                else "the files changed since it was built",
                                PALETTE["mute"]
                            )
                        )
                        if held.held
                        else (
                            Text.assemble(
                                ("none built under ", PALETTE["mute"]),
                                place(held.folder)
                            ),
                        )
                    )
                )
            ),
            (
                "next",
                self.march(
                    Text("♕", PALETTE["light"] + PALETTE["strong"]),
                    "e8",
                    Text(
                        "scotch fetch games"
                        if fetched < len(held.fetched)
                        else "scotch match game <pgn>"
                        if current
                        else "scotch index games",
                        PALETTE["strong"]
                    )
                )
            )
        )

    @staticmethod
    def march(piece: str | Text, rank: str, *lines: Text) -> Table:
        """
        Sets one step of the march a store makes toward its next command:
        the square, the piece standing on it, and `lines` beside them, a bar
        drawn beneath the piece where `lines` runs past one.
        """
        step = Table.grid(padding=(0, 1))
        step.add_column(style=PALETTE["mute"])
        step.add_column(width=1)
        step.add_column()
        step.add_row(rank, piece, lines[0])

        for at, line in enumerate(lines[1:], 1):
            step.add_row("", "│" if at == len(lines) - 1 else "", line)

        return step


def game(reference: str):
    """
    Prints the stored game a `<file>:<n>` reference names as PGN, for any
    chess program to open, its tags then its mainline.

    Warns where the files changed since the index was built, and exits
    nonzero naming the problem where the index holds no such game, where no
    index has been built, or where the one built holds another layout.

    Args:
        reference: The stored game, as `scotch match game` names it.
    """
    if (found := Settings().opened().referenced(reference)) is None:
        raise SystemExit(f"No stored game is named {reference}")

    out = console()

    if out.is_terminal:
        out.print(Card(found))
    else:
        print(found.pgn)


def position(
    *position : Annotated[
        str,
        Parameter(
            allow_leading_hyphen = True,
            help                 = (
                "The Forsyth–Edwards Notation of the position or a line of moves from"
                " the start, quoted or not, the starting position where left out."
            )
        )
    ],
    top       : Annotated[
        PositiveInt, Parameter(help="The count of games to list, the newest first.")
    ] = 20
):
    """
    Reports what the stored games played from one position.

    Prints how many stored games reach it, each move they played from it
    with how many games played it and how those games ended, the games
    ending at the position under `end`, and then the games themselves,
    newest first, each named as `<file>:<n>`. A game reaching the position
    twice counts once, under the move it played from its first reach. A
    line of moves is read as PGN, so it may hold move numbers, comments,
    annotation marks, and a result beside its moves.

    Warns where the files changed since the index was built, and exits
    nonzero naming the problem where a token opening on a hyphen names no
    option, where a Forsyth–Edwards Notation names no position or stops
    short of its first four fields, since a placement alone would read as
    white to move with no castling rights, where a line of moves holds an
    illegal move, a word naming no move, a `(` or a `{` never closed, a `(`
    before any move, a `)` with none open, or more past the blank line or
    the result ending its moves, where no index has been built, or where the
    one built holds another layout.
    """
    for token in position:
        if match(r"-+[^-\s]", token):
            raise SystemExit(f"Unknown option: {token}")

    try:
        console().print(Position(Settings().opened().answer(" ".join(position), top)))
    except ValueError as error:
        raise SystemExit(str(error))


def shares(counts: tuple[int, ...], whole: int) -> list[int]:
    """
    Divides `whole` among `counts` in proportion, by the largest remainders,
    so the parts sum to `whole`.
    """
    total = sum(counts)
    parts = [whole * count // total for count in counts]
    spare = sorted(
        range(len(counts)),
        key     = lambda at: whole * counts[at] % total,
        reverse = True
    )

    for at in spare[: whole - sum(parts)]:
        parts[at] += 1

    return parts


def store():
    """
    Reports what the store holds.

    Prints each file `sources.toml` declares with its size and fetch date,
    the games and positions the index holds, whether the files have changed
    since the index was built from them, and the command to run next.
    """
    settings = Settings()
    manifest = Manifest.read(settings.downloads)

    try:
        positions = PositionIndex.read(settings.index).positions
    except FileNotFoundError, SchemaError:
        held = None
    else:
        held = (positions.games, positions.positions)

    console().print(
        Store(
            Holding(
                fetched = tuple(
                    (source.file, manifest.downloads.get(source.address))
                    for source in Sources.read().sources
                ),
                folder = settings.index,
                held   = held,
                stale  = held is not None and settings.stale
            )
        )
    )


show_group = App(name="show")
show_group.command(game)
show_group.command(position)
show_group.command(store)
