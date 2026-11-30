# Studying a Match

This walkthrough follows a match past the report [Matching a Game](matching.md) reads, printing less of the stored game, the next closest games, the match of every game of a file, the stored game whole, what every stored game played from one position, and what the store holds, and [The Store](store.md) closes the Guide on how the store is built. Each example below runs against the index, matching the demo game at `docs/public/games/demo.pgn` where it matches one, and `mise run docs:render` writes its output.

## Shorter Continuations

The report prints the stored game's moves from the parting move through its result, which `--plies` cuts to the count of plies it names:

<!-- run-plies -->
```bash
scotch match game docs/public/games/demo.pgn --plies 4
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

continues 22. Bc2 Ba6+ 23. Ke1 Bc4

     ties 0 other stored games share all 43
```
<!-- /run-plies -->

## The Next Closest Games

`--top` lists that many further stored games after the report, one line each, naming each beside the positions of its own longest run with the submitted game, the longest runs first. Stored games tied on the run rank by the mean of their players' ratings, highest first, then by the one rating a game carries, and the report's last line counts the games tying the match itself:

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

## Every Game of a File

`scotch match games` matches every game a file holds and prints each game by its place in the file beside its players, a row of dots standing for its positions beside how many of them the stored game closest to it shares, and that stored game, so a file of your games shows which of them share the longest run with a stored game. A game the reader recorded an error for, or whose `Variant` tag names a variant other than standard chess, prints its problem in place of a match, and the games after it still print:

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

## The Stored Game Whole

`scotch show game` prints the stored game a report names as PGN, its tags then its mainline, and `scotch show game <file>:<n> > game.pgn` writes it to a file any chess program opens:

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

## One Position

`scotch show position` takes a position as Forsyth–Edwards Notation or as a line of moves from the start, and prints how many stored games reach it, each move they played from it with how those games ended, the games ending at the position under `end`, and then as many of the games themselves as `--top` names, 20 unless it is given, newest first. A position reached through another order of moves, a [transposition](../reference/terms.md#transposition), counts the same, since every game reaching it reaches the same [key](../reference/terms.md#key):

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

## What the Store Holds

`scotch show store` prints each file `sources.toml` declares with its size and fetch date, or `not fetched` where no fetch has downloaded it, then the games and positions the index holds, whether the files have changed since the index was built from them, and the command to run next, cut here to its last lines:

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

[The Store](store.md) sets out how the files are fetched and the index built from them, and which files the store holds the most games from.
