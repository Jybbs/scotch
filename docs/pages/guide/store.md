# The Store

The store is the files `src/scotch/sources/sources.toml` declares, fetched under `.cache/data/downloads` and indexed under `.cache/data/index`, neither of which git tracks, so each clone builds its own.

## Fetching the Files

`mise run data:fetch` runs `scotch fetch games`, which downloads each file `sources.toml` declares concurrently into a folder named for its host, and records each in the `manifest.json` beside them in the order declared, whose fields [The Data Files](../data/files.md#the-manifest) sets out. A later fetch downloads a file again only where the server reports it changed, the copy on disk no longer holds the bytes recorded, or the server sent the file with no entity tag.

## Building the Index

`mise run data:index` runs `scotch index games`, which reads every fetched file in place into the index of stored games and of every position they reach. It leaves out an Openings game below the rating floor the `floors` table of `sources.toml` sets, which [Data](../data/index.md) sets out, and a game the reader records an error for or whose `Variant` tag names a variant other than standard chess. The crate under `rust/` reads each game as python-chess reads it, recording each error in python-chess's words, and keys each position as [Position Keys](../methods/keys.md) sets out. It reads one game for each set of tags whatever the spacing, where python-chess reads otherwise, in that a game's moves end at its result, so tags following the result directly open the next game, blank lines after the tags leave the game whole, whereas python-chess ends the game at the second of them and reads its moves as a game of their own, and text between two games holding no tag pair, such as a row of dashes, yields no game. The index is three files, `games.parquet`, `left.parquet`, and `positions.bin`, which [The Data Files](../data/files.md) sets out, where `left.parquet` holds a row for each game the build leaves out, as [Games Left Out](../data/omitted.md) counts them. The build copies the manifest beside the index, so `scotch match game` warns where a later fetch recorded other bytes than the ones the index was read from and `scotch show store` reports the same.

## Publishing the Store

`mise run data:publish` runs `scotch publish store`, which writes the index as the one file the [Viewer](../viewer/index.md) matches a pasted game against in the browser, under `.cache/data/store` beside a `manifest.json` naming it, as [The Data Files](../data/files.md#the-published-store) sets out. The `♟️ Deploy` workflow runs once for each push to `main` that changes a file it builds from and, where the files the push changes since the commit the live manifest records include `sources.toml` or the code fetching, reading, or writing the store, or when run by hand, also builds the store across several jobs. The `📥 Fetch` job fetches the games and looks up the store's cache key, and where the cache holds an entry under that key, the `🧩 Shard` jobs are skipped and `🗃️ Build` restores the store. Otherwise each `🧩 Shard` job keeps the batches of one shard of the files and attaches them to `🗃️ Build`, which builds the index from them without reading a file and writes the store file. `🪣 Publish` then uploads it to the R2 bucket served at `store.scotch.fyi` before the manifest naming it, so a reader holding the earlier manifest still finds the earlier file. Once the manifest is up, `gha:retire` deletes each store file the bucket holds past the three newest earlier ones in one call, and fails the step on any key the response lists as an error. The site is published after the store, so the Viewer a deploy publishes reads a store already live, and a push the store failed to build is still published against the store already live.

The workflow keeps its work between runs in the Actions cache. The fetched files and their manifest return under `.cache/data/downloads`, so `scotch fetch games` sends each file's entity tag and a `304 Not Modified` leaves the file as it stands, and a request the server answers with an error status is sent again at once, up to `SCOTCH_RETRIES` times, never after a wait. `scotch index games` keeps the games each file holds under `.cache/data/batches`, named for the file's address, its SHA-256 digest, and its floor beside a digest of the code a batch runs under, and reads only the files whose batch is missing, each worker returning the folder it kept the batch in, which the merge scans from there rather than receiving the games back from the worker, so a build from kept batches writes the same index as a build from nothing and reads no file, nor checks its bytes on disk. Each kept game carries a 64-bit key hashed from its `Variant` and `FEN` tags, its Seven Tag Roster, and its moves, which the merge reads to keep the first of each repeated game, and the merge fails where two different games share a key rather than dropping one. The fetch downloads files at once, and the index lays its positions out, writes its three files, and compresses the pieces of the published store across every core. A game rated below the floor keeps none of the moves the reader reads, since it is counted and not indexed. `scotch index games --shard` keeps the batches of one shard of the files, the declared files at every `--shards`th place from the `--shard`th, and writes no index, so a file stays in its shard while `sources.toml` and the shard count are unchanged. The workflow keys the `downloads-`, `batches-`, and `store-` entries on the SHA-256 digests of the files rather than on the manifest whole, so a file served again with the same bytes, which only moves the `fetched` time the manifest records, restores each entry. The `batches-` entries carry the shard beside the hash of the crate's sources apart from `wasm.rs`, the modules of `src/scotch/games/` and `src/scotch/index/`, `src/scotch/sources/schemas.py`, and `uv.lock`, and the hash of the digests and `sources.toml`, so a change to that code reads every file again and a change to a floor saves the batches it reads. The store file returns under `.cache/data/store` where the digests of the files, the floors, and the code reading, indexing, and writing it are unchanged, so such a run neither indexes nor writes the store, and its publish job copies nothing to the bucket where the manifest already live names the same file. The site and the coverage total return from the cache under the hash of their inputs, a deploy of the site and total the last deploy published publishes nothing, and the Python packages the store job builds return from the cache under the hash of `uv.lock`. GitHub evicts an entry unused for 7 days, and the first run after one rebuilds from nothing. `gha:prune` deletes each download, store, and package entry a newer one replaced, and each batch entry a newer one of its shard replaced.

## The Largest Shares

A Players archive holds every game PGN Mentor collects for its player, an Events file every game of one event, and an Openings archive the games of one opening, of which the store keeps those reaching the floor, and a game two files both hold counts once, under the one `sources.toml` declares first. The store therefore keeps from <!-- smallest -->1<!-- /smallest --> to <!-- largest -->16,873<!-- /largest --> games of each file it keeps any game from, each count read from the index by `mise run docs:render`. Below, each file the store keeps the most games from takes a row, above one row holding every other file, and each row gives its games and the share of the store held down to it. The table beneath adds each one's own share.

<!-- archives -->
| **File** | **Games** | **Share of the Store** | **Held Down to Here** |
|---|---:|---:|---:|
| RetiKIA | 16,873 | 1.5% | 1.5% |
| SicilianRossolimo | 13,863 | 1.2% | 2.7% |
| Caro-KannAdv | 12,674 | 1.1% | 3.8% |
| SicilianMoscow | 11,528 | 1.0% | 4.8% |
| SicilianTaimanovMain | 11,191 | 1.0% | 5.8% |
| QGDOther34 | 11,145 | 1.0% | 6.7% |
| BenkoGambit | 10,044 | 0.9% | 7.6% |
| NimzoRub4O-O | 9,099 | 0.8% | 8.4% |
| KIDOther7 | 9,097 | 0.8% | 9.2% |
| TwoKnights | 9,078 | 0.8% | 10.0% |
| 1,182 others | 1,032,425 | 90.0% | 100.0% |
<!-- /archives -->

## Adding a Source

A source is one row of `sources.toml`, naming the address of a zip archive of Portable Game Notation (PGN) files or of a single PGN file, the provider publishing it, the provider's home page, and the section of the provider's site listing it, and the name PGN Mentor's page gives the file, as the file's first row below shows beside the `floors` table, which sets the rating a game of a section it names reaches the store at, both copied from it by `mise run docs:render`.

<!-- source -->
```toml
floors = { Openings = 2500 }

[[sources]]
address  = "https://www.pgnmentor.com/players/Abdusattorov.zip"
home     = "https://www.pgnmentor.com/"
provider = "PGN Mentor"
section  = "Players"
title    = "Nodirbek Abdusattorov"
```
<!-- /source -->

A row added there reaches the store once `mise run data:fetch` downloads its file and `mise run data:index` builds the index again. `mise run docs:render` then lists the new file under [Data](../data/index.md).
