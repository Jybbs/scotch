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
from rich.box          import ROUNDED
from rich.console      import Console, ConsoleOptions, Group, RenderResult
from rich.padding      import Padding
from rich.panel        import Panel
from rich.table        import Table
from rich.text         import Text
from typing            import Annotated

from scotch.cli.boards      import Chessboard
from scotch.cli.settings    import Settings
from scotch.cli.style       import PALETTE, Width, console, moves, reference
from scotch.games.schemas   import Game
from scotch.index.schemas   import Answer, Holding, Reply
from scotch.index.tables    import PositionIndex
from scotch.sources.schemas import Manifest, Sources

SCORES = {"0-1": "0–1", "1-0": "1–0", "1/2-1/2": "½–½"}
"""
Each result as the card writes it, with an en dash.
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
    result, over the game's moves.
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
        title = Text.assemble(
            (tags["Event"], PALETTE["light"]),
            *(
                (f" {found}", PALETTE["light"])
                for found in (tags["Date"][:4],)
                if found.isdigit()
            ),
            *((" · " + eco, PALETTE["light"]) for eco in [tags.get("ECO", "")] if eco)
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
            Text.assemble((names[1], PALETTE["strong"]), " ♚")
        )

        if ratings := [tags.get("WhiteElo", ""), tags.get("BlackElo", "")]:
            card.add_row(
                Text(ratings[0], PALETTE["mute"]),
                "",
                Text(ratings[1], PALETTE["mute"])
            )

        count = ceil(len(self.game.moves) / 2)

        yield Panel(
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
            width          = min(options.max_width, 70)
        )
        yield Padding(moves(self.game.numbered(0, None)), (0, 1))


class Position:
    """
    What `scotch show position` prints for an `Answer`: the board at the
    position inside its frame beside the count of games reaching it and each
    move they played with how those games ended, then the newest games.
    """

    def __init__(self, answer: Answer):
        self.answer = answer

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        answer = self.answer
        board  = Board(answer.fen)
        count  = sum(reply.games for reply in (*answer.replies, answer.ended))
        narrow = options.max_width < Width.MEDIUM
        side   = options.max_width if narrow else options.max_width - 24
        bar    = max(10, min(36, side - 30))
        rows   = [
            *answer.replies,
            *([answer.ended] if answer.ended.games else [])
        ]
        shown  = rows[:7] if narrow else rows
        legend = Text.assemble(
            "move   games  ",
            ("■", PALETTE["bright"]),
            " 1-0 ",
            ("■", PALETTE["draw"]),
            " ½ ",
            ("■", PALETTE["copper"]),
            " 0-1",
            style = PALETTE["mute"]
        )
        reach = Text.assemble(
            (f"{count:,}", PALETTE["light"] + PALETTE["strong"]),
            f" {'game reaches' if count == 1 else 'games reach'} it"
        )
        table = Table.grid(padding=(0, 2))
        table.add_column(style=PALETTE["strong"])
        table.add_column(justify="right", style=PALETTE["light"])
        table.add_column()
        table.add_column(style=PALETTE["mute"])

        for reply in shown:
            table.add_row(
                reply.san,
                f"{reply.games:,}",
                *self.bar("███" if console.color_system else "█▒░", reply, bar)
            )

        right = Group(
            reach,
            Text(),
            *(
                (
                    legend, table,
                    *(
                        (Text(f"… {len(rows) - len(shown)} more", PALETTE["mute"]),)
                        if len(shown) < len(rows) else ()
                    )
                )
                if rows
                else ()
            )
        )
        frame = Group(
            Text(
                f"{'White' if board.turn == WHITE else 'Black'} to move",
                PALETTE["mute"]
            ),
            Chessboard(board)
        )

        if narrow:
            yield frame
            yield right
        else:
            beside = Table.grid(padding=(0, 3))
            beside.add_column()
            beside.add_column()
            beside.add_row(frame, right)
            yield beside

        if answer.games:
            yield Text("Newest first", PALETTE["mute"])
            games = Table.grid(padding=(0, 1))
            games.add_column(style=PALETTE["amber"], width=1)
            games.add_column(no_wrap=narrow)
            games.add_column()

            for found in answer.games:
                title = Text(found.players)

                if narrow:
                    games.add_row(
                        "◷",
                        Text.assemble(reference(found.origin), "\n  ", title)
                    )
                else:
                    games.add_row("◷", reference(found.origin), title)

            yield games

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


class Store:
    """
    What `scotch show store` prints for a `Holding`: the files declared,
    the first two and the last two where the list runs long, then the march
    of the store from its fetched files to its index to the command to run
    next, each step on a square of the board's e file.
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

        files = Table.grid()
        files.add_column()

        for entry in listed:
            if entry is None:
                files.add_row(Text(f"… {cut:,} more files", PALETTE["mute"]))
                continue

            name, download = entry
            files.add_row(
                Text.assemble(
                    (name, ""),
                    ("\n  " if narrow else "  ", ""),
                    (download.summary if download else "not fetched", PALETTE["mute"])
                )
            )

        if listed:
            yield files
            yield Text()

        march = Table.grid(padding=(0, 2))
        march.add_column(style=PALETTE["mute"])
        march.add_column(width=1)
        march.add_column(style=PALETTE["mute"])
        march.add_column()

        if held.fetched:
            march.add_row(
                "e2",
                "♙",
                "fetch",
                Text.assemble(
                    (f"{fetched:,}", PALETTE["light"] + PALETTE["strong"]),
                    (" of ", PALETTE["mute"]),
                    (f"{len(held.fetched):,}", PALETTE["light"] + PALETTE["strong"]),
                    " files"
                )
            )

        if held.held:
            march.add_row(
                "e4",
                "♙",
                "index",
                Text.assemble(
                    (f"{held.held[0]:,}", PALETTE["light"] + PALETTE["strong"]),
                    " games"
                )
            )
            march.add_row(
                "",
                "",
                "",
                Text.assemble(
                    (f"{held.held[1]:,}", PALETTE["light"] + PALETTE["strong"]),
                    " positions"
                )
            )
            march.add_row(
                "",
                "│",
                "",
                Text(
                    "built from the files as fetched"
                    if current
                    else "the files changed since it was built",
                    PALETTE["mute"]
                )
            )
        else:
            march.add_row(
                "e4",
                "♙",
                "index",
                Text(f"none built under {held.folder}", PALETTE["mute"])
            )

        march.add_row(
            "e8",
            Text("♕", PALETTE["light"] + PALETTE["strong"]),
            "next",
            Text(
                "scotch fetch games"
                if fetched < len(held.fetched)
                else "scotch match game <pgn>"
                if current
                else "scotch index games",
                PALETTE["strong"]
            )
        )

        yield march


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
