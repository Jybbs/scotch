"""
Holds `games`, the `scotch fetch games` command, which downloads each file
the store's sources declare, run by the `data:fetch` task. `fetch_group`
registers it as the group the app imports by its path.
"""

from concurrent.futures import ThreadPoolExecutor
from cyclopts           import App

from scotch.cli.settings     import Settings
from scotch.sources.fetchers import Fetcher
from scotch.sources.schemas  import Download, Manifest, Source, Sources


def games():
    """
    Downloads each file `sources.toml` declares into the `downloads` folder
    of the data directory, in a folder named for the host of its address,
    and records each one in the `manifest.json` beside them. A file the
    manifest records is fetched again where the server reports it changed
    since, where the copy on disk no longer holds the bytes recorded, or
    where the server sent it with no entity tag to ask about.

    Sends the requests concurrently, one thread per file up to the
    executor's default, and records and prints each file in the order
    declared.

    Prints one line per file, naming it as fetched or as unchanged, and
    exits nonzero naming the file and the error where the server answers
    with an error status, where a request fails once every retry has, where
    the connection breaks while the file downloads, which no retry covers,
    or where the file cannot be written, leaving no partial file behind.
    """
    settings = Settings()
    fetcher  = Fetcher(
        directory = settings.downloads,
        retries   = settings.retries,
        timeout_s = settings.timeout_s
    )
    manifest = Manifest.read(settings.downloads)
    recorded = manifest.downloads
    sources  = Sources.read().sources

    def fetch(source: Source) -> Download | OSError:
        """
        Downloads `source` on a worker thread, returning the `OSError`
        it raises so the main thread names the file and exits in declared
        order.
        """
        try:
            return fetcher.fetch(source, known=recorded.get(source.address))
        except OSError as error:
            return error

    failure = None

    with ThreadPoolExecutor(max_workers=max(1, min(len(sources), 32))) as pool:
        for source, download in zip(sources, pool.map(fetch, sources)):
            if isinstance(download, OSError):
                failure = failure or f"Could not fetch {source.address}: {download}"
                continue

            known    = recorded.get(source.address)
            manifest = manifest.recording(source.address, download)
            print(f"{'Unchanged' if download is known else 'Fetched'} {source.address}")

    if manifest.downloads != recorded:
        manifest.write(settings.downloads)

    if failure:
        raise SystemExit(failure)


fetch_group = App(name="fetch")
fetch_group.command(games)
