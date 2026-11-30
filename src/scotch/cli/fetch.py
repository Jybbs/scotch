"""
Holds `games`, the `scotch fetch games` command, which downloads each file
the store's sources declare, run by the `data:fetch` task. `fetch_group`
registers it as the group the app imports by its path.
"""

from concurrent.futures import ThreadPoolExecutor
from cyclopts           import App
from rich.console       import Console, ConsoleOptions, RenderResult
from rich.filesize      import decimal
from rich.table         import Table
from rich.text          import Text

from scotch.cli.settings     import Settings
from scotch.cli.style        import PALETTE, console
from scotch.sources.fetchers import Fetcher
from scotch.sources.schemas  import Download, Manifest, Source, Sources


class Fetched:
    """
    What `scotch fetch games` prints once it has run: each file it fetched
    beside its section, its title, and its size, dropping the title and then
    the section where the console is too narrow for them, the count of files
    it found unchanged, and the count it fetched of all the files declared
    beside their size.
    """

    def __init__(self, fetched: tuple[tuple[Source, Download], ...], unchanged: int):
        self.fetched   = fetched
        self.unchanged = unchanged

    def __rich_console__(
        self,
        console : Console,
        options : ConsoleOptions
    ) -> RenderResult:
        count   = len(self.fetched) + self.unchanged
        ended   = f"{len(self.fetched):,} fetched of {count:,}"
        names   = [source.file.rpartition("/")[2] for source, _ in self.fetched]
        sizes   = [decimal(download.size_bytes) for _, download in self.fetched]
        columns = [
            [source.section for source, _ in self.fetched],
            [source.title for source, _ in self.fetched]
        ]
        # The label, the mark, the file, the size, and one cell between each
        # pair of columns.
        needed = 9 + 2 + max([len(ended), *map(len, names)]) + max(
            map(len, sizes),
            default = 0
        ) + 3
        shown = []

        for column in columns:
            needed += max(map(len, column), default=0) + 1

            if needed > options.max_width:
                break

            shown.append(column)

        table = Table.grid(padding=(0, 1))
        table.add_column(justify="right", width=9)
        table.add_column()
        table.add_column(min_width=len(ended), no_wrap=True)

        for _ in shown:
            table.add_column(no_wrap=True)

        table.add_column(justify="right")

        for at, (name, size, *cells) in enumerate(zip(names, sizes, *shown)):
            table.add_row(
                Text(
                    "fetched" if at == 0 else "",
                    PALETTE["submitted"] + PALETTE["strong"]
                ),
                Text("!", PALETTE["submitted"] + PALETTE["strong"]),
                Text(name, PALETTE["light"]),
                *(Text(cell, style) for cell, style in zip(
                    cells,
                    (PALETTE["accent"], PALETTE["mute"])
                )),
                Text(size, PALETTE["stored"])
            )

        table.add_row(
            Text("unchanged", PALETTE["mute"]),
            Text("=", PALETTE["mute"]),
            Text(f"{self.unchanged:,} files")
        )
        table.add_row(
            Text("result", PALETTE["accent"]),
            Text("+-", PALETTE["submitted"] + PALETTE["strong"]),
            Text(ended, PALETTE["strong"]),
            *[""] * len(shown),
            Text(
                decimal(sum(download.size_bytes for _, download in self.fetched)),
                PALETTE["stored"]
            )
        )

        yield table


def games():
    """
    Downloads each file `sources.toml` declares into the `downloads` folder
    of the data directory, in a folder named for the host of its address,
    and records each one in the `manifest.json` beside them. A file the
    manifest records is fetched again where the server reports it changed
    since, where the copy on disk no longer holds the bytes recorded, or
    where the server sent it with no entity tag to ask about.

    Sends the requests concurrently, one thread per file up to 32, and
    records each file in the order declared.

    Prints each file fetched with its section, its title, and its size,
    then the count of files unchanged and the count fetched of all the files
    declared beside their size, and exits nonzero naming the file and the
    error where the server answers with an error status, where a request
    fails once every retry has, where the connection breaks while the file
    downloads, which no retry covers, or where the file cannot be written,
    leaving no partial file behind.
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

    failure   = None
    fetched   = []
    unchanged = 0

    with ThreadPoolExecutor(max_workers=max(1, min(len(sources), 32))) as pool:
        for source, download in zip(sources, pool.map(fetch, sources)):
            if isinstance(download, OSError):
                failure = failure or f"Could not fetch {source.address}: {download}"
                continue

            if download is recorded.get(source.address):
                unchanged += 1
            else:
                fetched.append((source, download))

            manifest = manifest.recording(source.address, download)

    if manifest.downloads != recorded:
        manifest.write(settings.downloads)

    console().print(Fetched(tuple(fetched), unchanged))

    if failure:
        raise SystemExit(failure)


fetch_group = App(name="fetch")
fetch_group.command(games)
