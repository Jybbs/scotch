# The Commands

Each command the help of `scotch` lists takes a section below, save `scotch cite source`, which [Citing and Writing a Page](../develop/citing.md) sets out, and each section `mise run docs:render` writes from what the command line declares, meaning the command's docstring, its usage, and the type, the bound, the default, and the help of each parameter. The messages a command exits nonzero on come from `src/scotch/docs/stops.toml`, which `mise run repo:audit` holds to the messages the code prints. Beneath each section sits an example run, its output written from the index wherever the index alone sets it. The example runs write the data directory as `.cache/data`, where a real run prints its full path under the project's root. [The Guide](../guide/index.md) walks through a first match.

<!-- command-fetch-games -->
## `scotch fetch games`

Downloads each file `sources.toml` declares into the `downloads` folder of the data directory, in a folder named for the host of its address, and records each one in the `manifest.json` beside them. A file the manifest records is fetched again where the server reports it changed since, where the copy on disk no longer holds the bytes recorded, or where the server sent it with no entity tag to ask about.

Sends the requests concurrently, one thread per file up to 32, and records each file in the order declared.

Prints each file fetched with its section, its title, and its size, then the count of files unchanged and the count fetched of all the files declared beside their size, and exits nonzero naming the file and the error where the server answers with an error status, where a request fails once every retry has, where the connection breaks while the file downloads, which no retry covers, or where the file cannot be written, leaving no partial file behind.

```text
scotch fetch games
```

It exits nonzero on each message below.

| **Message** | **When** | **Clears It** |
|---|---|---|
| `Could not write <downloads>: <error>` | The downloads folder cannot be created, with the reason the system gives | Free space on the disk, or make the data directory writable |
| `Could not fetch <address>: <error>` | The server answers with an error status, a request fails once every retry has, the connection breaks while the file downloads, or the file cannot be written | Run the command again once the host answers, or raise `SCOTCH_RETRIES` or `SCOTCH_TIMEOUT_S`, or, where the error opens on the system's `[Errno <n>]`, free space on the disk or make the downloads folder writable |
<!-- /command-fetch-games -->

<!-- run-fetch-games -->
```bash
scotch fetch games
```

```text
  fetched Abdusattorov.zip Players  Nodirbek Abdusattorov 882.3 kB
          Adams.zip        Players  Michael Adams         814.3 kB
          Akobian.zip      Players  Varuzhan Akobian      540.7 kB
          Vienna.zip       Openings Vienna                  5.6 MB

unchanged 1,461 files

   result 4 fetched of 1,465, 7.9 MB
```
<!-- /run-fetch-games -->

<!-- command-index-games -->
## `scotch index games`

Reads the games of every file `scotch fetch games` downloaded into the `downloads` folder of the data directory, handing the files with no batch kept to a pool of threads that read each and return the folder they keep its batch in, and writes the index of them to its `index` folder beside a copy of the manifest the files were read under, writing them beside that folder first and replacing it only once every file is written, so a build cut off partway leaves the earlier index readable. Each file's games are kept under the `batches` folder of the data directory, in a folder named for the code that reads them, so a file whose bytes and floor are unchanged is read from there rather than parsed again, and a batch no file reads is removed. Files are parsed largest first and merged in the order `sources.toml` declares them, so a game several files repeat is indexed under the first, and a game rated below the floor `sources.toml` sets for its file's section, a game the reader records an error for, or one whose `Variant` tag names a variant other than standard chess is left out.

Prints a bar for each section the files fall in while they are read, then for each section and for all of them the count of files, games read, games left below a floor where a section sets one, repeats of a game another file holds, games the reader could not read, and games indexed, the folder the index is written to, and each game left out for an illegal move with its file, its place there, its players, and the move, then each other note the reader kept. Exits nonzero where no file has been fetched, or naming each file to parse whose copy on disk no longer holds the bytes the manifest records.

```text
scotch index games
```

It exits nonzero on each message below.

| **Message** | **When** | **Clears It** |
|---|---|---|
| `<count> keys are shared by different games` | Two different games hash to one 64-bit key | Report the games sharing a key, since the build refuses to drop either |
| `No file has been fetched under <downloads>` | The manifest records no file `sources.toml` declares | Run `scotch fetch games` |
| `` These files changed on disk since their fetch, which `scotch fetch games` downloads again: `` | A fetched file no longer holds the bytes the manifest records | Run `scotch fetch games`, which downloads each file named below the line again |
<!-- /command-index-games -->

<!-- run-index-games -->
```bash
scotch index games
```

```text
…
 sections section    files       read  below 2500  repeats  unread    indexed
          ───────────────────────────────────────────────────────────────────
          Players      250    525,802           –   90,754       3    435,045
          Events       982     87,426           –   55,945       –     31,481
          Openings     233  4,193,345   3,221,636  291,214       4    680,491

          all        1,465  4,806,573   3,221,636  437,913       7  1,147,017

  indexed 1,147,017 games into .cache/data/index

 left out 1 game whose moves the reader cannot play

          game                        players                  move   illegal
          ───────────────────────────────────────────────────────────────────
          players/Gelfand.zip:3,334   Gelfand,B vs. Gareev,T    31.   Qxe1
```
<!-- /run-index-games -->

<!-- command-match-game -->
## `scotch match game`

Finds the stored game sharing the longest unbroken run of positions with one game of a PGN file.

Prints the stored game as `<file>:<n>` beside its players, event, and year, the plies the two games share, a board of the position where they part beside the move each played from it, the stored game's moves from there through its result, and the count of other stored games sharing a run as long, or a line saying no stored game shares a position with it. Stored games tied on the run rank by the mean of their players' ratings, highest first, then by the one rating a game carries, then in the order the index holds them.

Reads the index from the `index` folder of the data directory, which is `.cache/data` under the project's root unless the `[tool.scotch]` table of its `pyproject.toml` or the `SCOTCH_DATA` variable moves it, and warns where a fetch since the index was built recorded other bytes for the files than the ones the index was read from.

Exits nonzero naming the problem where the file cannot be read, holds no game, holds several with none chosen, or holds fewer than the one chosen, where reading the game recorded an error, such as a move illegal in the position it was played from or a `FEN` tag setting up a position no game reaches, where its `Variant` tag names a variant other than standard chess, where `--json` names a path opening on a hyphen other than `-`, or where no index has been built or the one built holds another layout.

```text
scotch match game [OPTIONS] PGN
```

| **Parameter** | **Accepts** | **Default** | **Meaning** |
|---|---|---|---|
| `PGN` | A path | Required | The PGN file holding the game, or - for standard input. |
| `--game` | An integer from 1 | None | The game to match, counting from 1, where the file holds several. |
| `--json` | A path | None | The file the match is written to as JSON, or - to print the JSON alone. |
| `--link` | A flag | Off | Prints the address of the Viewer opening the match. |
| `--plies` | An integer from 1 | None | The most plies of the stored game's continuation to print. |
| `--top` | An integer from 0 | `0` | The count of further stored games to list after the match. |

It exits nonzero on each message below.

| **Message** | **When** | **Clears It** |
|---|---|---|
| `Unknown option: <json>` | `--json` names a path opening on a hyphen other than `-` alone | Pass the full path, such as `$PWD/-match.json` |
| `Cannot read <pgn>: <reason>` | The file cannot be opened, with the reason the system gives | Name a file that exists and that the user running the command can read |
| `Found no game in <pgn>` | The file holds no game | Pass the file holding the game, a text whose movetext follows its tag pairs |
| `Found several games in <pgn>, which --game chooses among` | The file holds several games and `--game` names none | Choose one through `--game`, counting from 1 |
| `Found no game <n> in <pgn>` | The file holds fewer games than `--game` counts | Choose a game the file holds, which `scotch match games` lists |
| `Found problems in the game in <pgn>:` | Reading the game recorded an error, such as an illegal move, or its `Variant` tag names a variant other than standard chess | Correct the move or the tag each line below it names |
| `No index has been built under <index>` | The data directory holds no index | Run `scotch index games` |
| `The index under <index> holds another layout` | The index was built in a layout other than the one this version reads | Run `scotch index games`, which rebuilds the index in this layout |
<!-- /command-match-game -->

<!-- run-match-game -->
```bash
scotch match game docs/public/games/demo.pgn --top 3
```

```text
   stored players/Kasparov.zip:193  Kasparov, Gary vs. Sosonko, Gennadi  Tilburg 1981

   shares 43 positions, plies 0–42 and 0–42

    parts 8 ♜ · ♝ ·   ♚   ♜
          7 ♟︎   ·   ♛   ·
          6   ♟︎   ♘   ♟︎   ♟︎
          5 ·   ♙ ♟︎ ♞   ·       22. c6   submitted
          4   ·   ·   · ♟︎ ♙     22. Bc2  stored
          3 ·   ♕ ♗ ♙   ♗
          2 ♙ ·   · ♔ ♙ ♙ ·
          1 ·   · ♖ ·   ·
            a b c d e f g h

continues 22. Bc2 Ba6+ 23. Ke1 Bc4 24. Nxc4 dxc4 25. Rd6 Re8 26. Bxe5 fxe5 27. Qxc4 Qf7 28. Qe4 g3
          29. fxg3 1-0

     ties 0 other stored games share all 43

     next game                            players                     event                    run
          ────────────────────────────────────────────────────────────────────────────────────────
          openings/QGDOther34.zip:16393   Renet,O vs. Dizdar,G        ChIP 2007                 21
          openings/QGDOther34.zip:19474   Moiseenko,A1 vs. Palac,M    39th Olympiad Men 2010    20
          openings/QGDOther34.zip:13675   Sargissian,G vs. Dizdar,G   ADCF Masters 2003         20
```
<!-- /run-match-game -->

<!-- command-match-games -->
## `scotch match games`

Matches every game of a PGN file against the index of stored games.

Prints each game as `<file>:<n>` beside its players, a row of dots standing for the positions it reaches beside how many of them it shares with the stored game closest to it as `scotch match game` ranks them, and that stored game, or a line saying no stored game shares a position with it. Where reading a game recorded an error, or its `Variant` tag names a variant other than standard chess, the line holds the problem in place of a match, and the rest of the report still prints.

Warns where the files changed since the index was built, and exits nonzero naming the problem where the file cannot be read or holds no game, where no index has been built, or where the one built holds another layout.

```text
scotch match games PGN
```

| **Parameter** | **Accepts** | **Default** | **Meaning** |
|---|---|---|---|
| `PGN` | An existing file | Required | The PGN file holding the games. |

It exits nonzero on each message below.

| **Message** | **When** | **Clears It** |
|---|---|---|
| `Invalid value "<pgn>" for PGN. "<pgn>" does not exist.` | The file does not exist, which Cyclopts reports before the command runs | Name a file that exists |
| `Invalid value "<pgn>" for PGN. Only file is allowed, but "<pgn>" is a directory.` | The path names a folder, which Cyclopts reports before the command runs | Name a file, not a folder |
| `Cannot read <pgn>: <reason>` | The file cannot be opened, with the reason the system gives | Name a file that exists and that the user running the command can read |
| `Found no game in <pgn>` | The file holds no game | Pass the file holding the game, a text whose movetext follows its tag pairs |
| `No index has been built under <index>` | The data directory holds no index | Run `scotch index games` |
| `The index under <index> holds another layout` | The index was built in a layout other than the one this version reads | Run `scotch index games`, which rebuilds the index in this layout |
<!-- /command-match-games -->

<!-- run-match-games -->
```bash
scotch match games docs/public/games/demo.pgn
```

```text
     game demo.pgn:1  ? vs. ?

   shares ·····································································  43 of 108 positions

   stored players/Kasparov.zip:193  Kasparov, Gary vs. Sosonko, Gennadi, parts at move 22
```
<!-- /run-match-games -->

<!-- command-show-game -->
## `scotch show game`

Prints the stored game a `<file>:<n>` reference names as PGN, for any chess program to open, its tags then its mainline.

Warns where the files changed since the index was built, and exits nonzero naming the problem where the index holds no such game, where no index has been built, or where the one built holds another layout.

```text
scotch show game REFERENCE
```

| **Parameter** | **Accepts** | **Default** | **Meaning** |
|---|---|---|---|
| `REFERENCE` | A word | Required | The stored game, as `scotch match game` names it. |

It exits nonzero on each message below.

| **Message** | **When** | **Clears It** |
|---|---|---|
| `No stored game is named <reference>` | The index holds no game under the reference | Pass the reference `scotch match game` printed, such as `players/Kasparov.zip:193` |
| `No index has been built under <index>` | The data directory holds no index | Run `scotch index games` |
| `The index under <index> holds another layout` | The index was built in a layout other than the one this version reads | Run `scotch index games`, which rebuilds the index in this layout |
<!-- /command-show-game -->

<!-- run-show-game -->
```bash
scotch show game players/Kasparov.zip:193
```

```text
[Event "Tilburg"]
[Site "Tilburg"]
[Date "1981.??.??"]
[Round "?"]
[White "Kasparov, Gary"]
[Black "Sosonko, Gennadi"]
[Result "1-0"]
[WhiteElo "2630"]
[BlackElo "2585"]
[ECO "D38"]

1. d4 Nf6 2. c4 e6 3. Nf3 d5 4. Nc3 Bb4 5. cxd5 exd5 6. Bg5 h6 7. Bh4 c5 8. e3 g5 9. Bg3 Ne4 10. Bb5+ Kf8 11. dxc5 Nxc3 12. bxc3 Bxc3+ 13. Ke2 Bxa1 14. Qxa1 f6 15. h4 g4 16. Nd4 Kf7 17. Bd3 Nd7 18. Qc3 Ne5 19. Nb5 Qe7 20. Nd6+ Kf8 21. Rd1 b6 22. Bc2 Ba6+ 23. Ke1 Bc4 24. Nxc4 dxc4 25. Rd6 Re8 26. Bxe5 fxe5 27. Qxc4 Qf7 28. Qe4 g3 29. fxg3 1-0
```
<!-- /run-show-game -->

<!-- command-show-position -->
## `scotch show position`

Reports what the stored games played from one position.

Prints how many stored games reach it, each move they played from it with how many games played it and how those games ended, the games ending at the position under `end`, and then the games themselves, newest first, each named as `<file>:<n>`. A game reaching the position twice counts once, under the move it played from its first reach. A line of moves is read as PGN, so it may hold move numbers, comments, annotation marks, and a result beside its moves.

Warns where the files changed since the index was built, and exits nonzero naming the problem where a token opening on a hyphen names no option, where a Forsyth–Edwards Notation names no position or stops short of its first four fields, since a placement alone would read as white to move with no castling rights, where a line of moves holds an illegal move, a word naming no move, a `(` or a `{` never closed, a `(` before any move, a `)` with none open, or more past the blank line or the result ending its moves, where no index has been built, or where the one built holds another layout.

```text
scotch show position [OPTIONS] [ARGS...]
```

| **Parameter** | **Accepts** | **Default** | **Meaning** |
|---|---|---|---|
| `POSITION` | Any number of words | None | The Forsyth–Edwards Notation of the position or a line of moves from the start, quoted or not, the starting position where left out. |
| `--top` | An integer from 1 | `20` | The count of games to list, the newest first. |

It exits nonzero on each message below.

| **Message** | **When** | **Clears It** |
|---|---|---|
| `Unknown option: <token>` | A word of the position opens on a hyphen and names no option | Name the flag the help lists, or remove the word |
| `The FEN <position> stops short of its first four fields, the placement, the side to move, the castling rights, and the en passant square, which together name a position` | A FEN holds fewer than four fields | Write the placement, the side to move, the castling rights, and the en passant square |
| `names no position: <fen>` | A FEN names no position a game can reach | Correct the FEN, whose placement names eight ranks and one king of each color |
| `Found problems in <position>:` | A line of moves holds an illegal move, a word naming no move, a bracket left open or closed with none open, or more past a blank line or on a line past its result | Correct the move or the word each line below it names |
| `names no move: '<word>'` | A word of a line of moves reads as no move, beneath the line naming the problems | Spell the move in SAN, or remove the word |
| `holds more past the end of its moves` | A line of moves holds text past a blank line or on a line past its result, beneath the line naming the problems | Remove the blank line or the result, or what follows it |
| `No index has been built under <index>` | The data directory holds no index | Run `scotch index games` |
| `The index under <index> holds another layout` | The index was built in a layout other than the one this version reads | Run `scotch index games`, which rebuilds the index in this layout |
<!-- /command-show-position -->

<!-- run-show-position -->
```bash
scotch show position 1. d4 Nf6 2. c4 e6 --top 3
```

```text
 position ┏━━ White to move ━━┓   124,053 games reach it
          ┃ 8 ♜ ♞ ♝ ♛ ♚ ♝   ♜ ┃
          ┃ 7 ♟︎ ♟︎ ♟︎ ♟︎ · ♟︎ ♟︎ ♟︎ ┃   move    games   ■ 1-0 ■ ½ ■ 0-1                        %
          ┃ 6   ·   · ♟︎ ♞   · ┃   ───────────────────────────────────────────────────────────────
          ┃ 5 ·   ·   ·   ·   ┃   Nc3    56,847   █████████████▒▒▒▒▒▒▒▒▒▒▒▒▒░░░░░░░░░░   35·37·28
          ┃ 4   · ♙ ♙   ·   · ┃   Nf3    55,988   ████████████▒▒▒▒▒▒▒▒▒▒▒▒▒▒▒░░░░░░░░░   33·43·24
          ┃ 3 ·   ·   ·   ·   ┃   g3     10,890   ████████████▒▒▒▒▒▒▒▒▒▒▒▒▒▒░░░░░░░░░░   32·40·28
          ┃ 2 ♙ ♙   · ♙ ♙ ♙ ♙ ┃   Bg5       182   ██████████████████████▒▒▒▒▒▒▒▒▒░░░░░   61·25·14
          ┃ 1 ♖ ♘ ♗ ♕ ♔ ♗ ♘ ♖ ┃   Bf4        58   ███████████████▒▒▒▒▒▒▒▒▒▒░░░░░░░░░░░   41·28·31
          ┃   a b c d e f g h ┃   a3         45   ███████████████▒▒▒▒▒▒▒▒▒░░░░░░░░░░░░   42·25·33
          ┗━━━━━━━━━━━━━━━━━━━┛   e3         23   ████████▒▒▒▒▒▒▒▒▒▒▒▒░░░░░░░░░░░░░░░░   22·35·43
                                  g4         11   ····································
                                  Qc2         4   ····································
                                  Bd2         1   ····································
                                  b3          1   ····································
                                  d5          1   ····································
                                  f3          1   ····································
                                  end         1   ····································

   newest ◷ players/Karjakin.zip:3599     Tomashevsky,E vs. Karjakin,Sergey
          ◷ players/Tomashevsky.zip:2073  Tomashevsky,E vs. Sadhwani,Raunak
          ◷ players/Tomashevsky.zip:2079  Gunina,V vs. Tomashevsky,E
```
<!-- /run-show-position -->

<!-- command-show-store -->
## `scotch show store`

Reports what the store holds.

Prints each file `sources.toml` declares with its size and fetch date, the games and positions the index holds, whether the files have changed since the index was built from them, and the command to run next.

```text
scotch show store
```
<!-- /command-show-store -->

<!-- run-show-store -->
```bash
scotch show store
```

```text
…
    index e4 ♙ 1,147,017 games
               98,072,952 positions
             │ built from the files as fetched

     next e8 ♕ scotch match game <pgn>
```
<!-- /run-show-store -->
