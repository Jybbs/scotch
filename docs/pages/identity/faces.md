# Faces and Pieces

The site sets its text in three faces and its positions on one board with one set of pieces. Each drawing below reads the values `mise run docs:render` writes from the identity's declaration, and the table folded beneath each one holds every value it shows.

## The Faces

Three faces set the site, one for headings, one for reading, and one for anything that has to line up. Each face comes from its own package under the SIL Open Font License, so the site serves the files it builds with.

<!-- faces -->
| **Slot** | **Face** | **Package** | **License** | **Sets** |
|---|---|---|---|---|
| `body` | Petrona | `@fontsource-variable/petrona` 5.3.0 | SIL Open Font License 1.1 | The body text, a text serif with a weight axis from 100 to 900 and matching italics. |
| `code` | JetBrains Mono | `@fontsource-variable/jetbrains-mono` 5.3.0 | SIL Open Font License 1.1 | The code, the move lists, and the figures, with tabular numerals wherever digits line up. |
| `display` | Hedvig Letters Serif | `@fontsource-variable/hedvig-letters-serif` 5.3.1 | SIL Open Font License 1.1 | The headings and the wordmark, an old-style serif with an optical-size axis from 12 to 24 at its one weight. |
<!-- /faces -->

## The Board and Pieces

Every drawing on the site sets the same board in Cashmere and Walnut and the same pieces, so a position reads alike on every page. The pieces are Colin M.L. Burnett's set from [Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces), under its BSD license. Each file's Commons page records the drawing as Colin M.L. Burnett's own work, dated 2006-12-27. The site serves them re-encoded, with the black knight's highlights recolored, written once into each page as a set every piece refers to, and the set's notice follows the table.

<!-- pieces -->
| **Part** | **Name** | **Source** | **Value** |
|---|---|---|---|
| Light square | Cashmere | Palette | `#e3c3a3` |
| Dark square | Walnut | Palette | `#764017` |
| Pieces | Colin M.L. Burnett's set | Wikimedia Commons | BSD |

| **Piece** | **Symbol** | **Square** | **Squares Reached** |
|---|---:|---:|---:|
| White bishop | `B` | d4 | 13 |
| White king | `K` | d4 | 8 |
| White knight | `N` | d4 | 8 |
| White pawn | `P` | d2 | 2 |
| White queen | `Q` | d4 | 27 |
| White rook | `R` | d4 | 14 |
| Black bishop | `b` | d5 | 13 |
| Black king | `k` | d5 | 8 |
| Black knight | `n` | d5 | 8 |
| Black pawn | `p` | d7 | 2 |
| Black queen | `q` | d5 | 27 |
| Black rook | `r` | d5 | 14 |
<!-- /pieces -->

## The Pieces' License

> Copyright (c) Colin M.L. Burnett
>
> Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:
>
> 1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
> 2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
> 3. Neither the name of Colin M.L. Burnett nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.
>
> THIS SOFTWARE IS PROVIDED BY COLIN M.L. BURNETT "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL COLIN M.L. BURNETT BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
