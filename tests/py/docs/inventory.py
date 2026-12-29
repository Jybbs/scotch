"""
Pins the files `scotch render docs` writes, meaning the outputs `Outputs`
declares with and without an index, the section and the example run the
commands page carries for each command, the figures the index measures, and
the Markdown files git tracks or would track, and that every declared output
renders into a fresh checkout and then reports no drift.
"""

from chess.svg        import PIECES
from collections.abc  import Callable, Iterable
from common.app       import invoke
from common.games     import line
from json             import loads
from pathlib          import Path
from pytest           import CaptureFixture, MonkeyPatch, Subtests, mark, param
from rich.style       import Style
from rich.text        import Text
from syrupy.assertion import SnapshotAssertion
from tomllib          import loads as from_toml

from scotch.cli              import app
from scotch.cli.settings     import Settings
from scotch.docs.census      import Census
from scotch.docs.commands    import Commands, commands
from scotch.docs.inventory   import Outputs, Run, drawings, terminal, tint, tracked
from scotch.docs.outputs     import Document, Figures, Footnotes, Region
from scotch.docs.project     import Project
from scotch.docs.tallies     import Tally
from scotch.games            import readers
from scotch.games.schemas    import Game, Origin
from scotch.identity.schemas import Identity
from scotch.index.schemas    import Note
from scotch.index.tables     import PositionIndex
from scotch.sources.schemas  import Download, Manifest, Sources

RUNS    = tuple(f"{verb}-{noun}" for verb, noun in commands(app) if verb != "cite")
STUDIED = ("plies", *(run for run in RUNS if run.split("-")[0] in {"match", "show"}))


def marked(*names: str) -> str:
    """
    Writes an empty region for each of `names`, as a page holds it before
    its first render.
    """
    return "".join(f"<!-- {name} -->\n<!-- /{name} -->\n\n" for name in names)


def measured() -> dict[str, str]:
    """
    Writes the pages an index fills a whole region of, as they stand before
    their first render.
    """
    return {
        "data/lengths.md"       : marked("lengths", "outcomes"),
        "data/omitted.md"       : marked("floors", "ledger"),
        "data/shared.md"        : marked("crowding", "parting", "partings"),
        "data/tags.md"          : marked("carried", "dated", "order"),
        "guide/matching.md"     : marked("gloss"),
        "guide/store.md"        : marked("archives"),
        "guide/studying.md"     : marked(*(f"run-{run}" for run in STUDIED)),
        "identity/palette.md"   : marked("series"),
        "methods/reading.md"    : marked("illegal"),
        "reference/commands.md" : marked(*(f"run-{run}" for run in RUNS))
    }


def test_a_run_writes_its_lines_as_the_styled_runs_a_terminal_colors():
    """
    Asserts that a run writes the text a pipe receives beside the same lines
    as runs of text, each naming its role or color, background, and weight
    once under `styles`, a run in the terminal's own color naming none and a
    line leaving no trailing space that draws no background, and that a run
    given as text keeps it as it stands.
    """
    text = Text.assemble(
        ("fetched", Style(bold=True, color="#7768c5")),
        " ",
        ("a", Style(bgcolor="#617b78", color="#ffffff")),
        (" ", Style(bgcolor="#617b78")),
        "   \nnext   "
    )

    assert Run("scotch fetch games", text, elided=True).painted() == {
        "columns" : 100,
        "command" : "scotch fetch games",
        "hang"    : 10,
        "lines"   : ["…", "fetched a", "next"],
        "spans"   : [
            [["…"]],
            [
                ["fetched", 0],
                [" "],
                ["a", 1],
                [" ", 2]
            ],
            [["next"]]
        ],
        "styles"  : [
            {"bold": True, "role": "accent"},
            {"background": "#617b78", "color": "#ffffff"},
            {"background": "#617b78"}
        ]
    }
    assert Run("scotch show game x", '[Event "x"]\n\n1. e4').painted()["spans"] == [
        [['[Event "x"]']],
        [[""]],
        [["1. e4"]]
    ]


def test_an_index_adds_the_files_written_from_it(
    checkout    : Callable[..., Path],
    monkeypatch : MonkeyPatch,
    scanned     : Callable[[Iterable[Game]], PositionIndex],
    snapshot    : SnapshotAssertion,
    stored      : list[Game],
    subtests    : Subtests,
    tally       : Tally,
    tmp_path    : Path
):
    """
    Asserts that an index adds these files and nothing else, each rendering
    from the index and its census:

    - The examples, holding the front page's and the Methods page's alone
    - The files the Data page lists, each beside its games by decade
    - The store the Data pages, the store page, and the Viewer read
    - The measures of the longest-run rule, each beside the sampled match it
      picks, which the Methods pages read
    - The output of each example run of the Guide, and the size of each folder
      under the data directory
    - The Viewer's match beside the demo game alone
    - The example run the README and the Guide carry, naming the stored game
      the demo line meets
    - The tables the Data pages, the store page, and the identity page set
      beneath their widgets, each the one its region names
    - The line the build prints for a game left out for an illegal move,
      set in a text block
    - The demo game's match file
    - The example run of each command whose output the index sets, the
      commands page's
    - The demo's match, each line of its report beside what it holds, then
      the Guide's example runs of a match, one cut to its first plies, the
      walkthrough pages holding the text their snapshot holds
    - The measured figures of each Markdown file, each the count its marker
      names, an example's under the example's name and the figure's, the
      length of the demo's address, and the bytes the downloads and the
      index take
    """
    note = Note(
        origin  = Origin(address="https://example.com/A.pgn", place=1),
        players = "A vs. B",
        problem = "illegal san: 'Ke3' in 4k3/8/8/8/8/8/8/4K3 w - - 0 1"
    )
    monkeypatch.setattr(Census, "illegal", lambda _, downloads: note)
    monkeypatch.setattr(Census, "store", tally)
    index = scanned(
        game.model_copy(
            update = {
                "origin": Origin(
                    address = "https://www.pgnmentor.com/players/Kasparov.zip",
                    place   = place
                )
            }
        )
        for place, game in enumerate(stored, start=1)
    )
    pages = {
        **measured(),
        "data/index.md": "<!-- decades -->\n<!-- /decades -->\n",

        "guide/index.md": (
            "Holds <!-- games -->0<!-- /games --> games and"
            " <!-- undated -->?<!-- /undated --> undated.\n\n"
            "Shares <!-- demo-run -->0<!-- /demo-run --> positions.\n"
        ),

        "guide/setup.md": (
            "Take <!-- downloads-size -->0 bytes<!-- /downloads-size --> and"
            " <!-- index-size -->0 bytes<!-- /index-size -->.\n"
        ),

        "reference/match.md": "Runs to <!-- link -->0<!-- /link --> characters.\n"
    }
    readme   = Path(".github/README.md")
    root     = checkout(pages)
    settings = Settings.model_construct(data=tmp_path / "data")

    (settings.downloads / "players").mkdir(parents=True)
    (settings.downloads / "players/Kasparov.zip").write_bytes(bytes(1_500))

    declared = Sources.read().sources
    manifest = Manifest.read(settings.downloads)

    for source in (*declared[:3], declared[-1]):
        manifest = manifest.recording(
            source.address,
            Download(etag=None, sha256="0" * 64, size_bytes=2_000)
        )

    manifest.write(settings.downloads)

    outputs = Outputs.measured(index, tracked(root), readme, root, settings)

    assert [(type(output), str(output.path)) for output in outputs] == [
        (Document, "docs/.vitepress/lib/rendered/examples.json"),
        (Document, "docs/public/matches/demo.json"),
        (Document, "docs/.vitepress/lib/rendered/files.json"),
        *(
            (Document, f"docs/.vitepress/lib/rendered/{name}.json")
            for name in ("omissions", "rules", "shared", "store", "tags", "tie")
        ),
        (Document, "docs/.vitepress/lib/rendered/runs.json"),
        (Document, "docs/.vitepress/lib/rendered/palette.json"),
        (Document, "docs/.vitepress/lib/rendered/disk.json"),
        (Document, "docs/.vitepress/lib/rendered/viewer.json"),
        (Region, ".github/README.md"),
        (Region, "docs/pages/data/index.md"),
        *[(Region, "docs/pages/data/lengths.md")] * 2,
        *[(Region, "docs/pages/data/omitted.md")] * 2,
        *[(Region, "docs/pages/data/shared.md")] * 3,
        *[(Region, "docs/pages/data/tags.md")] * 2,
        (Region, "docs/pages/guide/store.md"),
        (Region, "docs/pages/identity/palette.md"),
        (Region, "docs/pages/methods/reading.md"),
        (Region, "docs/pages/data/tags.md"),
        *[(Region, "docs/pages/reference/commands.md")] * len(RUNS),
        (Region, "docs/pages/guide/matching.md"),
        *[(Region, "docs/pages/guide/studying.md")] * len(STUDIED),
        *((Figures, f"docs/pages/{page}") for page in sorted(pages))
    ]
    assert len(Outputs.shipped(app, readme, root, index, settings).root) == (
        len(Outputs.shipped(app, readme, root).root) + len(outputs)
    )

    for output in outputs:
        if output.path != Path(".github/README.md"):
            output.write(root)

    text = {page: (root / "docs/pages" / page).read_text() for page in pages}

    assert loads((root / "docs/.vitepress/lib/rendered/store.json").read_text())[
        "files"
    ][0]["name"] == "Morphy"
    assert list(
        loads((root / "docs/.vitepress/lib/rendered/examples.json").read_text())
    ) == ["front", "methods"]

    viewer = loads((root / "docs/.vitepress/lib/rendered/viewer.json").read_text())

    assert (viewer["alone"]["span"], viewer["alone"]["stored"]) == (None, None)
    assert viewer["match"]["stored"]["headers"]["White"] == "Kasparov, Gary"
    assert [viewer[name]["submitted"]["moves"][0] for name in ("alone", "match")] == [
        "d4", "Nf3"
    ]
    assert "Holds <!-- games -->10<!-- /games --> games and" in text["guide/index.md"]
    assert "<!-- undated -->0<!-- /undated --> undated." in text["guide/index.md"]
    assert "<!-- demo-run -->43<!-- /demo-run -->" in text["guide/index.md"]
    assert tally.decades in text["data/index.md"]
    assert text["data/lengths.md"].index(tally.lengths) < text["data/lengths.md"].index(
        tally.outcomes
    )
    assert tally.archives in text["guide/store.md"]
    assert text["methods/reading.md"] == (
        f"<!-- illegal -->\n```text\n{note}\n```\n<!-- /illegal -->\n\n"
    )
    assert loads((root / "docs/public/matches/demo.json").read_text())["stored"][
        "headers"
    ]["White"] == "Kasparov, Gary"
    assert "<!-- link -->1,766<!-- /link -->" in text["reference/match.md"]

    for run in RUNS:
        with subtests.test(run=run):
            assert (
                f"<!-- run-{run} -->\n```bash\nscotch {run.replace('-', ' ', 1)}"
                in text["reference/commands.md"]
            )

    assert f"unchanged {len(declared) - 4:,} files\n" in text["reference/commands.md"]
    assert f"result 4 fetched of {len(declared):,}, 8.0 kB\n" in text[
        "reference/commands.md"
    ]
    assert " games into .cache/data/index\n" in text["reference/commands.md"]
    assert '\n[White "Kasparov, Gary"]\n' in text["reference/commands.md"]
    assert "index e4 ♙ 3 games\n" in text["reference/commands.md"]
    assert "scotch show game players/Kasparov.zip:1\n" in text["reference/commands.md"]
    assert text["guide/matching.md"].startswith(
        "<!-- gloss -->\n1. `stored players/Kasparov.zip:1  Kasparov, Gary vs."
        " Sosonko, Gennadi  Tilburg 1981` names the stored game as its file and"
        " its place there"
    )
    assert [
        line.split(". ", 1)[0]
        for line in text["guide/matching.md"].split(
            "<!-- /gloss -->"
        )[0].splitlines()[1:]
    ] == [str(number) for number in range(1, len(Outputs.glosses) + 1)]

    for run in STUDIED[1:]:
        with subtests.test(studied=run):
            assert text["reference/commands.md"].split(f"<!-- run-{run} -->")[1].split(
                f"<!-- /run-{run} -->"
            )[0] in text["guide/studying.md"]

    assert (
        f"scotch match game docs/public/games/demo.pgn --plies {Outputs.plies}\n"
        in text["guide/studying.md"]
    )
    assert "\n".join(
        text[page] for page in ("guide/matching.md", "guide/studying.md")
    ) == snapshot
    assert "<!-- downloads-size -->2.5 kB<!-- /downloads-size -->" in text[
        "guide/setup.md"
    ]
    assert "<!-- index-size -->0 bytes<!-- /index-size -->" in text["guide/setup.md"]

    runs = loads((root / "docs/.vitepress/lib/rendered/runs.json").read_text())

    assert sorted(runs) == sorted(
        (
            *RUNS,
            "fetch-clone", "match-demo", "match-demo-medium",
            "match-demo-narrow", "match-front", "plies"
        )
    )

    assert [
        runs[name]["columns"]
        for name in ("match-demo", "match-demo-medium", "match-demo-narrow")
    ] == [100, 72, 38]

    palette = loads((root / "docs/.vitepress/lib/rendered/palette.json").read_text())

    assert palette["strong"] == {"bold": True, "color": None}

    for name in ("match-demo", "match-demo-medium", "match-demo-narrow"):
        with subtests.test(columns=name):
            assert len(runs[name]["spans"]) == len(runs[name]["lines"])

    for name in ("fetch-games", "index-games", "show-game", "show-store"):
        with subtests.test(painted=name):
            assert [
                "".join(text for text, *_ in row) for row in runs[name]["spans"]
            ] == runs[name]["lines"]

    assert {"bold": True, "role": "accent"} in runs["index-games"]["styles"]
    assert {"background": "#617b78", "color": "#ffffff"} in runs["match-game"]["styles"]


@mark.parametrize(
    ("style", "tinted"),
    [
        param(None, {}, id="no-style"),
        param(Style(), {}, id="unset"),
        param(
            Style(color="#777573"),
            {"role": "mute"},
            id = "shared-color-takes-the-first-role"
        ),
        param(
            Style(bold=True, color="#3678b8"),
            {"bold": True, "role": "submitted"},
            id = "bold-role"
        ),
        param(Style(color="#123456"), {"color": "#123456"}, id="color-no-role-holds"),
        param(Style(bgcolor="#617b78"), {"background": "#617b78"}, id="background")
    ]
)
def test_a_style_names_the_palette_role_of_its_color_and_any_other_as_its_hex(
    style  : Style | None,
    tinted : dict[str, bool | str]
):
    """
    Asserts that a style reads as the role `PALETTE` names its color by, the
    first of the roles sharing one, and as its hex where no role holds it,
    leaving out each field it leaves unset.
    """
    assert tint(style) == tinted


@mark.parametrize(
    ("played", "sentence"),
    [
        param(
            [("e4", {"Date": "2000.01.02", "Result": "1-0"})],
            "From the <!-- earliest -->2000s<!-- /earliest -->,"
            " <!-- tied --><!-- /tied --> tie.\n",
            id = "one-game"
        ),
        param(
            [
                ("e4", {"Result": "1-0"}),
                ("d4", {"Result": "0-1"}),
                ("c4", {"Result": "1/2-1/2"})
            ],
            "From the <!-- earliest --><!-- /earliest -->,"
            " <!-- tied -->100%<!-- /tied --> tie.\n",
            id = "no-dated-game"
        )
    ]
)
def test_an_index_too_small_for_a_figure_renders_every_file_written_from_it(
    checkout : Callable[..., Path],
    played   : list[tuple[str, dict[str, str]]],
    scanned  : Callable[[Iterable[Game]], PositionIndex],
    sentence : str
):
    """
    Asserts that an index of one game, which no other stored game meets
    and which ends in one result, and an index of no dated game each render
    every file written from them, leaving empty each figure the index holds
    no value for.
    """
    index = scanned(
        line(
            san,
            origin = Origin(address="https://example.com/Mine.zip", place=place),
            **tags
        )
        for place, (san, tags) in enumerate(played, start=1)
    )
    readme = Path(".github/README.md")
    root   = checkout(
        {
            **measured(),
            "data/index.md": (
                "<!-- decades -->\n<!-- /decades -->\n\nFrom the"
                " <!-- earliest -->1740s<!-- /earliest -->,"
                " <!-- tied -->47%<!-- /tied --> tie.\n"
            )
        }
    )

    for output in Outputs.measured(
        index,
        tracked(root),
        readme,
        root,
        Settings.model_construct(data=root / ".cache/data")
    ):
        if output.path != readme:
            output.write(root)

    assert (root / "docs/pages/data/index.md").read_text().endswith(sentence)
    assert (root / "docs/pages/methods/reading.md").read_text() == (
        "<!-- illegal -->\n\n<!-- /illegal -->\n\n"
    )


@mark.parametrize(
    "argv",
    [
        param(("match", "game", str(Outputs.demo.path), "--top", "1"), id="match-game"),
        param(("match", "games", str(Outputs.demo.path)), id="match-games"),
        param(
            ("match", "game", str(Outputs.demo.path), "--plies", str(Outputs.plies)),
            id = "match-game-plies"
        ),
        param(("show", "game", "players/Kasparov.zip:1"), id="show-game"),
        param(
            ("show", "position", "1.", "Nf3", "Nf6", "2.", "c4", "--top", "1"),
            id = "show-position"
        )
    ]
)
def test_each_example_run_holds_what_its_command_prints(
    argv        : tuple[str, ...],
    capsys      : CaptureFixture[str],
    checkout    : Callable[..., Path],
    monkeypatch : MonkeyPatch,
    scanned     : Callable[[Iterable[Game]], PositionIndex],
    stored      : list[Game],
    tally       : Tally
):
    """
    Asserts that the output beneath each example run whose lines the index
    alone sets is what the command prints against that index.
    """
    monkeypatch.setattr(Census, "store", tally)
    monkeypatch.setattr(Outputs, "position", "1. Nf3 Nf6 2. c4")
    monkeypatch.setattr(Outputs, "top", 1)
    index = scanned(
        game.model_copy(
            update = {
                "origin": Origin(
                    address = "https://www.pgnmentor.com/players/Kasparov.zip",
                    place   = place
                )
            }
        )
        for place, game in enumerate(stored, start=1)
    )
    root = checkout(measured())

    for output in Outputs.measured(
        index,
        tracked(root),
        Path(".github/README.md"),
        root,
        Settings.model_construct(data=root / ".cache/data")
    ):
        if output.path in {Outputs.commands, Outputs.guide / "studying.md"}:
            output.write(root)

    monkeypatch.chdir(root)
    monkeypatch.setenv("COLUMNS", "100")
    monkeypatch.setattr(Settings, "opened", lambda _: index)
    invoke(*argv)
    pages = "".join(
        (root / page).read_text()
        for page in (Outputs.commands, Outputs.guide / "studying.md")
    )

    printed = "".join(
        f"{line.rstrip()}\n" for line in capsys.readouterr().out.splitlines()
    )

    assert f"```text\n{printed}```" in pages


def test_every_declared_output_renders_and_then_holds_its_rendering(
    checkout : Callable[..., Path],
    snapshot : SnapshotAssertion,
    subtests : Subtests
):
    """
    Asserts that each output declared without an index writes into a fresh
    checkout whose pages hold their markers, and that each then reports no
    drift, the pieces written in the order of their names, the favicon and
    the README nameplate colored in both schemes, each lockup's wordmark and
    tagline filled in the colors their roles take in its scheme, the front
    page's tagline filled in from the identity, and the walkthrough pages
    holding the text their snapshot holds.
    """
    root = checkout(
        {
            "data/files.md": marked(
                "layout",
                "manifest",
                "columns",
                "sections",
                "warning"
            ),

            "data/index.md"       : "Holds <!-- files -->0<!-- /files --> files.\n",
            "data/sources.md"     : "<!-- sources -->\n<!-- /sources -->\n",
            "develop/tasks.md"    : "<!-- tasks -->\n<!-- /tasks -->\n",
            "guide/matching.md"   : marked("refused"),
            "guide/setup.md"      : marked("install", "steps", "checks"),
            "guide/store.md"      : "<!-- source -->\n<!-- /source -->\n",
            "identity/faces.md"   : marked("faces", "pieces"),
            "identity/marks.md"   : marked("marks", "construction"),
            "index.md"            : "<!-- tagline --><!-- /tagline -->\n",
            "develop/citing.md"   : marked("command-cite-source", "run-cite-source"),
            "identity/palette.md" : marked("palette", "roles"),

            "reference/commands.md": marked(
                *(
                    f"command-{verb}-{noun}"
                    for verb, noun in commands(app)
                    if verb != "cite"
                )
            ),

            "reference/settings.md" : marked("settings", "order", "origin"),
            "reference/terms.md"    : "<!-- terms -->\n<!-- /terms -->\n",
            "reference/match.md"    : marked("export", "side", "span")
        }
    )
    outputs = Outputs.shipped(app, Path(".github/README.md"), root)

    for output in outputs:
        output.write(root)

    citing = (root / "docs/pages/develop/citing.md").read_text()
    data   = (root / "docs/pages/data/index.md").read_text()
    front  = (root / "docs/pages/index.md").read_text()
    pages  = (root / "docs/pages/reference/commands.md").read_text()
    store  = (root / "docs/pages/guide/store.md").read_text()

    assert [*output.problems(root) for output in outputs] == []
    assert f"<!-- files -->{len(Sources.read().sources):,}<!-- /files -->" in data
    assert "|---|---|---|" in (root / "docs/pages/data/sources.md").read_text()
    assert front == f"<!-- tagline -->{Identity().tagline}<!-- /tagline -->\n"
    assert "\n".join(
        (root / "docs/pages/guide" / page).read_text()
        for page in ("setup.md", "matching.md")
    ) == snapshot
    assert from_toml(store.split("```toml\n")[1].split("\n```")[0]) == {
        "floors"  : Sources.read().floors,
        "sources" : [Sources.read().sources[0].model_dump(
            exclude_none = True,
            mode         = "json"
        )]
    }

    sections = Commands(app=app)

    for verb, noun in commands(app):
        with subtests.test(command=f"{verb} {noun}"):
            section = sections.section(verb, noun)

            assert f"<!-- command-{verb}-{noun} -->\n{section}\n" in (
                citing if verb == "cite" else pages
            )

    assert "```text\n[^zobrist1970]: Zobrist, Albert L. 1970." in citing
    assert loads(
        (root / "docs/public/matches/alone.json").read_text()
    )["stored"] is None
    assert Project.installed().badges(Path(".github/README.md")) in (
        root / ".github/README.md"
    ).read_text()

    for scheme, hexed in (
        ("dark", "#e3c3a3"),
        ("dark", "#8db0d2"),
        ("dark", "#a1a09e"),
        ("light", "#764017"),
        ("light", "#165587"),
        ("light", "#4f4e4e")
    ):
        with subtests.test(color=hexed, scheme=scheme):
            assert (root / "docs/assets" / f"lockup-{scheme}.svg").read_text().count(
                hexed
            ) == 1

    assert loads((root / "docs/.vitepress/lib/rendered/identity.json").read_text())[
        "tagline"
    ] == "Find the grandmaster game closest to yours."
    assert list(
        loads((root / "docs/.vitepress/lib/rendered/pieces.json").read_text())
    ) == sorted(PIECES)
    assert loads(
        (root / "docs/.vitepress/lib/rendered/ratings.json").read_text()
    ) == {"ceiling": readers.CEILING}
    assert (root / "docs/assets/nameplate.svg").read_text() == (
        "<svg><!-- colors -->\n"
        "<style>svg{--sc-page:#f2f1ee;--sc-ink:#1a1a1a;--sc-run:#764017;"
        "--sc-mark-accent:#165587}@media (prefers-color-scheme:dark){"
        "svg{--sc-page:#1a1a1a;--sc-ink:#f2f1ee;--sc-run:#e3c3a3;"
        "--sc-mark-accent:#8db0d2}}</style>\n"
        "<!-- /colors --><style>motion</style></svg>"
    )
    assert (root / "docs/assets/favicon.svg").read_text() == (
        '<svg viewBox="0 0 1 1"><style>path{fill:#764017}'
        'path[data-role="mark_accent"]{fill:#165587}'
        "@media (prefers-color-scheme:dark){path{fill:#e3c3a3}"
        'path[data-role="mark_accent"]{fill:#8db0d2}}</style>'
        '<path d="M1 1M1 1M1 1"/>'
        '<path data-role="mark_accent" d="M1 1M1 1M1 1"/></svg>'
    )


def test_shipped_declares_the_files_written_from_declarations(
    checkout: Callable[..., Path]
):
    """
    Asserts that the outputs declared with no index are these, in
    this order:

    - The identity's JSON, the commands and data files, the match file's
      fields, the games matching refuses, the numbers each move of the
      Methods page's line turns in its key, the home squares of the pieces,
      the keys of each game the site serves, the marks' JSON, the pieces'
      JSON, and the terms' JSON
    - The favicon, each lockup, and the README nameplate's colors
    - The README's badges, then the install steps of the README and of the
      Guide's setup walkthrough
    - The setup walkthrough's install steps each beside what it does and the
      checks `mise doctor project` runs, then the games matching refuses
    - The table of sources, then the row of sources the store page copies
    - The Reference section's settings with their read order and root,
      tasks, identity tables, terms, data files, and match file
    - The section of each command the help lists, then the example run of
      the command whose output no index sets
    - The demo game's match file read with no index
    - The figures and the footnotes of each Markdown file
    """
    readme  = Path(".github/README.md")
    outputs = list(Outputs.shipped(app, readme, checkout({"page.md": ""})))

    assert [(type(output), str(output.path)) for output in outputs] == [
        (Document, "docs/.vitepress/lib/rendered/identity.json"),
        (Document, "docs/.vitepress/lib/rendered/commands.json"),
        (Document, "docs/.vitepress/lib/rendered/exported.json"),
        (Document, "docs/.vitepress/lib/rendered/refused.json"),
        (Document, "docs/.vitepress/lib/rendered/hashing.json"),
        (Document, "docs/.vitepress/lib/rendered/homes.json"),
        (Document, "docs/.vitepress/lib/rendered/keys.json"),
        (Document, "docs/.vitepress/lib/rendered/marks.json"),
        (Document, "docs/.vitepress/lib/rendered/pieces.json"),
        (Document, "docs/.vitepress/lib/rendered/ratings.json"),
        (Document, "docs/.vitepress/lib/rendered/terms.json"),
        (Document, "docs/assets/favicon.svg"),
        (Document, "docs/assets/lockup-dark.svg"),
        (Document, "docs/assets/lockup-light.svg"),
        (Region, "docs/assets/nameplate.svg"),
        (Region, ".github/README.md"),
        (Region, ".github/README.md"),
        *[(Region, "docs/pages/guide/setup.md")] * 3,
        (Region, "docs/pages/guide/matching.md"),
        (Region, "docs/pages/data/sources.md"),
        (Region, "docs/pages/guide/store.md"),
        *[(Region, "docs/pages/data/files.md")] * 5,
        (Region, "docs/pages/develop/tasks.md"),
        *[(Region, "docs/pages/identity/faces.md")] * 2,
        *[(Region, "docs/pages/identity/marks.md")] * 2,
        *[(Region, "docs/pages/identity/palette.md")] * 2,
        *[(Region, "docs/pages/reference/match.md")] * 3,
        *[(Region, "docs/pages/reference/settings.md")] * 3,
        (Region, "docs/pages/reference/terms.md"),
        (Region, "docs/pages/develop/citing.md"),
        *[(Region, "docs/pages/reference/commands.md")] * (len(
            list(commands(app))
        ) - 1),
        (Region, "docs/pages/develop/citing.md"),
        (Document, "docs/public/matches/alone.json"),
        (Figures, "docs/pages/page.md"),
        (Footnotes, "docs/pages/page.md")
    ]


def test_the_piece_drawings_the_repository_carries_match_the_set_python_chess_draws():
    """
    Asserts that the SVG files `scotch.docs` carries for Colin M.L.
    Burnett's set read back as the drawings `chess.svg` holds for the same
    pieces, so the site draws the pieces it always has.
    """
    assert drawings() == dict(sorted(PIECES.items()))


def test_the_readme_example_is_a_picture_of_the_run_in_each_scheme_and_tier():
    """
    Asserts that the README's example shows a still to a reader asking for
    less motion and the animation to any other, in each scheme and width
    tier, described by the command and its output.
    """
    shown = terminal("scotch match game a.pgn", "  stored <a>\nnext")

    assert shown.count("(prefers-reduced-motion: reduce)") == 6
    assert shown.count('.png"') == 6
    assert shown.count('.gif"') == 6
    assert 'alt="$ scotch match game a.pgn&#10;  stored &lt;a&gt;&#10;next"' in shown


def test_tracked_lists_each_markdown_file_gitignore_leaves_in_with_no_repository(
    tmp_path: Path
):
    """
    Asserts that the Markdown files read under a folder no git repository
    holds, as in an export with no `.git`, are each one holding text that
    `.gitignore` leaves in, in path order, so an ignored folder and an empty
    file stay out.
    """
    for name, text in {
        ".cache/n.md" : "Cached.\n",
        ".gitignore"  : "/.cache/\n",
        "a/c.md"      : "C.\n",
        "b.md"        : "B.\n",
        "empty.md"    : "",
        "notes.txt"   : "Text.\n"
    }.items():
        (path := tmp_path / name).parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)

    assert tracked(tmp_path) == [Path("a/c.md"), Path("b.md")]
