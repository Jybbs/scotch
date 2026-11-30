"""
Pins the records describing a match, meaning the `Side` each game becomes
for the Viewer, the plies a `Span` covers in each game, the move where
the two games of a `Match` part, and the `Export` the Viewer reads and the
address opening it there.
"""

from base64           import urlsafe_b64decode
from common.games     import line
from pydantic         import ValidationError
from pytest           import mark, param, raises
from syrupy.assertion import SnapshotAssertion
from urllib.parse     import urlsplit
from zlib             import decompress

from scotch.docs.project  import Project
from scotch.index.schemas import Export, Match, Side, Span


def test_a_link_opens_the_export_on_the_homepage_with_it_in_the_fragment():
    """
    Asserts that the address of an export names the Viewer at the homepage
    the manifest declares and holds the export's JSON in its `match`
    fragment field, as a ZLIB stream in unpadded base64url, leaving the
    query empty so no request carries any of it.
    """
    export           = Export.from_match(None, line("e4", "e5"))
    parts            = urlsplit(export.link)
    field, _, packed = parts.fragment.partition("=")

    assert f"{parts.scheme}://{parts.netloc}" == Project.installed().homepage
    assert (parts.path, parts.query, field) == ("/viewer", "", "match")
    assert "=" not in packed
    assert Export.model_validate_json(
        decompress(urlsafe_b64decode(packed))
    ) == export


@mark.parametrize(
    "fields",
    [
        param({"length": 0, "offset": 0, "start": 0}, id="no-position"),
        param({"length": 1, "offset": 0, "start": -1}, id="negative-start")
    ]
)
def test_a_span_refuses_a_run_no_game_holds(fields: dict[str, int]):
    """
    Asserts that a span holding no position or starting before the submitted
    game's first ply raises `ValidationError`.
    """
    with raises(ValidationError):
        Span(**fields)


@mark.parametrize(
    ("length", "parting"),
    [
        param(4, "2...Nc6", id="stored-game-goes-on"),
        param(5, None, id="stored-game-ends")
    ]
)
def test_the_parting_move_is_the_stored_games_next_move(
    length  : int,
    parting : str | None
):
    """
    Asserts that the move where two games part is the one the stored game
    played from the last position the two share, and `None` where the stored
    game ends there.
    """
    game  = line("e4", "e5", "Nf3", "Nc6")
    match = Match(
        game      = game,
        span      = Span(length=length, offset=0, start=0),
        submitted = game,
        ties      = 0
    )

    assert match.parting == parting


@mark.parametrize(
    ("length", "played"),
    [
        param(3, "2. Nf3", id="submitted-game-goes-on"),
        param(4, None, id="submitted-game-ends")
    ]
)
def test_the_played_move_is_the_submitted_games_next_move(
    length : int,
    played : str | None
):
    """
    Asserts that the move the submitted game played where the two part is
    the one it played from the last position the two share, and `None` where
    the submitted game ends there, and that the position before both is
    written in FEN.
    """
    match = Match(
        game      = line("e4", "e5", "Nf3", "Nc6"),
        span      = Span(length=length, offset=0, start=0),
        submitted = line("e4", "e5", "Nf3"),
        ties      = 0
    )

    assert match.played == played
    assert match.before == match.submitted.at(length - 1).fen()


@mark.parametrize(
    ("plies", "continuation"),
    [
        param(None, "2...Nc6 3. Bb5 1-0", id="to-the-end"),
        param(1, "2...Nc6", id="cut-short"),
        param(2, "2...Nc6 3. Bb5 1-0", id="exactly-to-the-end"),
        param(9, "2...Nc6 3. Bb5 1-0", id="past-the-end")
    ]
)
def test_a_continuation_runs_to_the_stored_games_result_unless_cut_short(
    continuation : str,
    plies        : int | None
):
    """
    Asserts that the continuation holds the stored game's moves from the
    last position the two share behind its result, and that `plies` cuts it
    short and leaves the result out where the moves stop before the game's
    end.
    """
    match = Match(
        game      = line("e4", "e5", "Nf3", "Nc6", "Bb5", Result="1-0"),
        span      = Span(length=4, offset=0, start=0),
        submitted = line("e4", "e5", "Nf3", "d6"),
        ties      = 0
    )

    assert match.continuation(plies) == continuation


def test_a_side_holds_one_placement_more_than_its_moves():
    """
    Asserts that a side holds the game's tags as its headers, its moves in
    SAN, and the placement of each position from the start, one more than
    its moves.
    """
    game = line("e4", "e5")
    side = Side.from_game(game)

    assert side.headers == game.tags
    assert side.moves == ("e4", "e5")
    assert side.placements == game.placements
    assert len(side.placements) == 3


def test_a_side_refuses_a_new_value_for_a_header():
    """
    Asserts that a side's headers are frozen with it, so assigning a header
    raises `TypeError` rather than changing the side the Viewer reads.
    """
    side = Side.from_game(line("e4"))

    with raises(TypeError):
        side.headers["White"] = "Changed"


def test_a_span_lists_the_plies_it_covers_in_each_game():
    """
    Asserts that a span starting at ply 10 of the submitted game, four plies
    past the stored game's, covers plies 10 to 12 of the submitted game and
    6 to 8 of the stored game.
    """
    span = Span(length=3, offset=-4, start=10)

    assert span.submitted == range(10, 13)
    assert span.stored == range(6, 9)


def test_an_export_holds_both_sides_beside_the_span(snapshot: SnapshotAssertion):
    """
    Asserts that an export of a match holds the submitted game, the stored
    game, the span the two share, and the count of other stored games tied
    with the stored game, as the JSON the Viewer reads.
    """
    submitted = line("e4", "e5", "Bc4")
    match     = Match(
        game      = line("e4", "e5", "Nf3"),
        span      = Span(length=3, offset=0, start=0),
        submitted = submitted,
        ties      = 2
    )

    assert Export.from_match(match, submitted).model_dump_json(
        indent = 2
    ) == snapshot


def test_an_export_without_a_match_leaves_the_stored_side_empty(
    snapshot: SnapshotAssertion
):
    """
    Asserts that an export of a game no stored game shares a position with
    holds the submitted game alone, writing `null` for the span and the
    stored side and 0 for the ties.
    """
    assert Export.from_match(None, line("e4")).model_dump_json(indent=2) == snapshot
