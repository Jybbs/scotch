<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/assets/lockup-dark.svg">
  <img src="../docs/assets/lockup-light.svg" alt="scotch. Find the grandmaster game closest to yours." width="560">
</picture>

<!-- badges -->
[![Python](../docs/assets/badges/python.svg)![3.15+](https://img.shields.io/badge/3.15+-764017?style=for-the-badge)](https://www.python.org/)
[![Coverage](../docs/assets/badges/coverage.svg)![percent](https://img.shields.io/badge/dynamic/json?url=https://scotch.fyi/coverage.json&query=%24&suffix=%25&style=for-the-badge&label=&color=764017)](https://github.com/Jybbs/scotch/actions/workflows/deploy.yml?query=branch%3Amain)
[![Docs](../docs/assets/badges/docs.svg)![Docs](https://img.shields.io/badge/Docs-764017?style=for-the-badge)](https://scotch.fyi/)
<!-- /badges -->

</div>

---

## ♟️ About

***Scotch*** reads a chess game you played from a Portable Game Notation (PGN) file, finds the grandmaster game sharing the longest unbroken run of positions with it, and shows how that game continued from the last position the two share. A game reaching a stored position by another order of moves still meets it there, since each position is matched by its key rather than by the moves reaching it, as **[Methods](https://scotch.fyi/methods/)** sets out.

<a href="https://scotch.fyi/viewer/">
<picture>
  <source media="(prefers-color-scheme: light)" srcset="../docs/assets/readme/preview-light.gif">
  <img src="../docs/assets/readme/preview-dark.gif" alt="Two boards step through a game and the grandmaster game it reaches by another order of moves, their rings turning one shared color while the two show one position, until the games part." width="100%">
</picture>
</a>

The store behind it holds <!-- games -->1,147,017<!-- /games --> games read from the <!-- files -->1,465<!-- /files --> files [PGN Mentor](https://www.pgnmentor.com/files.html) publishes under its Players, Events, and Openings sections, an Openings game kept only where one of its players reaches the rating floor **[Data](https://scotch.fyi/data/)** sets out. Each file is declared once in `src/scotch/sources/sources.toml`, which **[The Source Files](https://scotch.fyi/data/sources)** lists file by file, and a source joins the store as a row added there, then fetched and indexed again, as **[The Store](https://scotch.fyi/guide/store)** shows.

## ⌨️ Install

[mise](https://mise.jdx.dev) installs the tools the repository pins, Python and [uv](https://docs.astral.sh/uv/) among them, and the commands below clone it, print the help of the `scotch` command, and report anything the clone still needs, as the **[Guide](https://scotch.fyi/guide/)** explains.

<!-- install -->
```bash
git clone --filter=blob:none https://github.com/Jybbs/scotch.git
mise trust scotch
mise -C scotch install
cd scotch
scotch --help
mise doctor project
```
<!-- /install -->

## 🦉 Example

After `mise run data:fetch` and `mise run data:index` build the store, the demo game matches <!-- demo-white -->Kasparov<!-- /demo-white --> and <!-- demo-black -->Sosonko<!-- /demo-black -->'s game from <!-- demo-event -->Tilburg<!-- /demo-event --> <!-- demo-year -->1981<!-- /demo-year -->, and **[The Longest Run](https://scotch.fyi/methods/runs)** steps through a match ply by ply.

<!-- example -->
<picture>
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark) and (min-width: 1280px)" srcset="../docs/assets/readme/terminal-wide-dark.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: light) and (min-width: 1280px)" srcset="../docs/assets/readme/terminal-wide-light.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark) and (min-width: 768px)" srcset="../docs/assets/readme/terminal-medium-dark.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: light) and (min-width: 768px)" srcset="../docs/assets/readme/terminal-medium-light.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="../docs/assets/readme/terminal-narrow-dark.png">
  <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: light)" srcset="../docs/assets/readme/terminal-narrow-light.png">
  <source media="(prefers-color-scheme: dark) and (min-width: 1280px)" srcset="../docs/assets/readme/terminal-wide-dark.gif">
  <source media="(prefers-color-scheme: light) and (min-width: 1280px)" srcset="../docs/assets/readme/terminal-wide-light.gif">
  <source media="(prefers-color-scheme: dark) and (min-width: 768px)" srcset="../docs/assets/readme/terminal-medium-dark.gif">
  <source media="(prefers-color-scheme: light) and (min-width: 768px)" srcset="../docs/assets/readme/terminal-medium-light.gif">
  <source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/terminal-narrow-dark.gif">
  <img src="../docs/assets/readme/terminal-narrow-light.gif" alt="$ scotch match game docs/public/games/demo.pgn&#10;   stored players/Kasparov.zip:193  Kasparov, Gary vs. Sosonko, Gennadi  Tilburg 1981&#10;&#10;   shares 43 positions, plies 0–42 and 0–42&#10;&#10;    parts 8 ♜ · ♝ ·   ♚   ♜&#10;          7 ♟︎   ·   ♛   ·&#10;          6   ♟︎   ♘   ♟︎   ♟︎&#10;          5 ·   ♙ ♟︎ ♞   ·       22. c6   submitted&#10;          4   ·   ·   · ♟︎ ♙     22. Bc2  stored&#10;          3 ·   ♕ ♗ ♙   ♗&#10;          2 ♙ ·   · ♔ ♙ ♙ ·&#10;          1 ·   · ♖ ·   ·&#10;            a b c d e f g h&#10;&#10;continues 22. Bc2 Ba6+ 23. Ke1 Bc4 24. Nxc4 dxc4 25. Rd6 Re8 26. Bxe5 fxe5 27. Qxc4 Qf7 28. Qe4 g3&#10;          29. fxg3 1-0&#10;&#10;     ties 0 other stored games share all 43" width="100%">
</picture>
<!-- /example -->

With `--json` and a path, the same command writes the match to a file the **[Viewer](https://scotch.fyi/viewer/)** opens, setting the two games side by side and stepping through them together.

## 🕰️ Where to Start

<p align="center">
<a href="https://scotch.fyi/guide/"><picture><source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/guide-dark.svg"><img src="../docs/assets/readme/guide-light.svg" alt="Guide" width="260"></picture></a>
<a href="https://scotch.fyi/viewer/"><picture><source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/viewer-dark.svg"><img src="../docs/assets/readme/viewer-light.svg" alt="Viewer" width="260"></picture></a>
<a href="https://scotch.fyi/methods/"><picture><source media="(prefers-color-scheme: dark)" srcset="../docs/assets/readme/methods-dark.svg"><img src="../docs/assets/readme/methods-light.svg" alt="Methods" width="260"></picture></a>
</p>

- **[Reference](https://scotch.fyi/reference/)** looks up what each command takes, each setting changes, and each term means, from **[The Commands](https://scotch.fyi/reference/commands)** to **[Settings](https://scotch.fyi/reference/settings)**
- **[Data](https://scotch.fyi/data/)** answers where the stored games come from and which are left out, from **[Games Left Out](https://scotch.fyi/data/omitted)** to **[Shared Positions](https://scotch.fyi/data/shared)**
- **[Develop](https://scotch.fyi/develop/)** takes a contributor through the **[Tasks](https://scotch.fyi/develop/tasks)** that run each check on a clone, and the **[issue tracker](https://github.com/Jybbs/scotch/issues)** holds what is open

## ©️ License

*Scotch* is released under the [GNU General Public License](https://www.gnu.org/licenses/gpl-3.0.html), version 3 or any later version, which [`LICENSE.md`](../LICENSE.md) carries. The **[colophon](https://scotch.fyi/#colophon)** closing each page of the site names the license of every part *Scotch* draws on, the crate it links, the site's faces, and the chess pieces among them.