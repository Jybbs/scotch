"""
Pins what `scotch fetch games` prints and records for the files declared to
it, against the answers `responses` registers in place of the network, the
settings its requests run under, and the problem it names where it exits
nonzero.
"""

from collections.abc  import Callable
from common.app       import invoke
from common.sources   import FULL, fill, serve
from pathlib          import Path
from pytest           import CaptureFixture, MonkeyPatch, mark
from responses        import RequestsMock
from syrupy.assertion import SnapshotAssertion

from scotch.sources.schemas import Manifest, Source


def test_a_downloads_folder_that_cannot_be_made_exits_naming_it(data: Path):
    """
    Asserts that a fetch where a file stands in the place of the downloads
    folder exits nonzero naming the folder and the error.
    """
    folder = data / "downloads"
    folder.write_bytes(b"")

    assert str(invoke("fetch", "games")).startswith(f"Could not write {folder}: ")


def test_a_failed_request_exits_naming_the_file_and_keeps_the_ones_before(
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    web      : RequestsMock
):
    """
    Asserts that a fetch reaching a file the server answers 404 Not Found
    for exits nonzero naming its address and the error, while the manifest
    keeps each file fetched before it.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    web.get("https://example.com/players/B.zip", status=404)
    first, _ = declared("players/A.zip", "players/B.zip")

    assert invoke("fetch", "games") == (
        "Could not fetch https://example.com/players/B.zip: 404 Client Error:"
        " Not Found for url: https://example.com/players/B.zip"
    )
    assert list(Manifest.read(data / "downloads").downloads) == [first.address]


def test_a_failed_request_keeps_the_files_fetched_after_it(
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    web      : RequestsMock
):
    """
    Asserts that a fetch where the second of three files answers 404 Not
    Found exits nonzero naming it, while the manifest lists the first and
    the third, so the files on disk match the manifest.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    web.get("https://example.com/players/B.zip", status=404)
    serve("https://example.com/players/C.zip", b"c", web=web)
    first, _, third = declared("players/A.zip", "players/B.zip", "players/C.zip")

    assert invoke("fetch", "games") != 0
    assert list(Manifest.read(data / "downloads").downloads) == [
        first.address, third.address
    ]


def test_a_failed_write_exits_naming_the_file_and_leaves_no_partial_file(
    data        : Path,
    declared    : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch,
    web         : RequestsMock
):
    """
    Asserts that a fetch whose download stops partway on a full disk exits
    nonzero naming its address and the error, as a failed request does,
    leaving no partial file beside where it would land.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    [source] = declared("players/A.zip")
    fill(monkeypatch)

    assert invoke("fetch", "games") == (
        f"Could not fetch https://example.com/players/A.zip: {FULL}"
    )
    assert not any(source.path(data / "downloads").parent.iterdir())


def test_a_fetch_prints_each_file_and_records_it_beside_them(
    capsys   : CaptureFixture[str],
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    snapshot : SnapshotAssertion,
    web      : RequestsMock
):
    """
    Asserts that a fetch downloads each declared file under the `downloads`
    folder of the data directory, prints each as fetched with the size it
    wrote and a total beneath, and records each in the manifest beside them
    in the order declared.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    serve("https://example.com/players/B.zip", b"b", web=web)
    sources = declared("players/A.zip", "players/B.zip")

    assert invoke("fetch", "games") == 0
    assert capsys.readouterr().out == snapshot
    assert list(Manifest.read(data / "downloads").downloads) == [
        source.address for source in sources
    ]
    assert [source.path(data / "downloads").read_bytes() for source in sources] == [
        b"a", b"b"
    ]


def test_a_fetch_where_two_files_fail_exits_naming_the_first_declared(
    declared : Callable[..., tuple[Source, ...]],
    web      : RequestsMock
):
    """
    Asserts that a fetch where the second and third of three files answer
    404 Not Found exits nonzero naming the second, the first failure in the
    order declared.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    web.get("https://example.com/players/B.zip", status=404)
    web.get("https://example.com/players/C.zip", status=404)
    declared("players/A.zip", "players/B.zip", "players/C.zip")

    assert str(invoke("fetch", "games")).startswith(
        "Could not fetch https://example.com/players/B.zip:"
    )


@mark.usefixtures("data")
def test_a_fetch_wraps_a_long_file_name_on_a_console_30_columns_wide(
    capsys      : CaptureFixture[str],
    declared    : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch,
    snapshot    : SnapshotAssertion,
    web         : RequestsMock
):
    """
    Asserts that a fetch on a console 30 columns wide wraps a file name
    longer than the room beside the gutter onto further lines, with no cell
    cut short.
    """
    name = "players/Long-File-Name-Of-2024-01-Games.zip"
    serve(f"https://example.com/{name}", b"a", web=web)
    declared(name)
    monkeypatch.setenv("COLUMNS", "30")

    assert invoke("fetch", "games") == 0

    out = capsys.readouterr().out

    assert "…" not in out
    assert out == snapshot


@mark.usefixtures("data")
def test_a_fetch_retries_each_request_the_times_the_settings_name(
    declared    : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch,
    queued      : RequestsMock
):
    """
    Asserts that a fetch under a `SCOTCH_RETRIES` of 1 sends a request no
    more than twice, exiting nonzero naming the file once the server answers
    503 to both, although the answer queued third is a 200.
    """
    for status in (503, 503, 200):
        queued.get("https://example.com/players/A.zip", status=status)

    declared("players/A.zip")
    monkeypatch.setenv("SCOTCH_RETRIES", "1")

    message = invoke("fetch", "games")

    assert message != 0
    assert message.startswith("Could not fetch https://example.com/players/A.zip:")
    assert "too many 503 error responses" in message
    assert len(queued.calls) == 2


@mark.usefixtures("data")
def test_a_fetch_sends_each_request_under_the_timeout_the_settings_name(
    declared    : Callable[..., tuple[Source, ...]],
    monkeypatch : MonkeyPatch,
    web         : RequestsMock
):
    """
    Asserts that each request a fetch sends carries the timeout, in seconds,
    that the `SCOTCH_TIMEOUT_S` variable names.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    declared("players/A.zip")
    monkeypatch.setenv("SCOTCH_TIMEOUT_S", "5")

    assert invoke("fetch", "games") == 0
    assert [call.request.req_kwargs["timeout"] for call in web.calls] == [5]


def test_a_second_fetch_counts_the_files_the_server_reports_unchanged(
    capsys   : CaptureFixture[str],
    data     : Path,
    declared : Callable[..., tuple[Source, ...]],
    snapshot : SnapshotAssertion,
    web      : RequestsMock
):
    """
    Asserts that fetching again prints each file the server reports
    unchanged as such and leaves the manifest as the first fetch wrote it.
    """
    serve("https://example.com/players/A.zip", b"a", web=web)
    [source] = declared("players/A.zip")
    invoke("fetch", "games")
    manifest = Manifest.read(data / "downloads")
    capsys.readouterr()

    assert list(manifest.downloads) == [source.address]
    assert invoke("fetch", "games") == 0
    assert capsys.readouterr().out == snapshot
    assert Manifest.read(data / "downloads") == manifest
