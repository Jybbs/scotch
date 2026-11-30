"""
Holds what every command prints its output through: `PALETTE`, the styles
the output takes, `Width`, the widths a layout is set out for, `colored`,
which reads whether a console writes color, `console`, which reads the
terminal's color support, `reference`, which writes where a game was read
from, `gutter`, the right-aligned labels the reports open their parts
on, `counted`, `event`, `figure`, `place`, and `players`, which write the
counts, events, paths, and players every report names, `sheet`, the headed
table the reports list rows in, and `plain`, which writes a renderable as
the text a pipe receives.
"""

from enum         import IntEnum
from pathlib      import Path
from re           import fullmatch
from rich.console import Console, RenderableType
from rich.style   import Style
from rich.table   import Table, box
from rich.text    import Text

from scotch.games.schemas import Game, Origin
from scotch.index.schemas import RESULTS

PALETTE = {
    "accent"    : Style(bold=True, color="#7768c5"),
    "alert"     : Style(color="#cd4840"),
    "amber"     : Style(color="#9f6b00"),
    "bright"    : Style(color="#757575"),
    "copper"    : Style(color="#b55c46"),
    "draw"      : Style(color="#168380"),
    "light"     : Style(color="#ac633a"),
    "mute"      : Style(color="#777573"),
    "rule"      : Style(color="#777573"),
    "stored"    : Style(color="#857506"),
    "strong"    : Style(bold=True),
    "submitted" : Style(color="#3678b8")
}
"""
Each color's contrast against both pure white and pure black is at least
4.5 to 1, so a run in it reads on every light and dark terminal background
between them.
"""


GUTTER = 10
"""
The columns a gutter takes, its nine-cell label and the cell beside it.
"""


class Width(IntEnum):
    """
    The narrowest console, in columns, that each layout is set out for,
    below which the next one down is.
    """

    MEDIUM = 60
    WIDE   = 100


def colored(console: Console) -> bool:
    """
    Reads whether `console` writes color, which `NO_COLOR` turns off while
    it keeps the color system.
    """
    return console.color_system is not None and not console.no_color


def console() -> Console:
    """
    Opens a console on standard output, which reads the terminal's width
    and the colors it supports, turns color off where `NO_COLOR` is set, and
    writes no escape code where standard output is not a terminal.
    """
    return Console(highlight=False)


def counted(count: int, noun: str) -> Text:
    """
    Writes `count` bold beside `noun`, dimmed, with an s added where `count`
    is not 1.
    """
    return Text.assemble(
        figure(count),
        (f" {noun}{'' if count == 1 else 's'}", PALETTE["mute"])
    )


def event(game: Game) -> Text:
    """
    Writes the game's event beside the year of its `Date` tag, dimmed, and
    nothing for the year where the tag holds none.
    """
    return Text.assemble(
        game.tags["Event"],
        *[(f" {found}", PALETTE["mute"])] if (found := year(game)) else []
    )


def figure(count: int) -> Text:
    """
    Writes `count` with thousands separators, bold.
    """
    return Text(f"{count:,}", PALETTE["strong"])


def gutter(*rows: tuple[str, RenderableType]) -> Table:
    """
    Sets each of `rows` out as a label right-aligned in a nine-cell column
    in the accent color, beside what it names, a blank line between them.
    """
    table = Table.grid(padding=(0, 1))
    table.add_column(justify="right", style=PALETTE["accent"], width=9)
    table.add_column(overflow="fold")

    for at, (label, body) in enumerate(rows):
        if at:
            table.add_row()

        table.add_row(label, body)

    return table


def moves(text: str, *, bold: bool = False) -> Text:
    """
    Writes the moves of `text`, a line of SAN behind its move numbers and
    maybe a result, each of White's in the terminal's color or bold, each
    of Black's in the light color, the move numbers dimmed, and the result
    bold.
    """
    out   = Text()
    white = True
    ours  = PALETTE["strong"] if bold else Style()

    for token in text.split():
        if token in RESULTS:
            out.append(f"{token} ", PALETTE["light"] + PALETTE["strong"])
            continue

        if found := fullmatch(r"(\d+)(\.(?:\.\.)?)(.*)", token):
            white = found[2] == "."
            out.append(f"{found[1]}{found[2]}{' ' if white else ''}", PALETTE["mute"])
            token = found[3]

        if token:
            out.append(f"{token} ", ours if white else PALETTE["light"])
            white = not white

    out.rstrip()

    return out


def place(location: Path) -> Text:
    """
    Writes a path in the light color.
    """
    return Text(str(location), PALETTE["light"])


def players(game: Game, *, narrow: bool = False) -> Text:
    """
    Writes the players of `game`, White bold, `vs.` dimmed, and Black in the
    light color, on two lines where `narrow`.
    """
    return Text.assemble(
        (game.tags["White"], PALETTE["strong"]),
        ("\nvs. " if narrow else " vs. ", PALETTE["mute"]),
        (game.tags["Black"], PALETTE["light"])
    )


def reference(origin: Origin | None) -> Text:
    """
    Writes the `<file>:<n>` an `Origin` names, its colon in the rule color,
    and nothing for a game read from no file.
    """
    if origin is None:
        return Text()

    return Text.assemble(
        (origin.file, PALETTE["light"]),
        (":", PALETTE["rule"]),
        (str(origin.place), PALETTE["light"])
    )


def sheet(*, expand: bool = False) -> Table:
    """
    Opens a table of rows under a header in the accent color, a rule beneath
    it and no frame.
    """
    return Table(
        border_style = PALETTE["rule"],
        box          = box.SIMPLE_HEAD,
        expand       = expand,
        header_style = PALETTE["accent"],
        pad_edge     = False,
        show_edge    = False
    )


def year(game: Game) -> str:
    """
    Reads the year of the game's `Date` tag, or nothing where it holds none.
    """
    return found if (found := game.tags["Date"][:4]).isdigit() else ""


def plain(renderable: RenderableType, width: int = Width.WIDE) -> str:
    """
    Writes `renderable` as the text a pipe receives at `width` columns,
    leaving no trailing space.
    """
    page = Console(
        color_system   = None,
        force_terminal = False,
        highlight      = False,
        width          = width
    )

    with page.capture() as capture:
        page.print(renderable)

    return "\n".join(line.rstrip() for line in capture.get().splitlines())
