"""
Holds `games`, the `scotch fetch games` command, which downloads each file
the store's sources declare, run by the `data:fetch` task. `fetch_group`
registers it as the group the app imports by its path.
"""

from concurrent.futures import ThreadPoolExecutor
from cyclopts           import App
from rich.console       import Console, ConsoleOptions, RenderResult, RenderableType
from rich.filesize      import decimal
from rich.style         import Style
from rich.table         import Table
from rich.text          import Text

from scotch.cli.settings     import Settings
from scotch.cli.style        import GUTTER, PALETTE, console, counted, figure, gutter
from scotch.sources.fetchers import Fetcher
from scotch.sources.schemas  import Download, Manifest, Source, Sources
from scotch.sources.writers  import locked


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
        names   = [source.file.rpartition("/")[2] for source, _ in self.fetched]
        sizes   = [decimal(download.size_bytes) for _, download in self.fetched]
        columns = [
            [source.section for source, _ in self.fetched],
            [source.title for source, _ in self.fetched]
        ]
        # The gutter, then the file, the size, and one cell between each pair
        # of columns.
        needed = GUTTER + max(map(len, names), default=0) + max(
            map(len, sizes),
            default = 0
        ) + 1
        shown = []

        for column in columns:
            needed += max(map(len, column), default=0) + 1

            if needed > options.max_width:
                break

            shown.append(column)

        table = Table.grid(padding=(0, 1))
        table.add_column(overflow="fold")

        for _ in shown:
            table.add_column(no_wrap=True)

        table.add_column(justify="right")

        for name, size, *cells in zip(names, sizes, *shown):
            table.add_row(
                Text(name, PALETTE["light"]),
                *(Text(cell, style) for cell, style in zip(
                    cells,
                    (Style(color=PALETTE["accent"].color), PALETTE["mute"])
                )),
                Text(size, PALETTE["stored"])
            )

        yield gutter(
            *[("fetched", table)] if self.fetched else [],
            *self.tally()
        )

    def tally(self) -> list[tuple[str, RenderableType]]:
        """
        Lists the rows that close the output: the count of files unchanged
        and the count fetched of all the files declared beside their size.
        """
        return [
            (
                "unchanged",
                counted(self.unchanged, "file")
            ),
            (
                "result",
                Text.assemble(
                    figure(len(self.fetched)),
                    (" fetched of ", PALETTE["mute"]),
                    figure(len(self.fetched) + self.unchanged),
                    (
                        ", " + decimal(
                            sum(download.size_bytes for _, download in self.fetched)
                        ),
                        PALETTE["stored"]
                    )
                )
            )
        ]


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
    try:
        settings.downloads.mkdir(exist_ok=True, parents=True)
    except OSError as error:
        raise SystemExit(f"Could not write {settings.downloads}: {error}")

    with locked(settings.downloads):
        refresh(settings)


def refresh(settings: Settings):
    """
    Downloads each declared file into the downloads folder, records it in
    the manifest, and prints what the run fetched.
    """
    fetcher = Fetcher(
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
