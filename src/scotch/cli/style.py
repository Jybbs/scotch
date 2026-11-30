"""
Holds what every command prints its output through: `PALETTE`, the styles
the output takes, `Width`, the widths a layout is set out for, `console`,
which reads the terminal's color support, `reference`, which writes where
a game was read from, `gutter`, the right-aligned labels the reports open
their parts on, and `plain`, which writes a renderable as the text a pipe
receives.
"""

from enum         import IntEnum
from re           import fullmatch
from rich.console import Console, RenderableType
from rich.style   import Style
from rich.table   import Table
from rich.text    import Text

from scotch.games.schemas import Origin
from scotch.index.schemas import RESULTS

PALETTE = {
    "accent"    : Style(bold=True, color="#756ac2"),
    "alert"     : Style(color="#cd4830"),
    "amber"     : Style(color="#937022"),
    "bright"    : Style(color="#757575"),
    "copper"    : Style(color="#9d6a3c"),
    "draw"      : Style(color="#178280"),
    "light"     : Style(color="#a06931"),
    "mute"      : Style(color="#777573"),
    "rule"      : Style(color="#767674"),
    "stored"    : Style(color="#8a723d"),
    "strong"    : Style(bold=True),
    "submitted" : Style(color="#4979a7")
}
"""
Each color's contrast against both pure white and pure black is at least
4.5 to 1, so a run in it reads on every light and dark terminal background
between them.
"""


class Width(IntEnum):
    """
    The narrowest console, in columns, that each layout is set out for,
    below which the next one down is.
    """

    MEDIUM = 60
    WIDE   = 100


def console() -> Console:
    """
    Opens a console on standard output, which reads the terminal's width
    and the colors it supports, turns color off where `NO_COLOR` is set, and
    writes no escape code where standard output is not a terminal.
    """
    return Console(highlight=False)


def gutter(*rows: tuple[str, RenderableType]) -> Table:
    """
    Sets each of `rows` out as a label right-aligned in a nine-cell column
    in the accent color, beside what it names, a blank line between them.
    """
    table = Table.grid(padding=(0, 1))
    table.add_column(justify="right", style=PALETTE["accent"], width=9)
    table.add_column()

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
