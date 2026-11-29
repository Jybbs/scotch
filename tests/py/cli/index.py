"""
Pins what `scotch index games` prints and writes for the files a fetch left
under the data directory, read across a pool of processes, and the problem
it names where it exits nonzero.
"""

from collections.abc import Callable
from common.app      import invoke
from common.sources  import FULL, fill, zipped
from pathlib         import Path
from pytest          import CaptureFixture, MonkeyPatch, mark, param, raises
from re              import escape

from scotch.cli.index       import code
from scotch.index.tables    import PositionIndex
from scotch.sources.schemas import Manifest, Source, Sources


def test_a_build_after_one_cut_off_clears_what_it_left_beside_the_index(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build after one stopped partway, which left the folder
    it moved aside and the folder it was writing beside the index, removes
    both, leaving none of their files in the new index.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    invoke("index", "games")

    for folder in ("index.old", "index.part"):
        (data / folder).mkdir()
        (data / folder / "stray").write_bytes(b"stray")

    assert invoke("index", "games") == 0
    assert (
        sorted(path.name for path in data.iterdir()),
        (data / "index" / "stray").exists()
    ) == (["batches", "downloads", "index"], False)


def test_a_build_cut_off_partway_leaves_the_earlier_index_readable(
    data        : Path,
    fetched     : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch
):
    """
    Asserts that a build whose write stops partway on a full disk, at the
    manifest it writes last, raises the disk's `OSError` and leaves the
    index an earlier build wrote as it stood, reading back as the one stored
    game beside the manifest naming its one file.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    invoke("index", "games")
    fetched(("players/A.pgn", b"1. e4 *\n"), ("players/B.pgn", b"1. d4 *\n"))
    fill(monkeypatch, "manifest.json")

    with raises(OSError, match=escape(str(FULL))):
        invoke("index", "games")

    assert (
        PositionIndex.read(data / "index").positions.games,
        len(Manifest.read(data / "index").downloads)
    ) == (1, 1)


def test_a_build_from_kept_batches_reads_no_file_the_downloads_folder_lacks(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build whose every batch is kept writes, byte for byte,
    the files the build that kept them wrote, though the files it read them
    from are gone and only the manifest remains beside them.
    """
    sources = fetched(
        ("players/A.pgn", b'[White "A"]\n\n1. e4 *\n'),
        ("players/B.pgn", b'[White "B"]\n\n1. d4 *\n')
    )
    assert invoke("index", "games") == 0

    for source in sources:
        source.path(data / "downloads").unlink()

    (data / "index").rename(data / "earlier")

    assert invoke("index", "games") == 0
    assert {
        path.name: path.read_bytes() for path in (data / "index").iterdir()
    } == {path.name: path.read_bytes() for path in (data / "earlier").iterdir()}


def test_a_build_from_kept_batches_writes_the_files_a_build_from_nothing_does(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build whose batches are all kept writes, byte for byte,
    the files a build from nothing wrote for the same fetched files, and
    leaves one batch folder for each file.
    """
    fetched(
        ("players/A.zip", zipped(("A.pgn", '[White "A"]\n\n1. e4 *\n'))),
        ("players/B.pgn", b'[White "B"]\n\n1. e4 e5 2. Qxf7 *\n\n1. d4 *\n')
    )
    assert invoke("index", "games") == 0

    kept = sorted((data / "batches" / code()).iterdir())
    (data / "index").rename(data / "earlier")

    assert invoke("index", "games") == 0
    assert {
        path.name: path.read_bytes() for path in (data / "index").iterdir()
    } == {path.name: path.read_bytes() for path in (data / "earlier").iterdir()}
    assert sorted((data / "batches" / code()).iterdir()) == kept
    assert len(kept) == 2


@mark.parametrize(
    ("shard", "addresses"),
    [
        param(0, ("A", "C"), id="first"),
        param(1, ("B",), id="second")
    ]
)
def test_a_shard_keeps_the_batches_of_its_own_files_and_writes_no_index(
    addresses : tuple[str, ...],
    capsys    : CaptureFixture[str],
    data      : Path,
    fetched   : Callable[..., tuple[Source, ...]],
    shard     : int
):
    """
    Asserts that a shard of two keeps the batch of the files at every second
    place from its own, prints a line for each, and leaves the index folder
    unwritten.
    """
    fetched(
        ("players/A.pgn", b"1. e4 *\n"),
        ("players/B.pgn", b"1. d4 *\n"),
        ("players/C.pgn", b"1. c4 *\n")
    )

    assert invoke("index", "games", "--shard", str(shard), "--shards", "2") == 0
    assert capsys.readouterr().out.splitlines() == [
        f"Read 1 game from https://example.com/players/{name}.pgn"
        for name in addresses
    ]
    assert (
        len(list((data / "batches" / code()).iterdir())),
        (data / "index").exists()
    ) == (len(addresses), False)


def test_a_build_over_an_earlier_index_replaces_it_leaving_nothing_beside_it(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build over the index an earlier build wrote replaces it
    with the new one, leaving no other folder beside the downloads and the
    index.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    invoke("index", "games")
    fetched(("players/A.pgn", b"1. e4 *\n"), ("players/B.pgn", b"1. d4 *\n"))

    assert invoke("index", "games") == 0
    assert (
        PositionIndex.read(data / "index").positions.games,
        sorted(path.name for path in data.iterdir())
    ) == (2, ["batches", "downloads", "index"])


def test_a_build_removes_a_stray_file_beside_the_batches(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build removes a file that is not a batch folder from the
    `batches` folder and from the folder of its code, rather than failing.
    """
    fetched(("players/B.pgn", b'[White "B"]\n\n1. e4 *\n'))
    assert invoke("index", "games") == 0

    strays = [data / "batches" / ".DS_Store", data / "batches" / code() / ".DS_Store"]

    for stray in strays:
        stray.write_text("x")

    assert invoke("index", "games") == 0
    assert not any(stray.exists() for stray in strays)


def test_a_build_removes_each_batch_no_file_reads(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build removes a batch kept for bytes no fetched file
    holds now and the folder of batches kept for other code, keeping the
    batch of each file it reads.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    assert invoke("index", "games") == 0

    folder = data / "batches" / code()
    (folder / ("c" * 64 + "-0")).mkdir()
    (data / "batches" / "other").mkdir()

    assert invoke("index", "games") == 0
    assert (
        len(list(folder.iterdir())),
        sorted(
            path.name for path in (data / "batches").iterdir()
        )
    ) == (1, [code()])


def test_a_declared_file_not_yet_fetched_is_left_out_of_the_build(
    capsys   : CaptureFixture[str],
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    fetched  : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build reads only the declared files the manifest records,
    leaving out a file declared since the last fetch.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    declared("players/A.pgn", "players/B.pgn")

    assert invoke("index", "games") == 0
    assert capsys.readouterr().out.splitlines() == [
        "Read 1 game from https://example.com/players/A.pgn",
        f"Indexed 1 game into {data / 'index'}"
    ]


def test_a_file_changed_on_disk_since_its_fetch_exits_naming_it(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build where one fetched file was edited and another
    removed since the fetch exits nonzero naming both, and not the file left
    as it was fetched.
    """
    edited, _, removed = fetched(
        ("players/A.pgn", b"1. e4 *\n"),
        ("players/B.pgn", b"1. d4 *\n"),
        ("players/C.pgn", b"1. c4 *\n")
    )
    edited.path(data / "downloads").write_bytes(b"1. f4 *\n")
    removed.path(data / "downloads").unlink()

    assert invoke("index", "games") == (
        "These files changed on disk since their fetch, which `scotch fetch games`"
        " downloads again:\nhttps://example.com/players/A.pgn"
        "\nhttps://example.com/players/C.pgn"
    )


def test_a_file_whose_bytes_changed_is_read_again_rather_than_from_its_batch(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build after a file's bytes change reads the file again
    rather than the batch kept for its earlier bytes.
    """
    fetched(("players/A.pgn", b'[White "A"]\n\n1. e4 *\n'))

    assert invoke("index", "games") == 0

    fetched(("players/A.pgn", b'[White "A"]\n\n1. e4 *\n\n[White "B"]\n\n1. d4 *\n'))

    assert invoke("index", "games") == 0
    assert PositionIndex.read(data / "index").positions.games == 2


def test_a_shard_past_the_count_of_shards_exits_naming_both_keeping_every_batch(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a shard not below the count of shards exits naming both
    before it removes any batch an earlier build kept.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"), ("players/B.pgn", b"1. d4 *\n"))
    invoke("index", "games")
    kept = sorted((data / "batches" / code()).iterdir())

    assert (
        invoke("index", "games", "--shard", "2", "--shards", "2"),
        sorted((data / "batches" / code()).iterdir())
    ) == ("Shard 2 is not below the 2 shards", kept)


def test_a_shard_below_zero_is_refused_before_any_file_is_read(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a shard below zero exits nonzero, keeping no batch.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"), ("players/B.pgn", b"1. d4 *\n"))

    assert (
        invoke("index", "games", "--shard", "-1", "--shards", "2"),
        (data / "batches").exists()
    ) == (2, False)


def test_a_build_over_an_earlier_index_replaces_it_leaving_nothing_beside_it(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build over the index an earlier build wrote replaces it
    with the new one, leaving no other folder beside the downloads and the
    index.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    invoke("index", "games")
    fetched(("players/A.pgn", b"1. e4 *\n"), ("players/B.pgn", b"1. d4 *\n"))

    assert invoke("index", "games") == 0
    assert (
        PositionIndex.read(data / "index").positions.games,
        sorted(path.name for path in data.iterdir())
    ) == (2, ["batches", "downloads", "index"])


def test_a_build_removes_a_stray_file_beside_the_batches(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build removes a file that is not a batch folder from the
    `batches` folder and from the folder of its code, rather than failing.
    """
    fetched(("players/B.pgn", b'[White "B"]\n\n1. e4 *\n'))
    assert invoke("index", "games") == 0

    strays = [data / "batches" / ".DS_Store", data / "batches" / code() / ".DS_Store"]

    for stray in strays:
        stray.write_text("x")

    assert invoke("index", "games") == 0
    assert not any(stray.exists() for stray in strays)


def test_a_build_removes_each_batch_no_file_reads(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build removes a batch kept for bytes no fetched file
    holds now and the folder of batches kept for other code, keeping the
    batch of each file it reads.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    assert invoke("index", "games") == 0

    folder = data / "batches" / code()
    (folder / ("c" * 64 + "-0")).mkdir()
    (data / "batches" / "other").mkdir()

    assert invoke("index", "games") == 0
    assert (
        len(list(folder.iterdir())),
        sorted(
            path.name for path in (data / "batches").iterdir()
        )
    ) == (1, [code()])


def test_a_declared_file_not_yet_fetched_is_left_out_of_the_build(
    capsys   : CaptureFixture[str],
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    fetched  : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build reads only the declared files the manifest records,
    leaving out a file declared since the last fetch.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    declared("players/A.pgn", "players/B.pgn")

    assert invoke("index", "games") == 0
    assert capsys.readouterr().out.splitlines() == [
        "Read 1 game from https://example.com/players/A.pgn",
        f"Indexed 1 game into {data / 'index'}"
    ]


def test_a_file_changed_on_disk_since_its_fetch_exits_naming_it(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build where one fetched file was edited and another
    removed since the fetch exits nonzero naming both, and not the file left
    as it was fetched.
    """
    edited, _, removed = fetched(
        ("players/A.pgn", b"1. e4 *\n"),
        ("players/B.pgn", b"1. d4 *\n"),
        ("players/C.pgn", b"1. c4 *\n")
    )
    edited.path(data / "downloads").write_bytes(b"1. f4 *\n")
    removed.path(data / "downloads").unlink()

    assert invoke("index", "games") == (
        "These files changed on disk since their fetch, which `scotch fetch games`"
        " downloads again:\nhttps://example.com/players/A.pgn"
        "\nhttps://example.com/players/C.pgn"
    )


def test_a_file_whose_bytes_changed_is_read_again_rather_than_from_its_batch(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build after a file's bytes change reads the file again
    rather than the batch kept for its earlier bytes.
    """
    fetched(("players/A.pgn", b'[White "A"]\n\n1. e4 *\n'))

    assert invoke("index", "games") == 0

    fetched(("players/A.pgn", b'[White "A"]\n\n1. e4 *\n\n[White "B"]\n\n1. d4 *\n'))

    assert invoke("index", "games") == 0
    assert PositionIndex.read(data / "index").positions.games == 2


def test_a_shard_past_the_count_of_shards_exits_naming_both(
    fetched: Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a shard not below the count of shards exits nonzero naming
    both, keeping no batch.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))

    assert (
        invoke("index", "games", "--shard", "2", "--shards", "2")
        == "Shard 2 is not below the 2 shards"
    )


def test_an_index_build_clears_the_files_of_the_last_build(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build removes each file an earlier build left in the
    index folder, so a file of an earlier layout takes up no room on disk
    beside the new one.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    (data / "index").mkdir()
    (data / "index" / "positions.parquet").write_bytes(b"stale")

    assert invoke("index", "games") == 0
    assert not (data / "index" / "positions.parquet").exists()


def test_an_index_build_leaves_out_a_game_below_its_section_s_floor(
    capsys      : CaptureFixture[str],
    data        : Path,
    fetched     : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch
):
    """
    Asserts that a build reads the floor `sources.toml` sets for a file's
    section, indexing a game rated at the floor and counting one rated a
    point below it as left out.
    """
    sources = fetched(
        (
            "players/A.pgn",
            b'[WhiteElo "2499"]\n\n1. e4 *\n\n[WhiteElo "2500"]\n\n1. d4 *\n'
        )
    )
    monkeypatch.setattr(
        Sources,
        "read",
        classmethod(lambda cls: cls(floors={"Players": 2500}, sources=sources))
    )

    assert invoke("index", "games") == 0
    assert capsys.readouterr().out.splitlines() == [
        "Read 2 games from https://example.com/players/A.pgn, 1 left below 2500",
        f"Indexed 1 game into {data / 'index'}"
    ]


def test_an_index_build_reports_each_file_and_each_game_left_out(
    capsys  : CaptureFixture[str],
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build reads every fetched file in the order declared and
    prints, for each, the games read and a line per problem of a game left
    out naming its file, its place, and its players, then the games indexed.
    A game the second file repeats is indexed once, under the first, and
    the index is written beside a copy of the manifest the files were read
    under.
    """
    fetched(
        ("players/A.zip", zipped(("A.pgn", '[White "A"]\n\n1. e4 *\n'))),
        (
            "players/B.pgn",
            b'[White "A"]\n\n1. e4 *\n\n[White "B"]\n\n1. e4 e5 2. Qxf7 *\n\n'
            b'[Annotator "Padding that makes this file outweigh the zip"]\n'
            b'[White "C"]\n\n1. d4 *\n'
        )
    )

    assert invoke("index", "games") == 0
    assert capsys.readouterr().out.splitlines() == [
        "Read 1 game from https://example.com/players/A.zip",
        "Read 3 games from https://example.com/players/B.pgn",
        "Left out game 2 of https://example.com/players/B.pgn, B vs. ?: illegal san:"
        " 'Qxf7' in rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
        f"Indexed 2 games into {data / 'index'}"
    ]

    index = PositionIndex.read(data / "index")

    assert [index.game(number).origin.address for number in range(2)] == [
        "https://example.com/players/A.zip", "https://example.com/players/B.pgn"
    ]
    assert Manifest.read(data / "index") == Manifest.read(data / "downloads")


def test_an_index_build_with_nothing_fetched_exits_naming_the_folder(data: Path):
    """
    Asserts that a build where no file has been fetched exits nonzero naming
    the `downloads` folder it read.
    """
    assert invoke("index", "games") == (
        f"No file has been fetched under {data / 'downloads'}"
    )


def test_the_code_digest_changes_with_the_code_a_batch_runs(
    monkeypatch : MonkeyPatch,
    tmp_path    : Path
):
    """
    Asserts that the digest of the code a batch runs under changes where
    a source of the crate or a module of `scotch.games` does, and ignores
    the crate's `wasm.rs` and `target` folder and the extension built under
    `scotch.games`.
    """
    for folder in (
        "rust/src", "rust/target", "src/scotch/games",
        "src/scotch/index", "src/scotch/sources"
    ):
        (tmp_path / folder).mkdir(parents=True)

    (tmp_path / "rust" / "src" / "lib.rs").write_text("one")
    monkeypatch.setattr("scotch.cli.index.root", lambda: tmp_path)

    before = code()

    for ignored in (
        "rust/src/wasm.rs", "rust/target/built",
        "src/scotch/games/readers.cpython-315-darwin.so"
    ):
        (tmp_path / ignored).write_text("x")

    assert code() == before

    (tmp_path / "rust" / "src" / "lib.rs").write_text("two")

    assert code() != before

    (tmp_path / "rust" / "src" / "lib.rs").write_text("one")

    assert code() == before

    (tmp_path / "src" / "scotch" / "games" / "schemas.py").write_text("x")

    assert code() != before

    (tmp_path / "src" / "scotch" / "games" / "schemas.py").unlink()

    assert code() == before

    (tmp_path / "src" / "scotch" / "index" / "tables.py").write_text("x")

    assert code() != before

    (tmp_path / "src" / "scotch" / "index" / "tables.py").unlink()

    for path in (
        "rust/Cargo.lock", "rust/Cargo.toml", "src/scotch/sources/schemas.py", "uv.lock"
    ):
        (tmp_path / path).write_text("x")

        assert code() != before

        (tmp_path / path).unlink()

        assert code() == before
