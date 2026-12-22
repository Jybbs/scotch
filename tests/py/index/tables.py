"""
Pins what `PositionIndex` finds for a submitted game against a store built
from the three games in `fixtures/stored.pgn`, what it reports for one
position, that a store reads back from its files as it was built, that a
read holds each file to its layout, and what a `Batch` keeps of a fetched
file and an index merged from several keeps of a game they repeat, and what
a published store holds.
"""

from collections        import Counter
from collections.abc    import Callable
from common.games       import KNOWN, line
from common.sources     import FULL, declare, fill, land
from concurrent.futures import ThreadPoolExecutor
from contextlib         import closing
from hashlib            import sha256
from itertools          import product, takewhile
from json               import loads
from pathlib            import Path
from polars             import DataFrame, LazyFrame, UInt64, lit, read_parquet
from polars.exceptions  import SchemaError
from pytest             import MonkeyPatch, mark, param, raises
from re                 import escape
from sqlite3            import Connection
from threading          import Barrier
from zlib               import decompressobj

from scotch.games.schemas import Game, Origin
from scotch.index.schemas import Answer, GAMES, LEFT, ROWS, RUNS, Reply, Span
from scotch.index.tables  import Batch, PositionIndex


def shared(first: tuple[int, ...], second: tuple[int, ...]) -> int:
    """
    Counts the keys `first` and `second` share from their first key on.
    """
    return sum(
        1 for _ in takewhile(lambda pair: pair[0] == pair[1], zip(first, second))
    )


def test_a_batch_kept_reads_back_as_the_file_it_was_read_from_reads(tmp_path: Path):
    """
    Asserts that the batch of a file read the first time, and the batch read
    back from the folder that keeps it, hold the same rows, the same games
    left out, and the same notes, and that the second read opens no file.
    """
    source = land(
        tmp_path,
        "Four.pgn",
        body = (
            b'1. e4 *\n\n[Event "?"]\n1. e4 e5 2. Qxf7 *\n\n'
            b'[Variant "Atomic"]\n\n1. d4 *\n\n'
            b'[Event "?"]\n1. c4 *\n'
        )
    )
    kept  = tmp_path / "batches"
    first = Batch.read(tmp_path, source)
    Batch.cached("a" * 64, 0, source, directory=tmp_path, folder=kept)
    source.path(tmp_path).unlink()
    second = Batch.scan(
        0,
        Batch.cached("a" * 64, 0, source, directory=tmp_path, folder=kept),
        source
    )

    assert (
        second.rows.collect().equals(first.rows),
        second.omitted.collect().equals(first.omitted),
        second.notes,
        sorted(path.name for path in kept.iterdir())
    ) == (True, True, first.notes, [Batch.kept("a" * 64, 0, kept, source).name])


def test_a_batch_leaves_out_each_game_with_a_problem(tmp_path: Path):
    """
    Asserts that a batch read from a file lays out each game python-chess
    reads with no problem, and keeps apart a game holding an illegal move
    and one whose `Variant` tag names a variant other than standard chess,
    each with its place in the file.
    """
    source = land(
        tmp_path,
        "Four.pgn",
        body = (
            b'1. e4 *\n\n[Event "?"]\n1. e4 e5 2. Qxf7 *\n\n'
            b'[Variant "Atomic"]\n\n1. d4 *\n\n'
            b'[Event "?"]\n1. c4 *\n'
        )
    )
    batch = Batch.read(tmp_path, source)

    assert batch.omitted.select("place", "reason").rows() == [
        (2, "unread"),
        (3, "variant")
    ]
    assert (
        batch.rows.get_column("origin")
             .struct.field("place")
             .to_list()
    ) == [1, 4]


def test_a_batch_of_the_same_bytes_at_another_address_is_kept_beside_the_first(
    tmp_path: Path
):
    """
    Asserts that two files declared at two addresses holding the same bytes
    each keep a batch naming their own address, rather than reading the
    first's back.
    """
    body   = b'[Event "?"]\n\n1. e4 e5 2. Qxf7 *\n'
    first  = land(tmp_path, "First.pgn", body=body)
    second = land(tmp_path, "Second.pgn", body=body)
    kept   = tmp_path / "batches"
    one    = Batch.scan(
        0,
        Batch.cached("c" * 64, 0, first, directory=tmp_path, folder=kept),
        first
    )
    two = Batch.scan(
        0,
        Batch.cached("c" * 64, 0, second, directory=tmp_path, folder=kept),
        second
    )

    assert (len(list(kept.iterdir())), one.notes != two.notes) == (2, True)
    assert "Second.pgn" in two.notes[0].origin.address


def test_a_batch_read_at_another_floor_is_kept_beside_the_first(tmp_path: Path):
    """
    Asserts that reading one file at two floors keeps a batch for each and
    reads the second from the file rather than from the first's folder.
    """
    source = land(tmp_path, "Floor.pgn", body=b'[WhiteElo "1500"]\n\n1. e4 *\n')
    kept   = tmp_path / "batches"
    low    = Batch.scan(
        0,
        Batch.cached("b" * 64, 0, source, directory=tmp_path, folder=kept),
        source
    )
    high = Batch.scan(
        2000,
        Batch.cached("b" * 64, 2000, source, directory=tmp_path, folder=kept),
        source
    )

    assert (
        low.rows.collect().height,
        high.rows.collect().height,
        high.below
    ) == (1, 0, 1)
    assert sorted(path.name for path in kept.iterdir()) == sorted(
        Batch.kept("b" * 64, floor, kept, source).name for floor in (0, 2000)
    )


def test_a_game_reaching_a_stored_game_by_another_move_order_matches_it(
    demo   : Game,
    index  : PositionIndex,
    stored : list[Game]
):
    """
    Asserts that a game opening `1. Nf3 Nf6 2. c4 e6 3. Nc3 d5 4. d4 Bb4`
    and then playing the demo game's moves matches Kasparov–Sosonko over
    plies 7 to 42, rather than Pachman–Cobo Arteaga (1965) over the four
    positions the two share from the start.
    """
    match = index.match(
        line("Nf3", "Nf6", "c4", "e6", "Nc3", "d5", "d4", "Bb4", *demo.sans[8:])
    )

    assert match.game == stored[0]
    assert match.span == Span(length=36, offset=0, start=7)


def test_a_game_read_from_a_source_reads_back_with_its_origin(tmp_path: Path):
    """
    Asserts that a stored game read from a file of the store's sources reads
    back from the index with the file's address and its place there.
    """
    stored = list(
        land(tmp_path, "Two.pgn", body=b'1. e4 *\n\n[Event "?"]\n1. d4 *\n').games(
            tmp_path
        )
    )

    assert PositionIndex.build(stored).game(1) == stored[1]


def test_a_game_sharing_no_position_matches_nothing(index: PositionIndex):
    """
    Asserts that a game set up from a position no stored game reaches finds
    no match.
    """
    assert index.match(line("O-O", FEN="4k3/8/8/8/8/8/8/4K2R w K - 0 1")) is None


@mark.parametrize(
    ("floor", "kept", "below"),
    [
        param(0, [1, 2, 3], 0, id="no-floor"),
        param(2500, [2, 3], 1, id="floor"),
        param(2501, [3], 2, id="floor-past-a-rating")
    ]
)
def test_a_batch_counts_each_game_rated_below_its_floor(
    below    : int,
    floor    : int,
    kept     : list[int],
    tmp_path : Path
):
    """
    Asserts that a batch keeps each game rated at its floor or above and
    counts the rest as below it, a game at the floor kept and one a point
    below it counted, beside the three games the file holds.
    """
    source = land(
        tmp_path,
        "R.pgn",
        body = (
            b'[WhiteElo "2499"]\n\n1. e4 *\n\n[WhiteElo "2500"]\n\n1. d4 *\n\n'
            b'[BlackElo "2501"]\n\n1. c4 *\n'
        )
    )
    batch = Batch.read(tmp_path, source, floor)

    assert (
        batch.omitted.filter(reason="below")
             .select("place", "rating")
             .rows()
    ) == [
        (place, rating)
        for place, rating in ((1, 2499), (2, 2500), (3, 2501))
        if rating < floor
    ]
    assert (
        batch.rows.get_column("origin")
             .struct.field("place")
             .to_list()
    ) == kept
    assert (batch.below, batch.games, batch.held) == (below, 3, len(kept))


def test_a_game_that_leaves_a_stored_game_and_returns_matches_the_longer_run(
    index  : PositionIndex,
    stored : list[Game]
):
    """
    Asserts that a game following Kasparov–Sosonko for six plies, then
    withdrawing both knights and replaying them, matches over the nine
    positions after its return, each four plies later than Kasparov's.
    """
    match = index.match(
        line(
            "d4",
            "Nf6",
            "c4",
            "e6",
            "Nf3",
            "d5",
            "Ng1",
            "Ng8",
            "Nf3",
            "Nf6",
            "Nc3",
            "Bb4",
            "cxd5",
            "exd5",
            "Bg5",
            "h6",
            "Bh4",
            "c5"
        )
    )

    assert match.game == stored[0]
    assert match.span == Span(length=9, offset=-4, start=10)


@mark.parametrize("named", ["store", "manifest.json"])
def test_a_publish_cut_off_partway_leaves_the_earlier_store_readable(
    index       : PositionIndex,
    monkeypatch : MonkeyPatch,
    named       : str,
    stored      : list[Game],
    tmp_path    : Path
):
    """
    Asserts that neither a partial store nor a partial manifest changes the
    published generation or leaves the writer's staging behind.
    """
    path    = index.publish(tmp_path / "store")
    smaller = PositionIndex.build(stored[:1])
    earlier = {file.name: file.read_bytes() for file in path.parent.iterdir()}
    fill(monkeypatch, named)

    with raises(OSError, match=escape(str(FULL))):
        smaller.publish(path.parent)

    assert {file.name: file.read_bytes() for file in path.parent.iterdir()} == earlier
    assert loads((path.parent / "manifest.json").read_text())["store"] == path.name
    assert list(tmp_path.iterdir()) == [path.parent]


def test_a_game_two_batches_repeat_is_indexed_once_under_the_first(tmp_path: Path):
    """
    Asserts that a game a second file repeats, with the same Seven Tag
    Roster and moves but other supplemental tags, is indexed once with the
    first file's origin. A game differing from it in one tag of the roster
    is indexed beside it.
    """
    sources = (
        land(tmp_path, "First.pgn", body=b'[Round "1"]\n[ECO "C20"]\n\n1. e4 e5 *\n'),
        land(
            tmp_path,
            "Second.pgn",
            body = b'[Round "1"]\n\n1. e4 e5 *\n\n[Round "2"]\n\n1. e4 e5 *\n'
        )
    )
    index = PositionIndex.merge(Batch.read(tmp_path, source) for source in sources)

    assert (
        index.left.collect()
             .select("address", "place", "reason")
             .rows()
    ) == [("https://example.com/Second.pgn", 1, "repeat")]
    assert [
        (game.tags["Round"], game.origin.address, game.origin.place)
        for game in map(index.game, range(index.positions.games))
    ] == [
        ("1", "https://example.com/First.pgn", 1),
        ("2", "https://example.com/Second.pgn", 2)
    ]


def test_a_merge_of_two_different_games_under_one_key_raises():
    """
    Asserts that a merge of batches holding two different games under one
    key raises naming the count of such pairs, rather than dropping the
    second.
    """
    rows = PositionIndex.rows([line("e4"), line("d4")]).with_columns(key=lit(0, UInt64))

    with raises(ValueError, match="1 keys are shared by different games"):
        PositionIndex.confirm(rows)

    with raises(ValueError, match="1 keys are shared by different games"):
        PositionIndex.merge(
            [
                Batch(
                    floor   = 0,
                    notes   = (),
                    omitted = DataFrame(schema=LEFT),
                    rows    = rows,
                    source  = declare("keyed.pgn")
                )
            ]
        )


@mark.parametrize(
    "other",
    [
        param(
            line("e4", Black="c", Variant="Standard", White="ab"),
            id = "the-variant"
        ),
        param(
            line(
                "e4",
                Black = "c",
                FEN   = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
                White = "ab"
            ),
            id = "the-start"
        ),
        param(line("e4", Black="bc", White="a"), id="a-split-roster-field")
    ]
)
def test_the_key_of_a_game_differs_from_one_differing_in_a_field_it_hashes(other: Game):
    """
    Asserts that a game's key differs from that of a game differing from
    it only in the `Variant` tag, the `FEN` tag, or where its roster fields
    split their characters, and holds across a tag it leaves out.
    """
    base = line("e4", Black="c", White="ab")

    assert PositionIndex.keyed(base) != PositionIndex.keyed(other)
    assert PositionIndex.keyed(base) == PositionIndex.keyed(
        line("e4", Black="c", ECO="C20", White="ab")
    )


def test_a_publish_of_the_same_index_again_leaves_the_store_as_it_stood(
    index    : PositionIndex,
    tmp_path : Path
):
    """
    Asserts that publishing an index again into the folder its earlier
    publish wrote, under the same name hashed from the same bytes, leaves
    that file and its manifest as they stood and nothing beside them.
    """
    index.publish(tmp_path)
    earlier = {file.name: file.read_bytes() for file in tmp_path.iterdir()}
    index.publish(tmp_path)

    assert {file.name: file.read_bytes() for file in tmp_path.iterdir()} == earlier


def test_a_published_store_holds_each_piece_and_the_tags_of_its_games(
    index    : PositionIndex,
    stored   : list[Game],
    tmp_path : Path
):
    """
    Asserts that a published store opens on a head as long as its manifest
    names, then holds each key piece as `positions.bin` holds it, then one
    block of raw DEFLATE per game piece holding the piece and the tags of
    each stored game its slots hold, under a name hashed from its bytes.
    """
    path           = index.publish(tmp_path)
    data           = path.read_bytes()
    manifest       = loads((tmp_path / "manifest.json").read_text())
    keyed, shelved = index.positions.pieces
    keys           = b"".join(index.positions.part(True, at) for at in range(keyed))
    rest           = data[manifest["head"] + len(keys) :]
    shelves        = []

    for _ in range(shelved):
        block = decompressobj(wbits=-15)
        whole = block.decompress(rest)
        rest  = block.unused_data
        size  = int.from_bytes(whole[:4], "little")
        shelves.append((whole[4 : 4 + size], loads(whole[4 + size :])))

    assert manifest["store"] == path.name == f"{sha256(data).hexdigest()[:16]}.bin"
    assert data[manifest["head"] :].startswith(keys)
    assert rest == b""
    assert shelves == [
        (
            index.positions.part(False, at),
            [stored[number].tags for number in index.positions.numbers(at)]
        )
        for at in range(shelved)
    ]


@mark.parametrize(
    ("ratings", "first"),
    [
        param(({}, {}), 0, id="unrated-in-index-order"),
        param(({}, {"BlackElo": "1"}), 1, id="one-rating-over-none"),
        param(
            ({"WhiteElo": "2800"}, {"BlackElo": "1", "WhiteElo": "1"}),
            1,
            id = "both-ratings-over-one"
        ),
        param(
            (
                {"BlackElo": "2000", "WhiteElo": "2000"},
                {"BlackElo": "2000", "WhiteElo": "2800"}
            ),
            1,
            id = "higher-mean-first"
        ),
        param(
            ({"WhiteElo": "2100"}, {"BlackElo": "2000"}),
            0,
            id = "higher-one-rating-first"
        ),
        param(
            ({"BlackElo": "0", "WhiteElo": "0"}, {"WhiteElo": "1"}),
            1,
            id = "a-rating-of-zero-is-no-rating"
        ),
        param(
            ({"WhiteElo": "unknown"}, {"WhiteElo": "1"}),
            1,
            id = "a-rating-holding-no-number-is-no-rating"
        ),
        param(
            (
                {"BlackElo": "204269", "WhiteElo": "2000"},
                {"BlackElo": "1", "WhiteElo": "1"}
            ),
            1,
            id = "a-rating-past-the-ceiling-is-no-rating"
        )
    ]
)
def test_a_tie_goes_to_the_game_whose_ratings_rank_highest(
    first   : int,
    ratings : tuple[dict[str, str], dict[str, str]]
):
    """
    Asserts that two stored games sharing runs as long rank by the mean of
    both ratings, above a game carrying one, then by that one rating, above
    a game carrying none, then in the order the index holds them.
    """
    games = [line("e4", "e5", **tags) for tags in ratings]
    match = PositionIndex.build(games).match(line("e4", "e5"))

    assert match.game == games[first]
    assert match.ties == 1


@mark.parametrize(
    "store",
    [
        param([], id="empty"),
        param([KNOWN["no-moves"]], id="one-position"),
        param([KNOWN["stored-1"], KNOWN["stored-1"]], id="a-repeated-game"),
        param(list(KNOWN.values()), id="every-known-game")
    ]
)
def test_a_store_reads_back_as_it_was_built(store: list[Game], tmp_path: Path):
    """
    Asserts that every game an index is built from reads back from its
    files, in the order it was built, with the tags, the moves, and the
    errors it held.
    """
    PositionIndex.build(store).write(tmp_path)

    assert list(map(PositionIndex.read(tmp_path).game, range(len(store)))) == store


def test_a_published_store_of_several_game_pieces_holds_them_in_order(tmp_path: Path):
    """
    Asserts that a store of more games than one game piece holds publishes
    its blocks in the order of the pieces, each holding the piece and the
    tags of the games its slots hold.
    """
    games = [line("e4", White=f"W{number}") for number in range(300)]
    index = PositionIndex.merge(
        [
            Batch(
                floor   = 0,
                notes   = (),
                omitted = DataFrame(schema=LEFT),
                rows    = PositionIndex.rows(games),
                source  = declare("many.pgn")
            )
        ]
    )
    data           = index.publish(tmp_path).read_bytes()
    keyed, shelved = index.positions.pieces
    keys           = b"".join(index.positions.part(True, at) for at in range(keyed))
    rest           = data[data.index(keys) + len(keys) :]
    shelves        = []

    for _ in range(shelved):
        block = decompressobj(wbits=-15)
        whole = block.decompress(rest)
        rest  = block.unused_data
        size  = int.from_bytes(whole[:4], "little")
        shelves.append((whole[4 : 4 + size], loads(whole[4 + size :])))

    assert shelved > 1
    assert shelves == [
        (
            index.positions.part(False, at),
            [games[number].tags for number in index.positions.numbers(at)]
        )
        for at in range(shelved)
    ]


def test_a_read_cut_off_while_a_batch_is_written_keeps_no_batch(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that a batch whose rows fail to write leaves no folder under the
    name that holds a kept batch, so the next read parses the file again.
    """
    source = land(tmp_path, "Cut.pgn", body=b"1. e4 *\n")
    kept   = tmp_path / "batches"

    def fail(*_: object):
        """
        Raises the error a full disk raises.
        """
        raise OSError("disk")

    monkeypatch.setattr(DataFrame, "write_parquet", fail)

    with raises(OSError):
        Batch.cached("d" * 64, 0, source, directory=tmp_path, folder=kept)

    assert not Batch.kept("d" * 64, 0, kept, source).exists()


def test_a_reference_names_the_stored_game_read_from_it():
    """
    Asserts that `<file>:<n>` finds the game at the place `n` of the file
    whose address names the path `file` under its host, read without its
    percent-encoding and possibly holding a colon, so two files of one name
    under two folders name their games apart, and that a reference naming
    no stored game finds nothing, a place written with a leading zero and a
    file named without its folder among them.
    """
    games = [
        line(
            "e4",
            origin = Origin(address="https://example.com/a/My%20File.zip", place=2)
        ),
        line("d4", origin=Origin(address="https://example.com/b/Other.zip", place=2)),
        line("c4", origin=Origin(address="https://example.com/c/A%3AB.zip", place=2)),
        line("g3", origin=Origin(address="https://example.com/c/Other.zip", place=2))
    ]
    index = PositionIndex.build(games)

    assert index.referenced("a/My File.zip:2") == games[0]
    assert index.referenced("b/Other.zip:2") == games[1]
    assert index.referenced("c/A:B.zip:2") == games[2]
    assert index.referenced("c/Other.zip:2") == games[3]
    assert index.referenced("b/Other.zip:02") is None
    assert index.referenced("b/Other.zip:3") is None
    assert index.referenced("Other.zip:2") is None
    assert index.referenced("a/Missing.zip:2") is None
    assert index.referenced("b/Other.zip") is None


@mark.parametrize(
    ("store", "submitted"),
    [
        param(
            [KNOWN["stored-1"], KNOWN["stored-2"], KNOWN["stored-3"]],
            KNOWN["demo-1"],
            id = "departs-from-a-stored-game"
        ),
        param(
            [KNOWN["stored-1"], KNOWN["stored-2"], KNOWN["stored-3"]],
            KNOWN["viewer-1"],
            id = "transposes-into-a-stored-game"
        ),
        param(
            [KNOWN["stored-2"], KNOWN["stored-3"], KNOWN["stored-1"]],
            KNOWN["stored-3"],
            id = "a-stored-game-itself"
        ),
        param(
            [KNOWN["stored-2"], KNOWN["demo-1"], KNOWN["stored-2"]],
            KNOWN["stored-2"],
            id = "a-repeated-game-ties"
        ),
        param(
            [KNOWN["stored-1"], KNOWN["queenside-castling"]],
            KNOWN["no-moves"],
            id = "the-starting-position"
        ),
        param(
            [
                line(*["Nf3", "Nf6", "Ng1", "Ng8"] * 2),
                line("Nf3", "Nf6", "Ng1", "e5", WhiteElo="2500")
            ],
            line("Nf3", "Nf6", "Ng1", "Ng8", "Nf3", "Nf6", "e4"),
            id = "repeated-positions"
        )
    ]
)
def test_a_match_is_the_longest_run_any_stored_game_shares(
    store     : list[Game],
    submitted : Game
):
    """
    Asserts that every run the index finds for a submitted game is one a
    search over every pair of plies finds, and that the match is the longest
    of them, with ties going to the game whose ratings rank highest, then to
    the game the index holds first, then to the run starting earliest in the
    submitted game, then to the run starting earliest in that game, and that
    `top` lists each game once at its longest run in that order, and that
    the spans of each stored game are its runs in that order.
    """
    runs = sorted(
        (-length, -game.standing, number, start, ply - start)
        for number, game in enumerate(store)
        for start, ply in product(range(len(submitted.keys)), range(len(game.keys)))
        if (start == 0 or ply == 0 or submitted.keys[start - 1] != game.keys[ply - 1])
        and (length := shared(submitted.keys[start:], game.keys[ply:]))
    )
    index   = PositionIndex.build(store)
    length  = -runs[0][0]
    longest = [
        next(run for run in runs if run[2] == number)
        for number in dict.fromkeys(run[2] for run in runs)
    ]

    assert index.runs(submitted).rows() == [
        (number, offset, start, -negated)
        for negated, _, number, start, offset in runs
    ]
    assert [index.spans(number, submitted) for number in range(len(store))] == [
        tuple(
            Span(length=-negated, offset=offset, start=start)
            for negated, _, game, start, offset in runs
            if game == number
        )
        for number in range(len(store))
    ]
    assert [
        (store.index(match.game), match.span, match.ties)
        for match in index.matches(submitted, top=len(store))
    ] == [
        (
            store.index(store[number]),
            Span(length=-negated, offset=offset, start=start),
            len({run[2] for run in runs if -run[0] == length}) - 1
        )
        for negated, _, number, start, offset in longest
    ]


@mark.parametrize("name", ["games.parquet", "left.parquet", "positions.bin"])
def test_reading_an_index_missing_a_file_raises(
    name     : str,
    stored   : list[Game],
    tmp_path : Path
):
    """
    Asserts that reading an index missing any of its files raises
    `FileNotFoundError`, whichever file is the one missing.
    """
    PositionIndex.build(stored).write(tmp_path)
    (tmp_path / name).rename(tmp_path / "moved")

    with raises(FileNotFoundError):
        PositionIndex.read(tmp_path)


@mark.parametrize(
    ("layout", "table"),
    [
        param(
            lambda frame: frame.drop("game"),
            PositionIndex.table,
            id = "column-missing"
        ),
        param(
            lambda frame: frame.with_row_index("row"),
            PositionIndex.table,
            id = "column-added"
        ),
        param(
            lambda frame: frame.cast({"game": str}),
            PositionIndex.table,
            id = "other-dtype"
        ),
        param(
            lambda frame: frame.select(reversed(frame.columns)),
            PositionIndex.table,
            id = "other-order"
        ),
        param(
            lambda frame: frame.drop("reason"),
            PositionIndex.omitted,
            id = "column-missing-from-the-games-left-out"
        )
    ]
)
def test_reading_a_table_written_under_another_layout_raises(
    layout   : Callable[[DataFrame], DataFrame],
    stored   : list[Game],
    table    : Callable[[Path], Path],
    tmp_path : Path
):
    """
    Asserts that scanning an index whose table of games lacks a declared
    column, carries one more, holds one under another type, or holds its
    columns in another order, or whose table of the games left out lacks
    one, raises `SchemaError` at the read.
    """
    PositionIndex.build(stored).write(tmp_path)
    path = table(tmp_path)
    layout(read_parquet(path)).write_parquet(path)

    with raises(SchemaError):
        PositionIndex.read(tmp_path)


def test_a_stored_game_reaching_a_position_four_times_ties_with_no_other_game():
    """
    Asserts that a stored game holding the starting position at plies 0,
    4, 8, and 12 ranks its four runs by ply, matches at the earliest, and
    counts as one game among the ties.
    """
    index = PositionIndex.build([line(*["Nf3", "Nf6", "Ng1", "Ng8"] * 3)])
    match = index.match(line("h4"))

    assert (
        index.runs(line("h4"))
             .get_column("offset")
             .to_list()
    ) == [0, 4, 8, 12]
    assert match.span == Span(length=1, offset=0, start=0)
    assert match.ties == 0


@mark.parametrize(
    ("body", "file"),
    [
        param(b"", PositionIndex.path, id="positions-empty"),
        param(
            b"parquet\0\0" * 16,
            PositionIndex.path,
            id = "positions-under-another-layout"
        ),
        param(b"", PositionIndex.table, id="games-holding-no-parquet")
    ]
)
def test_reading_a_file_under_another_layout_raises(
    body     : bytes,
    file     : Callable[[Path], Path],
    stored   : list[Game],
    tmp_path : Path
):
    """
    Asserts that reading an index whose file of positions holds no bytes
    or bytes another layout wrote, or whose table of games holds bytes no
    Parquet writer wrote, raises `SchemaError` naming the folder rather than
    the error Polars raises for a table.
    """
    PositionIndex.build(stored).write(tmp_path)
    file(tmp_path).write_bytes(body)

    with raises(SchemaError, match=str(tmp_path)):
        PositionIndex.read(tmp_path)


def test_a_stored_game_set_up_from_a_fen_shares_the_positions_it_reaches():
    """
    Asserts that a stored game a `FEN` tag sets up reads back with the tag,
    that a game reaching that position by moves shares a run with it from
    there, and that the answer for that position counts its move.
    """
    fen   = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    index = PositionIndex.build(
        [line("d4"), line("Nf3", "Nc6", FEN=fen, Result="1-0")]
    )

    assert index.game(1).tags["FEN"] == fen
    assert index.match(line("e4", "e5", "Nf3", "Nf6")).span == Span(
        length = 2,
        offset = -2,
        start  = 2
    )
    assert index.answer("1. e4 e5", top=1).replies == (
        Reply(outcomes=(1, 0, 0, 0), san="Nf3"),
    )


def test_a_stored_null_move_reads_back_and_counts_as_a_move():
    """
    Asserts that a stored game holding a null move reads back with it, that
    the answer for the position before it counts it as `--`, and that a line
    of moves passes through it.
    """
    game  = line("e4", "--", "d4", Result="1-0")
    index = PositionIndex.build([game])

    assert index.game(0).moves == game.moves
    assert index.answer("1. e4", top=1).replies == (
        Reply(outcomes=(1, 0, 0, 0), san="--"),
    )
    assert index.answer("1. e4 --", top=1).replies == (
        Reply(outcomes=(1, 0, 0, 0), san="d4"),
    )


def test_a_tie_among_unrated_games_goes_to_the_game_the_index_holds_first(
    index  : PositionIndex,
    stored : list[Game]
):
    """
    Asserts that a game sharing its first four positions with both of
    Pachman's games, neither rated, matches the 1965 game, which the index
    holds first, and counts the 1963 game as sharing a run as long.
    """
    match = index.match(line("Nf3", "Nf6", "c4", "d6"))

    assert match.game == stored[1]
    assert match.span == Span(length=4, offset=0, start=0)
    assert match.ties == 1


def test_a_tie_goes_to_the_game_whose_ratings_rank_highest_over_an_earlier_run(
    index  : PositionIndex,
    stored : list[Game]
):
    """
    Asserts that a game sharing its first three positions with both of
    Pachman's unrated games, and three more with Kasparov–Sosonko once its
    knights return home, matches Kasparov–Sosonko, whose ratings rank it
    above the two, although their runs start earlier.
    """
    match = index.match(line("Nf3", "Nf6", "Ng1", "Ng8", "d4", "Nf6"))

    assert match.game == stored[0]
    assert match.span == Span(length=3, offset=-4, start=4)
    assert match.ties == 2


@mark.parametrize(
    "tag",
    [
        param('[FEN "garbage"]', id="unreadable-fen"),
        param('[Variant "Bughouse"]', id="unknown-variant")
    ]
)
def test_a_game_python_chess_cannot_set_up_is_stored_without_positions(
    pgn    : Callable[..., Path],
    stored : list[Game],
    tag    : str
):
    """
    Asserts that a game whose `FEN` or `Variant` tag python-chess rejects
    builds into the games table with the error its reader recorded, holding
    no moves and reaching no position, so no match returns it.
    """
    [rejected] = Game.read(pgn(f"{tag}\n\n1. e4 *\n"))
    index      = PositionIndex.build([rejected, *stored])

    assert rejected.errors
    assert index.game(0) == rejected.model_copy(update={"moves": ()})
    assert index.positions.positions == sum(len(game.keys) for game in stored)
    assert index.match(line("e4")).game == stored[0]


@mark.parametrize(
    "sans",
    [
        param(("Nf3", "Nf6", "Ng1", "Ng8", "e4"), id="plays-on"),
        param(("Nf3", "Nf6", "Ng1", "Ng8"), id="ends-at-the-second-reach")
    ]
)
def test_an_answer_counts_a_game_reaching_a_position_twice_once(sans: tuple[str, ...]):
    """
    Asserts that a game reaching the starting position again counts once,
    under the move it played from its first reach, and never as ending there
    although it may end at the second reach.
    """
    game   = line(*sans)
    answer = PositionIndex.build([game]).answer("", top=1)

    assert answer.replies == (Reply(outcomes=(0, 0, 0, 1), san="Nf3"),)
    assert answer.ended.games == 0
    assert answer.games == (game,)


@mark.parametrize(
    ("ply", "store"),
    [
        param(0, list(KNOWN.values()), id="the-starting-position"),
        param(
            3,
            [
                KNOWN["stored-2"],
                KNOWN["stored-3"],
                KNOWN["viewer-1"],
                KNOWN["stored-1"]
            ],
            id = "after-2-c4"
        ),
        param(
            8,
            [KNOWN["stored-1"], KNOWN["viewer-1"], KNOWN["demo-1"], KNOWN["stored-2"]],
            id = "reached-by-another-order"
        ),
        param(
            42,
            [KNOWN["demo-1"], KNOWN["stored-1"], KNOWN["viewer-1"]],
            id = "where-the-demo-departs"
        ),
        param(57, [KNOWN["stored-1"], KNOWN["demo-1"]], id="where-a-game-ends"),
        param(
            4,
            [line(*["Nf3", "Nf6", "Ng1", "Ng8"] * 2, "e4"), line("Nf3", "Nf6", "Ng1")],
            id = "reached-twice"
        )
    ]
)
def test_an_answer_counts_each_game_under_the_move_from_its_first_reach(
    ply   : int,
    store : list[Game]
):
    """
    Asserts that the answer for a position the first stored game reaches at
    `ply` counts every game holding its key once, under the move played from
    that key's first place in the game or as ending there, the most played
    move first, and lists those games newest first, then in the order the
    index holds them.
    """
    key     = store[0].keys[ply]
    reached = [(game, game.keys.index(key)) for game in store if key in game.keys]
    played  = Counter(
        game.sans[first] for game, first in reached if first < len(game.moves)
    )
    answer = PositionIndex.build(store).answer(
        store[0].at(ply),
        top = len(store)
    )

    assert [(reply.san, reply.games) for reply in answer.replies] == sorted(
        played.items(),
        key = lambda pair: (-pair[1], pair[0])
    )
    assert answer.ended.games == len(reached) - played.total()
    assert answer.games == tuple(
        game for game, _ in sorted(reached, key=lambda pair: -pair[0].dated)
    )


def test_a_write_where_a_file_cannot_land_raises(
    index    : PositionIndex,
    tmp_path : Path
):
    """
    Asserts that a write raises where the file of the games left out cannot
    land, rather than reporting an index with a file missing.
    """
    PositionIndex.omitted(tmp_path).mkdir(parents=True)

    with raises(OSError):
        index.write(tmp_path)


def test_an_answer_counts_a_result_outside_the_four_as_unfinished():
    """
    Asserts that a stored game whose `Result` tag holds none of the results
    `RESULTS` names counts under `*` among the games playing its move.
    """
    assert PositionIndex.build([line("e4", Result="abandoned")]).answer(
        "",
        top = 1
    ).replies == (Reply(outcomes=(0, 0, 0, 1), san="e4"),)


@mark.parametrize(
    "position",
    [
        param("1 e4 2 e5", id="move-numbers-with-no-period"),
        param("1.e4 1...e5", id="move-numbers-running-into-the-moves"),
        param("1. e4 ... e5", id="an-ellipsis-standing-alone"),
        param("1. e4 {a note} e5", id="comment"),
        param("1. e4 ; a rest of a line\ne5", id="comment-to-the-end-of-the-line"),
        param("1. e4 $1 e5 $14", id="numeric-annotation-glyphs"),
        param("1. e4! e5?!", id="annotation-marks"),
        param("1. e4 (1. d4 d5) e5", id="variation"),
        param("1. e4 e5 *", id="unfinished-result"),
        param("1. e4 e5 1-0", id="result"),
        param("1. e4+ e5#", id="check-and-mate-marks"),
        param("1. e2-e4 e7e5", id="long-algebraic"),
        param('[Event "A"]\n\n1. e4 e5', id="tag-pair")
    ]
)
def test_an_answer_reads_what_a_line_of_moves_holds_beside_its_moves(position: str):
    """
    Asserts that move numbers, comments, annotations, a variation, a result,
    and each spelling of a move the PGN reader takes leave the position the
    moves alone reach.
    """
    index = PositionIndex.build([line("e4", "e5", "Nf3"), line("d4")])

    assert index.answer(position, top=1) == index.answer("1. e4 e5", top=1)


def test_an_answer_for_a_position_no_game_reaches_holds_nothing(index: PositionIndex):
    """
    Asserts that the answer for a position no stored game reaches holds no
    move and no game.
    """
    assert index.answer("1. h4 h5", top=1) == Answer(
        ended   = Reply(outcomes=(0, 0, 0, 0), san="end"),
        fen     = line("h4", "h5").at(2),
        games   = (),
        replies = ()
    )


def test_an_answer_reads_a_move_the_reader_takes_short_of_its_last_letter():
    """
    Asserts that `Nf3x`, whose `Nf3` the PGN reader reads as the move,
    leaves the position `Nf3` reaches.
    """
    index = PositionIndex.build([line("e4", "e5", "Nf3", "Nc6")])

    assert index.answer("1. e4 e5 2. Nf3x", top=1) == index.answer(
        "1. e4 e5 2. Nf3",
        top = 1
    )


@mark.parametrize(
    "position",
    [
        param("1. e4 e5 2. Nf3", id="line-of-moves"),
        param(
            "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2",
            id = "fen"
        ),
        param(
            "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq -",
            id = "fen-of-four-fields"
        ),
        param(
            " rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R  b KQkq - 1 2",
            id = "fen-behind-spaces"
        ),
        param(
            '[FEN "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"]\n\n'
            "2. Nf3",
            id = "fen-tag-pair"
        )
    ]
)
def test_an_answer_counts_the_moves_played_from_a_position(position: str):
    """
    Asserts that the answer for a position reached through a line of moves
    or named by a FEN, a `FEN` tag pair included, counts each move the
    stored games played from it and how those games ended, the games ending
    there apart, and lists the games newest first.
    """
    games = [
        line("e4", "e5", "Nf3", "Nc6", Date="2000.01.01", Result="1-0"),
        line("e4", "e5", "Nf3", "Nc6", Date="2010.01.01", Result="0-1"),
        line("e4", "e5", "Nf3", "Nf6", Date="2005.??.??", Result="1/2-1/2"),
        line("e4", "e5", "Nf3", Date="2015.01.01", Result="*"),
        line("d4", Date="2020.01.01")
    ]

    answer = PositionIndex.build(games).answer(position, top=3)

    assert answer == Answer(
        ended   = Reply(outcomes=(0, 0, 0, 1), san="end"),
        fen     = answer.fen,
        games   = [games[3], games[1], games[2]],
        replies = [
            Reply(outcomes=(1, 0, 1, 0), san="Nc6"),
            Reply(outcomes=(0, 1, 0, 0), san="Nf6")
        ]
    )
    assert answer.fen.startswith(
        "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq -"
    )


def test_an_index_counts_every_position_and_each_distinct_key():
    """
    Asserts that an index counts each position of each game it holds, the
    game's first position included, and each distinct key once.
    """
    positions = PositionIndex.build([line("e4", "e5"), line("e4", "c5")]).positions

    assert (positions.positions, positions.keys) == (6, 4)
    assert positions.moves(1) == ["e2e4", "c7c5"]


@mark.parametrize(
    ("position", "problem"),
    [
        param(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR",
            "stops short",
            id = "placement"
        ),
        param(
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq",
            "stops short",
            id = "three-fields"
        ),
        param("x/8/8/8/8/8/8/8 w - -", "x/8", id="fen-naming-no-position"),
        param("1. e4 e4", "illegal san", id="illegal-move"),
        param("1. e4 hello", "names no move: 'hello'", id="word-naming-no-move"),
        param("1. e4 e5 Qh9", "names no move: 'Qh9'", id="square-off-the-board"),
        param("[hello 1. e4", "names no move: '\\[hello 1. e4'", id="no-tag-pair"),
        param('[Variant "Atomic"]\n\n1. e4', "unsupported variant", id="variant")
    ]
)
def test_an_answer_refuses_a_position_it_cannot_read(
    index    : PositionIndex,
    position : str,
    problem  : str
):
    """
    Asserts that a FEN stopping short of its first four fields, a FEN
    naming no position, a line holding an illegal move or a word naming no
    move, and a line naming a variant other than standard chess each raise
    `ValueError` naming the problem.
    """
    with raises(ValueError, match=problem):
        index.answer(position, top=1)


def test_an_index_of_no_game_matches_nothing(demo: Game, tmp_path: Path):
    """
    Asserts that an index built from no game writes, reads back, and finds
    no match for any submitted game.
    """
    PositionIndex.build([]).write(tmp_path)

    assert PositionIndex.read(tmp_path).match(demo) is None


def test_each_frame_holds_the_columns_its_declaration_names(index: PositionIndex):
    """
    Asserts that the table read back, the runs frame, and the rows laid
    out before an index numbers them carry the columns `GAMES`, `RUNS`, and
    `ROWS` declare, in that order.
    """
    assert index.games.collect().schema == GAMES
    assert index.runs(line("e4")).schema == RUNS
    assert PositionIndex.rows([line("e4")]).schema == ROWS


@mark.parametrize(
    "batches",
    [
        param([], id="no-batch"),
        param([[], []], id="empty-batches"),
        param(
            [[KNOWN["stored-1"], KNOWN["stored-2"], KNOWN["stored-1"]]],
            id = "a-repeat-within-a-batch"
        ),
        param(
            [
                [KNOWN["stored-1"], KNOWN["stored-2"]],
                [],
                [KNOWN["stored-3"], KNOWN["stored-2"], KNOWN["stored-1"]]
            ],
            id = "repeats-across-batches"
        ),
        param(
            [[line("e4"), line("e4", Event="Other")], [line("e4", ECO="B00")]],
            id = "the-roster-tells-games-apart"
        ),
        param([[line("e4"), line("d4")], [line("d4")]], id="the-moves-tell-games-apart")
    ]
)
def test_a_merge_keeps_the_first_of_each_game_in_order(batches: list[list[Game]]):
    """
    Asserts that merging batches of games, which repeat one another within
    a batch and across batches, indexes exactly the first game of each Seven
    Tag Roster and line of moves, in the order the batches hold them.
    """
    stored = [*batch for batch in batches]
    index  = PositionIndex.merge(
        Batch(
            floor   = 0,
            notes   = (),
            omitted = DataFrame(schema=LEFT),
            rows    = PositionIndex.rows(batch),
            source  = declare(f"{number}.pgn")
        )
        for number, batch in enumerate(batches)
    )

    assert list(map(index.game, range(index.positions.games))) == [
        game
        for number, game in enumerate(stored)
        if (
            game.roster, game.moves
        ) not in {(other.roster, other.moves) for other in stored[:number]}
    ]


def test_manifest_promotion_failure_rolls_back_only_the_new_store(
    index       : PositionIndex,
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that a publish whose final rename fails leaves the earlier store
    and its manifest alone in the folder.
    """
    previous = index.publish(tmp_path)
    manifest = tmp_path / "manifest.json"
    replace  = Path.replace

    def fail(path: Path, target: Path) -> Path:
        """
        Refuses the final manifest rename.
        """
        if target == manifest:
            raise OSError("promotion")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", fail)
    for attempted in (PositionIndex.build([line("d4")]), index):
        with raises(OSError, match="promotion"):
            attempted.publish(tmp_path)

        assert set(tmp_path.iterdir()) == {manifest, previous}
        assert loads(manifest.read_bytes())["store"] == previous.name
        assert previous.name == f"{sha256(previous.read_bytes()).hexdigest()[:16]}.bin"


def test_reading_a_table_under_another_layout_raises_with_no_positions_file(
    stored   : list[Game],
    tmp_path : Path
):
    """
    Asserts that a table of games under another layout raises `SchemaError`
    ahead of the file of positions, so a folder an earlier layout wrote,
    which holds no such file, reads as another layout rather than as no
    index.
    """
    PositionIndex.build(stored).write(tmp_path)
    path = PositionIndex.table(tmp_path)
    read_parquet(path).drop("game").write_parquet(path)
    PositionIndex.path(tmp_path).rename(tmp_path / "moved")

    with raises(SchemaError):
        PositionIndex.read(tmp_path)


def test_republishing_retires_only_the_previously_named_store(
    index    : PositionIndex,
    tmp_path : Path
):
    """
    Asserts that a publish retires the store the previous manifest named and
    leaves every other file and folder.
    """
    previous = index.publish(tmp_path)
    other    = tmp_path / "1234567890abcdef.bin"
    other.write_bytes(b"unowned")
    staging = tmp_path / "store.part"
    staging.mkdir()
    (staging / "notes").write_text("keep")

    latest = PositionIndex.build([line("d4")]).publish(tmp_path)
    assert previous != latest and not previous.exists()
    assert loads((tmp_path / "manifest.json").read_bytes())["store"] == latest.name
    assert latest.name == f"{sha256(latest.read_bytes()).hexdigest()[:16]}.bin"
    assert other.read_bytes() == b"unowned"
    assert (staging / "notes").read_text() == "keep"


def test_the_batch_key_includes_both_schemas_and_the_producer(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that a change of either schema or producer version gives the
    same file another batch key.
    """
    source = declare("One.pgn")
    path   = Batch.kept("a" * 64, 0, tmp_path, source)
    for field in ("ROWS", "LEFT", "polars_version"):
        with monkeypatch.context() as change:
            change.setattr(f"scotch.index.tables.{field}", "another version")
            assert Batch.kept("a" * 64, 0, tmp_path, source) != path

    monkeypatch.setattr("scotch.index.tables.version", lambda _: "another version")
    assert Batch.kept("a" * 64, 0, tmp_path, source) != path


def test_the_demo_game_matches_the_game_it_follows(
    demo   : Game,
    index  : PositionIndex,
    stored : list[Game]
):
    """
    Asserts that the demo game matches Kasparov–Sosonko over the 43
    positions from the start through `21...b6`, parting where Kasparov
    played `22. Bc2`.
    """
    match = index.match(demo)

    assert match.game == stored[0]
    assert match.span == Span(length=43, offset=0, start=0)
    assert match.parting == "22. Bc2"
    assert match.ties == 0


def test_the_first_block_is_ready_before_the_last_is_encoded(monkeypatch: MonkeyPatch):
    """
    Asserts that the first block comes out before every piece is encoded and
    without collecting all the rows, over more than one batch of headers.
    """
    index = PositionIndex.build([line("e4")] * 4097)
    block = PositionIndex.block
    seen  = []

    def tracked(archive: PositionIndex, at: int, tagged: Connection) -> bytes:
        """
        Records which pieces the pool has drawn from its input.
        """
        seen.append(at)
        return block(archive, at, tagged)

    monkeypatch.delattr(LazyFrame, "collect")
    monkeypatch.setattr(PositionIndex, "block", tracked)
    with closing(index.blocks()) as blocks:
        assert next(blocks)
        assert 0 < len(seen) < index.positions.pieces[1]
        assert sum(1 for _ in blocks) + 1 == index.positions.pieces[1]


def test_the_games_left_out_read_back_as_they_were_merged(tmp_path: Path):
    """
    Asserts that the games a merge records as left out, a game its reader
    could not read and a repeat among them, write to the index's folder and
    read back under `LEFT`, a rating past `readers.CEILING` reading as 0
    among them.
    """
    source = land(
        tmp_path,
        "Twice.pgn",
        body = (
            b'[WhiteElo "204269"]\n\n1. e4 *\n\n[WhiteElo "204269"]\n\n1. e4 *\n\n'
            b'[Event "?"]\n1. e4 e5 2. Qxf7 *\n'
        )
    )
    PositionIndex.merge([Batch.read(tmp_path, source)]).write(tmp_path / "index")
    left = PositionIndex.read(tmp_path / "index").left.collect()

    assert left.schema == LEFT
    assert left.rows(named=True) == [
        {
            "address" : str(source.address),
            "dated"   : 0,
            "place"   : 3,
            "rating"  : 0,
            "reason"  : "unread"
        },
        {
            "address" : str(source.address),
            "dated"   : 0,
            "place"   : 2,
            "rating"  : 0,
            "reason"  : "repeat"
        }
    ]


def test_the_hashed_pieces_of_a_publish_are_yielded_whole():
    """
    Asserts that the pieces `hashed` yields are the pieces it was given, and
    that the digest holds the hash of their bytes joined.
    """
    digest = sha256()

    assert list(PositionIndex.hashed(digest, [b"ab", b"c"])) == [b"ab", b"c"]
    assert digest.hexdigest() == sha256(b"abc").hexdigest()


def test_the_manifest_names_a_complete_store_after_concurrent_publications(
    tmp_path: Path
):
    """
    Asserts that two publishes at once leave one store, the file the
    manifest names, holding the bytes its name is hashed from.
    """
    indexes = [PositionIndex.build([line(move)]) for move in ("d4", "e4")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = list(pool.map(lambda index: index.publish(tmp_path), indexes))

    manifest = loads((tmp_path / "manifest.json").read_bytes())
    current  = tmp_path / manifest["store"]
    assert 0 < manifest["head"] < current.stat().st_size
    assert current in paths
    assert list(tmp_path.glob("*.bin")) == [current]
    assert current.name == f"{sha256(current.read_bytes()).hexdigest()[:16]}.bin"


def test_the_same_batch_can_be_written_concurrently(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that two overlapping writers of one digest keep one batch, whose
    note holds apostrophes and diagnostic text in the players' names apart
    from the error.
    """
    source = land(
        tmp_path,
        "Two.pgn",
        body = (
            b"1. d4 *\n\n"
            b"[White \"O'Brien: illegal san: 'a5'\"]\n"
            b'[Black "D\'Angelo"]\n\n1. e4 e4 *\n'
        )
    )
    folder = tmp_path / "batches"
    write  = DataFrame.write_parquet
    ready  = Barrier(2, timeout=20)

    def writing(frame: DataFrame, path: Path):
        """
        Holds the first writer until both have written their rows.
        """
        write(frame, path)
        if path.name == "rows.parquet":
            ready.wait()

    monkeypatch.setattr(DataFrame, "write_parquet", writing)
    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = list(
            pool.map(
                lambda digest: Batch.cached(
                    digest,
                    0,
                    source,
                    directory = tmp_path,
                    folder    = folder
                ),
                ["e" * 64] * 2
            )
        )

    assert paths[0] == paths[1]
    assert list(folder.iterdir()) == paths[:1]
    cached = Batch.scan(0, paths[0], source)
    assert cached.held == 1
    assert cached.notes == Batch.read(tmp_path, source).notes
    assert cached.notes[0].illegal == (
        "Two.pgn:2", "O'Brien: illegal san: 'a5' vs. D'Angelo", "1...", "e4"
    )


def test_the_streamed_store_matches_the_viewer_fixture(
    index    : PositionIndex,
    tmp_path : Path
):
    """
    Asserts that a published store matches, byte for byte, the fixture the
    WebAssembly reader's tests read.
    """
    fixture = Path(__file__).parents[2] / "site/lib/games/fixtures"
    for name in (index.publish(tmp_path).name, "manifest.json"):
        assert (tmp_path / name).read_bytes() == (fixture / name).read_bytes()
