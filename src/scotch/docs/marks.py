"""
Holds `Marks`, what the Marks page draws of the SVGs tracked under
`docs/assets/`, meaning the `Drawing` of each one, the `Stop` of each
place the site sets a mark, and the `Guide` of each length of the mark's
construction. The guides use the bounding boxes of the subpaths in both
halves of `mark.svg`.
"""

from collections.abc import Iterable, Iterator
from itertools       import batched
from pathlib         import Path
from pydantic        import BaseModel, computed_field
from re              import findall, search
from typing          import Literal, Self

from scotch.docs.tallies     import markdown
from scotch.identity.schemas import Identity


class Box(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The box one subpath's ink fills, in the units of its SVG, which count
    down the page from a baseline at 0.
    """

    bottom: int
    """
    The largest vertical coordinate the ink reaches.
    """

    left: int
    """
    The smallest horizontal coordinate the ink reaches.
    """

    right: int
    """
    The largest horizontal coordinate the ink reaches.
    """

    top: int
    """
    The smallest vertical coordinate the ink reaches.
    """

    @classmethod
    def around(cls, points: Iterable[tuple[float, float]]) -> Self:
        """
        Measures the box holding `points`, each side rounded to a whole
        unit.
        """
        across, down = zip(*points, strict=True)

        return cls(
            bottom = round(max(down)),
            left   = round(min(across)),
            right  = round(max(across)),
            top    = round(min(down))
        )


class Guide(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One length of the mark's construction, drawn on the mark between two
    ticks.
    """

    at: int
    """
    Where the line stands across its own direction.
    """

    axis: Literal["x", "y"]
    """
    The direction the length runs in.
    """

    end: int
    """
    Where the length ends along `axis`.
    """

    label: tuple[int, int]
    """
    Where the figure stands on the drawing.
    """

    name: str
    """
    The length's name.
    """

    note: str
    """
    What the length runs between.
    """

    owners: tuple[int, ...]
    """
    The place of each subpath the length measures, lit while it is drawn.
    """

    start: int
    """
    Where the length starts along `axis`.
    """

    anchor: Literal["end", "middle", "start"] = "middle"
    """
    The edge of the figure standing at `label`.
    """

    @computed_field
    @property
    def length(self) -> int:
        """
        Measures the length in the units of the SVG.
        """
        return self.end - self.start


class Stop(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One place the site sets a mark, at the size it sets it.
    """

    height: int
    """
    How tall the mark stands there, in pixels.
    """

    name: str
    """
    The mark's name.
    """

    sentence: str
    """
    Where it stands and what it holds.
    """

    width: int
    """
    How wide the mark stands there, in pixels.
    """


class Drawing(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    One tracked SVG, as its `viewBox` and the path data of each path it
    holds.
    """

    paths: tuple[str, ...]
    """
    The `d` attribute of each path, in the order the file holds them.
    """

    view: tuple[int, int, int, int]
    """
    The `viewBox`, as its left, its top, its width, and its height.
    """

    @property
    def boxes(self) -> list[Box]:
        """
        Measures the box of each subpath across every path of the drawing,
        in the order the file holds them.
        """
        return [Box.around(points) for path in self.paths for points in subpaths(path)]

    @property
    def guides(self) -> tuple[Guide, ...]:
        """
        Lays each length of the mark out from the boxes of its subpaths,
        held across its two rotational halves as the upper S bowl, the lower
        crown, the lower collar bar, the lower S bowl, the upper crown, and
        the upper collar bar.
        """
        upper, lower_crown, _, lower, upper_crown, upper_collar = self.boxes
        left   = min(upper.left, lower.left)
        bottom = max(upper.bottom, lower.bottom)

        return (
            Guide(
                at     = -850,
                axis   = "x",
                end    = max(upper.right, lower.right),
                label  = (322, -866),
                name   = "The S's width",
                note   = "From the bowl on the left to the bowl on the right",
                owners = (0, 3),
                start  = left
            ),
            Guide(
                anchor = "end",
                at     = -30,
                axis   = "y",
                end    = bottom,
                label  = (-44, -384),
                name   = "The S's height",
                note   = "From the top arc to the foot of the lower bowl",
                owners = (0, 3),
                start  = min(upper.top, lower.top)
            ),
            Guide(
                anchor = "start",
                at     = 650,
                axis   = "y",
                end    = bottom,
                label  = (664, 14),
                name   = "The drop under the baseline",
                note   = "How far the lower bowl passes the baseline",
                owners = (3,),
                start  = 0
            ),
            Guide(
                anchor = "end",
                at     = -384,
                axis   = "x",
                end    = left,
                label  = (-44, -344),
                name   = "The margin beside the ink",
                note   = "From the viewBox's edge to the ink",
                owners = (0,),
                start  = self.view[0]
            ),
            Guide(
                anchor = "start",
                at     = 322,
                axis   = "y",
                end    = lower_crown.bottom,
                label  = (664, -384),
                name   = "The kings' reach",
                note   = "From the top cross to the bottom cross, a half-turn apart",
                owners = (4, 1),
                start  = upper_crown.top
            ),
            Guide(
                at     = -800,
                axis   = "x",
                end    = upper_crown.right,
                label  = (322, -812),
                name   = "The crown, across",
                note   = "The widest span of a faceted crown",
                owners = (4,),
                start  = upper_crown.left
            ),
            Guide(
                anchor = "start",
                at     = 416,
                axis   = "y",
                end    = upper_crown.bottom,
                label  = (664, -596),
                name   = "The crown, up",
                note   = "From the top of the cross to the base of the crown",
                owners = (4,),
                start  = upper_crown.top
            ),
            Guide(
                anchor = "start",
                at     = -502,
                axis   = "x",
                end    = upper_collar.right,
                label  = (664, -492),
                name   = "The collar, across",
                note   = "The width of a detached beveled collar bar",
                owners = (5,),
                start  = upper_collar.left
            ),
            Guide(
                anchor = "start",
                at     = 416,
                axis   = "y",
                end    = upper_collar.bottom,
                label  = (664, -456),
                name   = "The collar, up",
                note   = "The height of a detached beveled collar bar",
                owners = (5,),
                start  = upper_collar.top
            )
        )

    def height(self, width: float) -> int:
        """
        Measures how tall the drawing stands at `width`, in whole units.
        """
        return round(width * self.view[3] / self.view[2])

    @classmethod
    def read(cls, path: Path) -> Self:
        """
        Reads the SVG at `path`.
        """
        svg = path.read_text(encoding="utf-8")

        return cls(
            paths = findall(r' d="([^"]+)"', svg),
            view  = search(r'viewBox="([^"]+)"', svg)[1].split()
        )

    def width(self, height: float) -> int:
        """
        Measures how wide the drawing stands at `height`, in whole units.
        """
        return round(height * self.view[2] / self.view[3])


class Marks(BaseModel, extra="forbid", frozen=True, use_attribute_docstrings=True):
    """
    The drawings the Marks page sets, beside each place they stand and each
    length of the mark.
    """

    guides: tuple[Guide, ...]
    """
    Each length of the mark, in the order the construction draws them.
    """

    lockup: Drawing
    """
    The lockup, holding the two-tone wordmark paths and the tagline's.
    """

    mark: Drawing
    """
    The display-cut mark, two rotational halves of three subpaths each.
    """

    mark_small: Drawing
    """
    The small-size optical cut of the mark for heights of 32 pixels and below.
    """

    stops: tuple[Stop, ...]
    """
    Each place a mark stands, from the narrowest to the widest.
    """

    wordmark: Drawing
    """
    The wordmark, holding the two-tone S and the accented letters beside it.
    """

    @property
    def lengths(self) -> str:
        """
        Writes a table of each length, measured in the units of the SVG.
        """
        return markdown(
            headers = ("Length", "Units", "Measured"),
            right   = False,
            rows    = (
                (guide.name, f"{guide.length}", guide.note) for guide in self.guides
            )
        )

    @property
    def sizes(self) -> str:
        """
        Writes a table of each place a mark stands and its size in pixels.
        """
        return markdown(
            headers = ("Mark", "Width", "Height", "Where"),
            right   = False,
            rows    = (
                (stop.name, f"{stop.width}", f"{stop.height}", stop.sentence)
                for stop in self.stops
            )
        )

    @classmethod
    def read(cls, root: Path) -> Self:
        """
        Reads the SVGs under `root` and measures each length from the mark's
        subpaths.
        """
        card = Identity().card
        lockup, mark, mark_small, wordmark = (
            Drawing.read(root / "docs/assets" / f"{name}.svg")
            for name in ("lockup", "mark", "mark-small", "wordmark")
        )

        return cls(
            guides     = mark.guides,
            lockup     = lockup,
            mark       = mark,
            mark_small = mark_small,
            stops      = (
                Stop(
                    height   = 16,
                    name     = "Favicon",
                    sentence = (
                        "The favicon is the small-size S cut at 16 pixels tall, "
                        "in the browser's tab."
                    ),
                    width = mark_small.width(16)
                ),
                Stop(
                    height   = 24,
                    name     = "Nav mark",
                    sentence = (
                        "The nav mark is the same small-size S cut at 24 pixels "
                        "tall, beside the site's name."
                    ),
                    width = mark_small.width(24)
                ),
                Stop(
                    height   = wordmark.height(384),
                    name     = "Wordmark",
                    sentence = (
                        "The front page sets the wordmark at 24rem wide, the "
                        "accented letters added beside the display-cut S."
                    ),
                    width = 384
                ),
                Stop(
                    height   = card.height // 3,
                    name     = "Link card",
                    sentence = (
                        "The drawing shows a link card at a third of its "
                        f"{card.width} by {card.height} pixels, with the wordmark "
                        f"at {card.width // 3 * card.wordmark // 100} of the "
                        f"drawing's {card.width // 3} and at "
                        f"{card.width * card.wordmark // 100} on the card, above "
                        "the section's name and the two games' rails."
                    ),
                    width = card.width // 3
                ),
                Stop(
                    height   = lockup.height(560),
                    name     = "Lockup",
                    sentence = (
                        "The drawing shows the lockup at 560 pixels wide, with the "
                        "tagline set under the wordmark and within its width."
                    ),
                    width = 560
                )
            ),
            wordmark = wordmark
        )


def cubic(
    far        : float,
    near_far   : float,
    near_start : float,
    start      : float,
    step       : float
) -> float:
    """
    Reads one coordinate of a cubic curve at `step`, a share of the way from
    `start` to `far` under the control points `near_start` and `near_far`.
    """
    rest = 1 - step

    return (
        rest ** 3 * start
        + 3 * rest ** 2 * step * near_start
        + 3 * rest * step ** 2 * near_far
        + step ** 3 * far
    )


def quadratic(far: float, near: float, start: float, step: float) -> float:
    """
    Reads one coordinate of a quadratic curve at `step`, a share of the way
    from `start` to `far` under the control point `near`.
    """
    return (1 - step) ** 2 * start + 2 * step * (1 - step) * near + step ** 2 * far


def subpaths(d: str) -> Iterator[list[tuple[float, float]]]:
    """
    Yields the points each subpath of the path data `d` passes through,
    reading the absolute `M`, `L`, `H`, `V`, `Q`, and `C` commands the
    tracked SVGs hold and sampling each curve at 64 steps.
    """
    points: list[tuple[float, float]] = []
    at = (0.0, 0.0)

    for command, numbers in findall(r"([CHLMQV])([^A-Z]*)", d):
        values = list(map(float, findall(r"-?[\d.]+", numbers)))

        if command == "M" and points:
            yield points
            points = []

        match command:
            case "C":
                drawn = []
                for first_x, first_y, second_x, second_y, far_x, far_y in batched(
                    values,
                    6
                ):
                    drawn += [
                        (
                            cubic(
                                far        = far_x,
                                near_far   = second_x,
                                near_start = first_x,
                                start      = at[0],
                                step       = step
                            ),
                            cubic(
                                far        = far_y,
                                near_far   = second_y,
                                near_start = first_y,
                                start      = at[1],
                                step       = step
                            )
                        )
                        for step in (count / 64 for count in range(1, 65))
                    ]
                    at = far_x, far_y
            case "H" : drawn = [(value, at[1]) for value in values]
            case "V" : drawn = [(at[0], value) for value in values]
            case "Q":
                drawn = []
                for near_x, near_y, far_x, far_y in batched(values, 4):
                    drawn += [
                        (
                            quadratic(
                                far   = far_x,
                                near  = near_x,
                                start = at[0],
                                step  = step
                            ),
                            quadratic(
                                far   = far_y,
                                near  = near_y,
                                start = at[1],
                                step  = step
                            )
                        )
                        for step in (count / 64 for count in range(1, 65))
                    ]
                    at = far_x, far_y
            case _: drawn = list(batched(values, 2))

        points += drawn
        at      = drawn[-1]

    yield points
