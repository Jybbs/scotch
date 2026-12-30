"""
Pins what `scotch index games` prints and writes for the files a fetch left
under the data directory, read across a pool of processes, and the problem
it names where it exits nonzero.
"""

from collections.abc  import Callable
from common.app       import invoke
from common.sources   import FULL, fill, serve, zipped
from fcntl            import LOCK_EX, LOCK_NB, flock
from os               import O_RDONLY, close, open as descriptor
from pathlib          import Path
from pytest           import CaptureFixture, MonkeyPatch, mark, raises
from re               import DOTALL, escape, sub
from responses        import RequestsMock
from subprocess       import run
from syrupy.assertion import SnapshotAssertion
from tomllib          import loads

from scotch.cli.index       import Indexed, Tally, code
from scotch.cli.settings    import root
from scotch.cli.style       import plain
from scotch.games           import readers
from scotch.games.schemas   import Origin
from scotch.index.schemas   import Note
from scotch.index.tables    import PositionIndex
from scotch.sources.schemas import Manifest, Source, Sources


def named(printed: str) -> str:
    """
    Writes `printed` with the index folder it names, which the console folds
    across lines at its width, as `<index>`.
    """
    return sub(
        r"games? into .*?index *\n(?= *\n|\Z)",
        "games into <index>\n",
        printed,
        flags = DOTALL
    )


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


def test_a_build_leaves_unrelated_files_beside_the_batches(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that pruning batches leaves unrelated files alone.
    """
    fetched(("players/B.pgn", b'[White "B"]\n\n1. e4 *\n'))
    assert invoke("index", "games") == 0

    strays = [data / "batches" / ".DS_Store", data / "batches" / code() / ".DS_Store"]

    for stray in strays:
        stray.write_text("x")

    assert invoke("index", "games") == 0
    assert all(stray.exists() for stray in strays)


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
    (folder / ("a" * 64 + "-" + "c" * 64 + "-0")).mkdir()
    (data / "batches" / ("d" * 64)).mkdir()

    assert invoke("index", "games") == 0
    assert (
        len(list(folder.iterdir())),
        sorted(
            path.name for path in (data / "batches").iterdir()
        )
    ) == (1, [code()])


def test_a_build_removes_what_a_killed_build_left_staged(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build removes the staging folder a killed build left
    beside the index and the one left beside a batch.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    assert invoke("index", "games") == 0

    folder = data / "batches" / code()
    [kept] = folder.iterdir()
    left   = [data / "index.part-killed", folder / f"{kept.name}.part-killed"]

    for staging in left:
        (staging / "index").mkdir(parents=True)

    assert invoke("index", "games") == 0
    assert not any(staging.exists() for staging in left)


def test_a_build_retires_the_backup_and_leaves_other_staging_alone(
    data    : Path,
    fetched : Callable[..., tuple[Source, ...]]
):
    """
    Asserts that a build retires the old generation without removing another
    writer’s staging folder.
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
    ) == (["batches", "downloads", "index", "index.part"], False)


def test_a_declared_file_not_yet_fetched_is_left_out_of_the_build(
    capsys   : CaptureFixture[str],
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    fetched  : Callable[..., tuple[Source, ...]],
    snapshot : SnapshotAssertion
):
    """
    Asserts that a build reads only the declared files the manifest records,
    leaving out a file declared since the last fetch.
    """
    fetched(("players/A.pgn", b"1. e4 *\n"))
    declared("players/A.pgn", "players/B.pgn")

    assert invoke("index", "games") == 0
    assert named(capsys.readouterr().out) == snapshot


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
    monkeypatch : MonkeyPatch,
    snapshot    : SnapshotAssertion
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
    assert named(capsys.readouterr().out) == snapshot


def test_an_index_build_prints_each_note_that_names_no_illegal_move():
    """
    Asserts that a build prints each note of a game left out for another
    reason, a variant the reader does not play, beside the games left out
    for an illegal move.
    """
    printed = plain(
        Indexed(
            directory = Path("index"),
            floors    = {"Players": 2500},
            notes     = [Note(
                origin  = Origin(address="https://example.com/A.zip", place=4),
                players = "A vs. B",
                problem = "variant"
            )],
            tallies = {
                "Players": Tally(
                    files   = 1,
                    indexed = 1,
                    read    = 2,
                    unread  = 1
                )
            }
        )
    )

    assert "other" in printed
    assert "Left out game 4 of https://example.com/A.zip, A vs. B: variant" in printed


def test_an_index_build_reports_each_file_and_each_game_left_out(
    capsys   : CaptureFixture[str],
    data     : Path,
    fetched  : Callable[..., tuple[Source, ...]],
    snapshot : SnapshotAssertion
):
    """
    Asserts that a build reads every fetched file in the order declared and
    prints, for each section, the games read and left out, then a line per
    problem of a game left out naming its file, its place, and its players.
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
    assert named(capsys.readouterr().out) == snapshot

    index = PositionIndex.read(data / "index")

    assert [index.game(number).origin.address for number in range(2)] == [
        "https://example.com/players/A.zip", "https://example.com/players/B.pgn"
    ]
    assert Manifest.read(data / "index") == Manifest.read(data / "downloads")


def test_an_index_build_shares_the_download_lock_with_the_fetch_command(
    data        : Path,
    declared    : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch,
    web         : RequestsMock
):
    """
    Asserts that the fetch holds the downloads lock while it writes its
    manifest, and that the build reads the manifest the fetch recorded.
    """
    serve("https://example.com/players/A.pgn", b"1. e4 *\n", web=web)
    declared("players/A.pgn")
    write    = Manifest.write
    recorded = []

    def writing(current: Manifest, directory: Path):
        """
        Probes through a separate descriptor without waiting on this build.
        """
        handle = descriptor(data / "downloads", O_RDONLY)
        try:
            with raises(BlockingIOError):
                flock(handle, LOCK_EX | LOCK_NB)
        finally:
            close(handle)
        write(current, directory)
        recorded.append(current)

    monkeypatch.setattr(Manifest, "write", writing)
    assert invoke("fetch", "games") == 0
    assert invoke("index", "games") == 0
    assert len(recorded) == 2 and recorded[0] == recorded[1]


def test_an_index_build_with_nothing_fetched_exits_naming_the_folder(data: Path):
    """
    Asserts that a build where no file has been fetched exits nonzero naming
    the `downloads` folder it read.
    """
    assert invoke("index", "games") == (
        f"No file has been fetched under {data / 'downloads'}"
    )


@mark.parametrize(
    "changed",
    [
        "games/schemas.py",
        f"games/{Path(readers.__file__).name}",
        "index/tables.py", "sources/schemas.py"
    ]
)
def test_an_installed_digest_changes_with_the_installed_code(
    changed   : str,
    installed : Path
):
    """
    Asserts that the digest of the code a batch runs under, taken from
    an install outside the checkout, changes where an installed module
    `code.txt` lists or the native reader beside it does, and returns once
    the file does.
    """
    path = installed / changed
    path.parent.mkdir(exist_ok=True)
    path.write_text("one")

    before = code()

    path.write_text("two")

    assert code() != before

    path.write_text("one")

    assert code() == before


def test_an_installed_digest_reads_no_file_of_the_checkout(
    installed : Path,
    tmp_path  : Path
):
    """
    Asserts that the digest an install outside the checkout takes stays put
    where a module of the checkout the command runs in is added or changes.
    """
    tables = tmp_path / "checkout/src/scotch/index/tables.py"
    before = code()

    tables.write_text("one")

    assert code() == before

    tables.write_text("two")

    assert code() == before


def test_every_reader_of_a_batchs_code_reads_the_one_list():
    """
    Asserts that `data:index` reads `pyproject.toml`, `sources.toml`,
    and each file `code.txt` lists less its `!` paths, and writes under
    `SCOTCH_DATA`, that `data:publish` reads and writes under it too, and
    that the `♟️ Deploy` key hashes the list the step before it reads.
    """
    base = root()
    data = "{{ get_env(name='SCOTCH_DATA', default='.cache/data') }}"

    index, publish = (
        loads(
            "\n".join(
                line.removeprefix("#MISE")
                for line in (base / f".mise/tasks/data/{task}").read_text().splitlines()
                if line.startswith("#MISE")
            )
        )
        for task in ("index", "publish")
    )
    *declared, expanded = index["sources"]
    command = expanded.removeprefix('{{ exec(command="').removesuffix('") }}')

    assert declared == [
        f"{data}/downloads/**",
        "pyproject.toml", "src/scotch/sources/sources.toml", "src/scotch/index/code.txt"
    ]
    assert index["outputs"] == [f"{data}/index"]
    assert publish["sources"] == [f"{data}/index/**"]
    assert publish["outputs"] == [f"{data}/store"]

    covered = run(
        ["bash", "-c", command],
        capture_output = True,
        check          = True,
        cwd            = base,
        text           = True
    ).stdout.strip("{}\n").split(",")

    assert "src/scotch/index/tables.py" in covered
    assert "rust/src/wasm.rs" not in covered
    assert "HASH: ${{ hashFiles(steps.paths.outputs.list) }}" in (
        base / ".github/workflows/deploy.yml"
    ).read_text()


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
    (tmp_path / "src/scotch/index/code.txt").write_text(
        (root() / "src/scotch/index/code.txt").read_text()
    )
    monkeypatch.setattr("scotch.cli.index.root", lambda: tmp_path)
    monkeypatch.setattr(
        "scotch.cli.index.__file__",
        str(tmp_path / "src/scotch/cli/index.py")
    )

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
