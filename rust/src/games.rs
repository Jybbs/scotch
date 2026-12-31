//! Holds `Game`, one game a PGN text carries, read by `read` as
//! python-chess 2.1.0's `chess.pgn.read_game` reads it under a visitor that
//! skips every variation, and keyed position by position through `Board::key`,
//! save that each set of tags opens one game whatever the spacing around it.
//! A game's movetext ends at its result, which the PGN standard, section
//! 8.2.6, sets last in each movetext, blank lines after the tags leave the
//! game whole, and text past the first game holding no tag pair yields no
//! game. A null move played from check reads as an illegal move, whereas
//! python-chess reads it as `0000`, since `shakmaty` sets up no position
//! whose side not to move is in check.

use core::convert::identity;

use shakmaty::uci::UciMove;

use crate::{
    boards::{Board, Turn},
    codes::Writer,
    lines::{Lines, is_blank, is_space},
    sans::{self, Reading},
    tags::{Rules, Tags},
    tokens::{self, Kind},
};

/// One game a PGN text carries.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Game {
    /// The value of each tag pair keyed by its name, the Seven Tag Roster
    /// first and filled with python-chess's placeholders where the text
    /// leaves a tag out.
    pub tags: Vec<(String, String)>,
    /// The moves of the mainline in Universal Chess Interface (UCI)
    /// notation as python-chess writes them, a null move as `0000` and a
    /// castle as the king's move onto its own square, or onto the rook's in
    /// Chess960.
    pub moves: Vec<String>,
    /// The Zobrist hash of each position of the mainline, from the one the
    /// `FEN` tag sets up or the standard starting position to the one after
    /// the last move, or none where the tags set up no position or name a
    /// variant python-chess reads under rules of its own.
    pub keys: Vec<u64>,
    /// The message of each error python-chess's reader records, such as a
    /// move illegal in the position it was played from.
    pub errors: Vec<String>,
    /// What python-chess's reader passes over with no error, meaning each
    /// word of the movetext holding no token and reading as no move number,
    /// the unparsed suffix of each tag line, a `{` the text never
    /// closes, a `(` the text never closes or that opens before any move, and
    /// a `)` with no `(` open.
    pub skipped: Vec<String>,
    /// The mainline as `encoded` writes it, which only `read_encoded` fills.
    pub encoded: Vec<u8>,
}

/// Reads every game `text` carries, in the order it holds them.
#[must_use]
pub fn read(text: &str) -> Vec<Game> {
    let mut lines = Lines::new(text);
    let first = next(&mut lines, true, false);

    first
        .into_iter()
        .chain(std::iter::from_fn(|| next(&mut lines, false, false)))
        .collect()
}

/// Reads the game whose lines open at the byte `at` of `text`, beside the
/// byte the lines after it open at, or `None` where no line is left to open
/// one, so a caller holding the text reads its games one at a time.
#[must_use]
pub fn read_at(text: &str, at: usize) -> Option<(Game, usize)> {
    read_from(text, at, false)
}

/// Reads the game `read_at` reads, writing its mainline as `encoded` writes
/// it in the same pass that keys its positions.
#[must_use]
pub fn read_encoded(text: &str, at: usize) -> Option<(Game, usize)> {
    read_from(text, at, true)
}

/// Reads the game whose lines open at `at`, writing its mainline where
/// `encode` holds.
fn read_from(text: &str, at: usize, encode: bool) -> Option<(Game, usize)> {
    let mut lines = Lines::new(&text[at..]);
    let game = next(&mut lines, at == 0, encode)?;

    Some((game, text.len() - lines.remaining()))
}

/// Reports whether `text` holds a line past the byte `at` that the reader
/// does not pass over, such as another game or text holding no tag pair.
#[must_use]
pub fn trails(text: &str, at: usize) -> bool {
    !past(&mut Lines::new(&text[at..])).is_empty()
}

/// A tag line starts with a bracket after optional whitespace.
fn is_header(line: &str) -> bool {
    line.trim_start_matches(is_space).starts_with('[')
}

/// Reads the next game of `lines`, or `None` where no line is left to open
/// one, as one call of python-chess's `read_game` does, save that a game
/// past the `first` of its text opens only on a tag line. Blank lines after
/// the tags lead to the game's movetext unless another tag line follows
/// them, which opens the next game and leaves this one with no movetext.
fn next(lines: &mut Lines<'_>, first: bool, encode: bool) -> Option<Game> {
    let mut line = lines.next_line().trim_start_matches('\u{feff}');

    while passed_over(line) || !(first || line.is_empty() || is_header(line)) {
        line = lines.next_line().trim_start_matches('\u{feff}');
    }

    let mut tags = Tags::default();
    let mut skipped = Vec::new();
    let mut found = false;

    while !line.is_empty() {
        if line.starts_with(['%', ';']) {
            line = lines.next_line();
            continue;
        }

        if is_blank(line) {
            let mut ahead = lines.clone();
            let after = past(&mut ahead);

            if is_header(after) {
                line = "";
                break;
            }

            *lines = ahead;
            line = after;
            continue;
        }

        found = true;

        if !is_header(line) {
            break;
        }

        let mut rest = line.trim_start_matches(is_space);
        while let Some((name, value, tail)) = Tags::parse(rest) {
            tags.set(name, value);
            rest = tail.trim_start_matches(is_space);
        }
        if !rest.is_empty() {
            skipped.push(rest.trim_end_matches(is_space).to_owned());
        }

        line = lines.next_line();
    }

    if !found {
        return None;
    }

    let mut game = Game {
        skipped,
        ..Game::default()
    };
    let (rules, keyed) = match tags.rules() {
        Ok(rules) => (rules, true),
        Err(error) => {
            game.errors.push(error);
            (Rules::Standard, false)
        }
    };
    let board = match rules {
        Rules::Variant => None,
        _ => match Board::set_up(tags.get("FEN"), rules) {
            Ok(board) => Some(board),
            Err(error) => {
                game.errors.push(error);
                skip(lines, line);
                game.tags = tags.pairs();
                return Some(game);
            }
        },
    };

    if keyed && let Some(board) = &board {
        game.keys.push(board.key());
    }

    let mut reader = Mainline {
        board,
        game,
        tags,
        keyed,
        depth: 0,
        moved: false,
        failed: false,
        writer: encode.then(Writer::default),
    };
    reader.movetext(lines, line);
    reader.game.encoded = reader
        .writer
        .take()
        .and_then(|writer| writer.finish().ok())
        .unwrap_or_default();

    if reader.depth > 0 && reader.game.errors.is_empty() {
        reader.game.skipped.push("(".to_owned());
    }

    reader.game.tags = reader.tags.pairs();
    Some(reader.game)
}

/// Reports whether the reader passes over `line` between the parts of a
/// game, as it does a blank line and a line opening on `%` or `;`.
fn passed_over(line: &str) -> bool {
    is_blank(line) || line.starts_with(['%', ';'])
}

/// Reads the next line of `lines` the reader does not pass over, or an empty
/// line once the text is spent.
fn past<'a>(lines: &mut Lines<'a>) -> &'a str {
    let mut line = lines.next_line();

    while passed_over(line) {
        line = lines.next_line();
    }

    line
}

/// Skips the movetext of a game whose position cannot be set up, as the
/// fast path of python-chess's reader does, reading `line` first.
fn skip<'a>(lines: &mut Lines<'a>, mut line: &'a str) {
    let mut in_comment = false;

    while !line.is_empty() {
        if !in_comment && is_blank(line) {
            break;
        }

        if in_comment || !line.starts_with('%') {
            for c in line.chars() {
                match c {
                    '{' => in_comment = true,
                    ';' if !in_comment => break,
                    '}' => in_comment = false,
                    _ => {}
                }
            }
        }

        line = lines.next_line();
    }
}

/// The game being read, the board its mainline reaches, and how deep the
/// reader stands inside variations it skips.
struct Mainline {
    /// The board the next move is read against, or `None` for a variant
    /// whose moves are left unread.
    board: Option<Board>,
    /// The game read so far.
    game: Game,
    /// The tag pairs read so far, which a result in the movetext completes.
    tags: Tags,
    /// Whether the game keys its positions, which it does unless its
    /// `Variant` tag names a variant python-chess cannot read.
    keyed: bool,
    /// How many variations deep the reader stands in movetext it skips, 1
    /// being the variation a move python-chess cannot read opens over the
    /// rest of the mainline.
    depth: u32,
    /// Whether a move has been played, which a variation needs to open.
    moved: bool,
    /// Whether a mainline move failed to parse. At depth one after a failure,
    /// a result ends the game. Results in nested variations are skipped.
    failed: bool,
    /// The bits of the mainline, written as each move is played, where the
    /// caller asks for them.
    writer: Option<Writer>,
}

impl Mainline {
    /// Reads the movetext from `line` to the blank line or the result ending
    /// the game, as the movetext loop of python-chess's reader does save for
    /// the result, which ends the game on the mainline even after an illegal
    /// move and leaves the rest of its line unread.
    fn movetext<'a>(&mut self, lines: &mut Lines<'a>, mut line: &'a str) {
        let mut fresh = true;

        while !line.is_empty() {
            if fresh {
                if line.starts_with(['%', ';']) {
                    line = lines.next_line();
                    continue;
                }
                if is_blank(line) {
                    return;
                }
            }

            fresh = true;
            let mut from = 0;
            let mut after = false;

            while let Some((kind, start, end)) = tokens::next(line, from) {
                self.pass_over(&line[from..start], after);
                from = end;
                after = kind == Kind::Move;

                match kind {
                    Kind::Comment => {
                        line = close(lines, &line[start + 1..]).unwrap_or_else(|| {
                            self.game.skipped.push("{".to_owned());
                            ""
                        });
                        fresh = false;
                        break;
                    }
                    Kind::Result if self.depth == 0 || (self.failed && self.depth == 1) => {
                        if self.tags.get("Result") == Some("*") {
                            self.tags.set("Result", &line[start..end]);
                        }
                        return;
                    }
                    Kind::Open if self.depth > 0 => self.depth += 1,
                    Kind::Open if self.moved => self.depth = 1,
                    Kind::Close if self.depth > u32::from(self.failed) => self.depth -= 1,
                    Kind::Close if self.failed => {}
                    Kind::Open | Kind::Close => self.game.skipped.push(line[start..end].to_owned()),
                    _ if self.depth > 0 => {}
                    Kind::Rest => break,
                    Kind::Glyph | Kind::Result => {}
                    Kind::Move => self.play(&line[start..end]),
                }
            }

            if fresh {
                self.pass_over(&line[from..], after);
                line = lines.next_line();
            }
        }
    }

    /// Records each word of `gap`, the text a line holds between two tokens,
    /// unless it reads as a move number, meaning digits closed by any dots or
    /// any `…`. Where `after` is set, the first word runs into the move before
    /// it and is recorded only where it holds a letter or a digit other than
    /// `x`, which leaves out the `+` of `e4+` and the `x` of `Nf3x` and records
    /// the `1` of `e41`.
    fn pass_over(&mut self, gap: &str, after: bool) {
        let mut words = gap.split(is_space);

        if after
            && let Some(word) = words.next()
            && word.contains(|c: char| c.is_alphanumeric() && c != 'x')
        {
            self.game.skipped.push(word.to_owned());
        }

        self.game.skipped.extend(
            words
                .filter(|word| {
                    !word
                        .trim_end_matches(['.', '…'])
                        .bytes()
                        .all(|c| c.is_ascii_digit())
                })
                .map(str::to_owned),
        );
    }

    /// Reads the move token `token` against the board and plays it, or
    /// records the error python-chess's reader records and skips the rest
    /// of the mainline as a variation.
    fn play(&mut self, token: &str) {
        let Some(board) = &mut self.board else {
            self.moved = true;
            return;
        };

        let played = match sans::read(board, token) {
            Ok(Reading::Move(m, uci)) => {
                let written = self
                    .writer
                    .as_mut()
                    .map_or(Ok(()), |writer| writer.play(board, Turn::Move(m)));

                board.play(m);
                written
                    .map(|()| uci.to_string())
                    .map_err(|error| error.to_string())
            }
            Ok(Reading::Null) => {
                let before = self.writer.is_some().then(|| board.clone());

                if board.pass() {
                    before
                        .zip(self.writer.as_mut())
                        .map_or(Ok(()), |(before, writer)| writer.play(&before, Turn::Null))
                        .map(|()| UciMove::Null.to_string())
                        .map_err(|error| error.to_string())
                } else {
                    Err(board
                        .fen()
                        .map_or_else(identity, |fen| format!("illegal san: '{token}' in {fen}")))
                }
            }
            Err(error) => Err(error),
        };

        match played {
            Ok(uci) => {
                self.moved = true;
                self.game.moves.push(uci);
                if self.keyed {
                    self.game.keys.push(board.key());
                }
            }
            Err(error) => {
                self.game.errors.push(error);
                self.depth = 1;
                self.failed = true;
            }
        }
    }
}

/// Reads past the comment whose text opens `rest` to the `}` closing it,
/// reading further lines where it runs past the end of this one, and
/// returns what follows the `}` on its line, or `None` where the text ends
/// first.
fn close<'a>(lines: &mut Lines<'a>, mut rest: &'a str) -> Option<&'a str> {
    while !rest.is_empty() {
        if let Some(at) = rest.find('}') {
            return Some(&rest[at + 1..]);
        }
        rest = lines.next_line();
    }

    None
}

#[cfg(test)]
mod tests {
    use super::*;

    fn moves(game: &Game) -> Vec<&str> {
        game.moves.iter().map(String::as_str).collect()
    }

    #[test]
    fn reading_from_where_a_game_ends_reads_the_next() {
        let text = "1. e4 *\n\n\n[Event \"B\"]\n1. d4 *\n";
        let (first, at) = read_at(text, 0).unwrap();
        let (second, end) = read_at(text, at).unwrap();

        assert_eq!(
            (first.moves, second.moves),
            (vec!["e2e4".to_owned()], vec!["d2d4".to_owned()])
        );
        assert_eq!((end, read_at(text, end)), (text.len(), None));
    }

    #[test]
    fn a_blank_line_ends_a_game() {
        let games = read("[Event \"A\"]\n\n1. e4 e5\n\n[Event \"B\"]\n\n1. d4 *\n");

        assert_eq!(games.len(), 2);
        assert_eq!(moves(&games[0]), ["e2e4", "e7e5"]);
        assert_eq!(games[1].tags[0], ("Event".to_owned(), "B".to_owned()));
        assert_eq!(games[1].tags[6], ("Result".to_owned(), "*".to_owned()));
        assert_eq!(games[0].keys.len(), 3);
    }

    #[test]
    fn a_result_ends_a_game_whose_next_tags_follow_directly() {
        let games = read("[Event \"A\"]\n1. e4 e5 1-0 Nf3\n[Event \"B\"]\n1. d4 *\n");

        assert_eq!(games.len(), 2);
        assert_eq!(moves(&games[0]), ["e2e4", "e7e5"]);
        assert_eq!(games[0].tags[6], ("Result".to_owned(), "1-0".to_owned()));
        assert_eq!(moves(&games[1]), ["d2d4"]);
        assert_eq!(games[1].errors, Vec::<String>::new());
    }

    #[test]
    fn a_result_inside_a_variation_leaves_the_mainline_whole() {
        let games = read("1. e4 e5 (1... c5 2. Nf3 1-0) 2. Nf3 *\n");

        assert_eq!(games.len(), 1);
        assert_eq!(moves(&games[0]), ["e2e4", "e7e5", "g1f3"]);
    }

    #[test]
    fn a_result_past_an_illegal_move_ends_the_game() {
        let games = read("[Event \"A\"]\n1. e4 e4 1-0\n[Event \"B\"]\n1. d4 *\n");

        assert_eq!(games.len(), 2);
        assert_eq!(games[0].errors.len(), 1);
        assert_eq!(moves(&games[1]), ["d2d4"]);
    }

    #[test]
    fn a_result_inside_a_variation_past_an_unknown_variant_leaves_the_game_open() {
        let [game] = read("[Variant \"Foo\"]\n\n1. e4 e5 (1... c5 2. Nf3 1-0) 2. Nf3 *\n")
            .try_into()
            .unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5", "g1f3"]);
    }

    #[test]
    fn text_between_games_holding_no_tag_pair_yields_no_game() {
        let games =
            read("[Event \"A\"]\n1. e4 *\n\n-----\n1. d4\n\n[Event \"B\"]\n1. c4 *\n-----\n");

        assert_eq!(games.len(), 2);
        assert_eq!(moves(&games[0]), ["e2e4"]);
        assert_eq!(moves(&games[1]), ["c2c4"]);
    }

    #[test]
    fn a_first_game_holding_no_tag_pair_is_read() {
        let [game] = read("-- e5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["0000", "e7e5"]);
    }

    #[test]
    fn blank_lines_after_the_tags_leave_the_game_whole() {
        let [game] = read("[Event \"A\"]\n\n% an escape\n\n1. e4 *\n")
            .try_into()
            .unwrap();

        assert_eq!(game.tags[0], ("Event".to_owned(), "A".to_owned()));
        assert_eq!(moves(&game), ["e2e4"]);
    }

    #[test]
    fn a_blank_line_before_more_tags_opens_another_game() {
        for text in [
            "[Event \"A\"]\n\n\n[Event \"B\"]\n\n1. d4 *\n",
            "[Event \"A\"]\n\n\n  [Event \"B\"]\n\n1. d4 *\n",
        ] {
            let [first, second] = read(text).try_into().unwrap();

            assert_eq!(first.tags[0], ("Event".to_owned(), "A".to_owned()));
            assert_eq!(first.moves, Vec::<String>::new());
            assert_eq!(second.tags[0], ("Event".to_owned(), "B".to_owned()));
            assert_eq!(moves(&second), ["d2d4"]);
        }
    }

    #[test]
    fn a_byte_order_mark_opening_a_later_game_is_passed_over() {
        let games = read("[Event \"A\"]\n1. e4 *\n\n\u{feff}[Event \"B\"]\n1. d4 *\n");

        assert_eq!(games[1].tags[0], ("Event".to_owned(), "B".to_owned()));
    }

    #[test]
    fn indented_tag_lines_open_the_next_game() {
        let [first, second] = read("1. e4 *\n\n  [Event \"B\"]\n\t[Site \"C\"]\n\n1. d4 *\n")
            .try_into()
            .unwrap();

        assert_eq!(moves(&first), ["e2e4"]);
        assert_eq!(second.tags[0], ("Event".to_owned(), "B".to_owned()));
        assert_eq!(second.tags[1], ("Site".to_owned(), "C".to_owned()));
        assert_eq!(moves(&second), ["d2d4"]);
        assert_eq!(second.skipped, Vec::<String>::new());
    }

    #[test]
    fn a_result_in_the_movetext_fills_an_open_result_tag() {
        for text in ["1. e4 1-0\n", "1. e4 Qh5 ) 1-0\n", "1. e4 Qh5 (0-1) 1-0\n"] {
            let [game] = read(text).try_into().unwrap();

            assert_eq!(game.tags[6], ("Result".to_owned(), "1-0".to_owned()));
        }
    }

    #[test]
    fn a_stray_close_after_an_illegal_move_does_not_resume_play() {
        let [game] = read("1. e4 Qh5 ) e5 1-0\n").try_into().unwrap();

        assert_eq!(game.errors.len(), 1);
        assert_eq!(moves(&game), ["e2e4"]);
        assert_eq!(game.skipped, Vec::<String>::new());
        assert_eq!(game.tags[6], ("Result".to_owned(), "1-0".to_owned()));
    }

    #[test]
    fn a_variation_and_a_comment_leave_the_mainline_as_it_reads() {
        let [game] = read("1. e4 (1. d4 {a\n\nlong} d5) e5 {b} 2. Nf3 ; c\n*\n")
            .try_into()
            .unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5", "g1f3"]);
        assert_eq!(game.errors, Vec::<String>::new());
    }

    #[test]
    fn an_illegal_move_ends_the_mainline_and_records_its_error() {
        let [game] = read("1. e4 e5 2. Qxh7 Nc6 *\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5"]);
        assert_eq!(
            game.errors,
            ["illegal san: 'Qxh7' in rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"]
        );
    }

    #[test]
    fn a_fen_tag_python_chess_cannot_read_leaves_no_move_and_no_key() {
        let [game] = read("[FEN \"garbage\"]\n\n1. e4 *\n").try_into().unwrap();

        assert_eq!(
            (game.moves, game.keys),
            (Vec::<String>::new(), Vec::<u64>::new())
        );
        assert_eq!(
            game.errors,
            ["expected 8 rows in position part of fen: 'garbage'"]
        );
    }

    #[test]
    fn a_position_no_legal_game_reaches_records_an_error_and_no_move() {
        let [game] = read("[FEN \"4k3/8/8/8/8/8/8/8 w - - 0 1\"]\n\n1. Kd7 *\n")
            .try_into()
            .unwrap();

        assert_eq!(
            game.errors,
            ["invalid position in fen: '4k3/8/8/8/8/8/8/8 w - - 0 1'"]
        );
        assert_eq!(
            (game.moves, game.keys),
            (Vec::<String>::new(), Vec::<u64>::new())
        );
    }

    #[test]
    fn a_null_move_out_of_check_records_an_error_and_ends_the_mainline() {
        let [game] = read("[FEN \"4k3/8/8/8/8/8/8/r3K3 w - - 0 1\"]\n\n1. -- Kd7 *\n")
            .try_into()
            .unwrap();

        assert_eq!(
            game.errors,
            ["illegal san: '--' in 4k3/8/8/8/8/8/8/r3K3 w - - 0 1"]
        );
        assert_eq!(game.moves, Vec::<String>::new());
        assert_eq!(game.keys.len(), 1);
    }

    #[test]
    fn a_word_holding_no_token_is_reported_apart_from_the_errors() {
        let [game] = read("1. e4 hello e5 Qh9 2. Nf3 *\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5", "g1f3"]);
        assert_eq!(game.errors, Vec::<String>::new());
        assert_eq!(game.skipped, ["hello", "Qh9"]);
    }

    #[test]
    fn a_word_running_into_a_token_other_than_a_move_is_reported() {
        let [game] = read("1. e4 Qh9! (hello) e9$1 e5 world* {a}\n")
            .try_into()
            .unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5"]);
        assert_eq!(game.skipped, ["Qh9", "hello", "e9", "world"]);
    }

    #[test]
    fn a_word_is_reported_wherever_the_reader_passes_over_it() {
        let [game] = read("hello 1. e4 (1. d4 inside) {a}after e5 last\nend\n")
            .try_into()
            .unwrap();

        assert_eq!(game.skipped, ["hello", "inside", "after", "last", "end"]);
    }

    #[test]
    fn a_word_running_into_a_move_is_reported_on_either_side() {
        let [game] = read("1. e4hello helloe5 2. Sf3 Pc6\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5", "f2f3", "c7c6"]);
        assert_eq!(game.skipped, ["hello", "hello", "S", "P"]);
    }

    #[test]
    fn marks_running_off_a_move_and_an_ellipsis_in_a_number_are_not_reported() {
        let [game] = read("1. e4+ 1…e5# 2.…Nf3x\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5", "g1f3"]);
        assert_eq!(game.skipped, Vec::<String>::new());
    }

    #[test]
    fn a_variation_the_text_never_closes_is_reported() {
        let [game] = read("1. e4 ( e5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4"]);
        assert_eq!(game.skipped, ["("]);
    }

    #[test]
    fn a_digit_running_into_the_move_before_it_is_reported() {
        let [game] = read("1. e41 e5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5"]);
        assert_eq!(game.skipped, ["1"]);
    }

    #[test]
    fn a_variation_opening_before_any_move_is_reported() {
        let [game] = read("( e4\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4"]);
        assert_eq!(game.skipped, ["("]);
    }

    #[test]
    fn a_variation_closing_with_none_open_is_reported() {
        let [game] = read("1. e4 ) e5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5"]);
        assert_eq!(game.skipped, [")"]);
    }

    #[test]
    fn a_variation_closed_twice_is_reported_once() {
        let [game] = read("1. e4 ( c5 ) ) e5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5"]);
        assert_eq!(game.skipped, [")"]);
    }

    #[test]
    fn a_variation_closing_where_one_is_open_is_not_reported() {
        let [game] = read("1. e4 ( c5 ) e5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4", "e7e5"]);
        assert_eq!(game.skipped, Vec::<String>::new());
    }

    #[test]
    fn a_comment_the_text_never_closes_is_reported() {
        let [game] = read("1. e4 {a note\ne5\n").try_into().unwrap();

        assert_eq!(moves(&game), ["e2e4"]);
        assert_eq!(game.skipped, ["{"]);
    }

    #[test]
    fn a_variation_an_illegal_move_opens_is_not_reported_as_left_open() {
        let [game] = read("1. e4 e4 e5\n").try_into().unwrap();

        assert_eq!(game.errors.len(), 1);
        assert_eq!(game.skipped, Vec::<String>::new());
    }

    #[test]
    fn a_word_past_an_illegal_move_is_reported_beside_its_error() {
        let [game] = read("1. e4 e4 hello *\n").try_into().unwrap();

        assert_eq!(game.errors.len(), 1);
        assert_eq!(game.skipped, ["hello"]);
    }

    #[test]
    fn only_the_unparsed_part_of_a_tag_line_is_reported() {
        let [game] = read("[Event \"A\"] 1. e4\n[hello\n1. d4 *\n")
            .try_into()
            .unwrap();

        assert_eq!(moves(&game), ["d2d4"]);
        assert_eq!(game.tags[0], ("Event".to_owned(), "A".to_owned()));
        assert_eq!(game.skipped, ["1. e4", "[hello"]);
    }

    #[test]
    fn what_a_line_of_moves_holds_beside_its_moves_is_not_reported() {
        let [game] = read(concat!(
            "[Event \"A\"]\n% an escape\n\n",
            "1. e4 1...e5 2.Nf3! Nc6?! $1 {a note} 3 Bb5 ... a6 ",
            "(3...Nf6 {inside} 4. O-O) ; a rest\n",
            "% another escape\n4. Ba4+ Nf6x 5. O-O# 1-0\n",
        ))
        .try_into()
        .unwrap();

        assert_eq!(game.errors, Vec::<String>::new());
        assert_eq!(game.moves.len(), 9);
        assert_eq!(game.skipped, Vec::<String>::new());
    }

    #[test]
    fn an_unknown_variant_reads_its_moves_and_takes_no_key() {
        let [game] = read("[Variant \"Bughouse\"]\n\n1. e4 *\n")
            .try_into()
            .unwrap();

        assert_eq!(moves(&game), ["e2e4"]);
        assert_eq!(game.errors, ["unsupported variant: Bughouse"]);
        assert_eq!(game.keys, Vec::<u64>::new());
    }

    mod generated {
        use proptest::{collection::vec, option::weighted, prelude::*, sample::Index};
        use shakmaty::{
            CastlingMode, Chess, EnPassantMode, Move, Position,
            fen::Fen,
            san::{San, SanPlus},
            uci::UciMove,
            zobrist::Zobrist64,
        };

        use std::fmt::Write;

        use super::read;
        use crate::tags::Tags;

        const ENDINGS: [&str; 3] = ["\n", "\r", "\r\n"];
        const SPACES: [&str; 6] = [" ", "  ", "\t", "\n", "\r", "\r\n"];
        const GLYPHS: [&str; 9] = ["!", "!!", "!?", "?", "?!", "??", "$1", "$14", "$255"];
        const RESULTS: [&str; 4] = ["*", "1-0", "0-1", "1/2-1/2"];
        const NULLS: [&str; 3] = ["--", "Z0", "0000"];
        const SKIPPED: [&str; 6] = ["hello", "Qh9", "e9", "world", "Z", "!!!"];
        const SHAPED: [&str; 5] = ["Kd5", "Qxh7", "e4e5", "O-O-O", "Nf6"];
        const ROSTER: [(&str, &str); 7] = [
            ("Event", "?"),
            ("Site", "?"),
            ("Date", "????.??.??"),
            ("Round", "?"),
            ("White", "?"),
            ("Black", "?"),
            ("Result", "*"),
        ];
        const OTHERS: [&str; 2] = ["Annotator", "Opening"];

        #[derive(Clone, Debug)]
        struct Step {
            pick: Index,
            null: bool,
            uci: bool,
            number: Option<(bool, Index)>,
            glyph: Option<Index>,
            variation: Option<Index>,
            comment: Option<String>,
            rest: Option<String>,
            stray: Option<Index>,
            space: Index,
        }

        fn step() -> impl Strategy<Value = Step> {
            (
                (any::<Index>(), weighted(0.1, Just(())), any::<bool>()),
                weighted(0.5, (any::<bool>(), any::<Index>())),
                weighted(0.2, any::<Index>()),
                weighted(1.0 / 6.0, any::<Index>()),
                weighted(1.0 / 6.0, "[^{}]{0,20}"),
                weighted(0.1, "([(){}]|[^\r\n]){0,20}"),
                weighted(0.1, any::<Index>()),
                any::<Index>(),
            )
                .prop_map(
                    |((pick, null, uci), number, glyph, variation, comment, rest, stray, space)| {
                        Step {
                            pick,
                            null: null.is_some(),
                            uci,
                            number,
                            glyph,
                            variation,
                            comment,
                            rest,
                            stray,
                            space,
                        }
                    },
                )
        }

        fn tags() -> impl Strategy<Value = Vec<(String, String)>> {
            let names: Vec<&str> = ROSTER.iter().map(|(name, _)| *name).chain(OTHERS).collect();

            proptest::sample::subsequence(names, 1..=9)
                .prop_shuffle()
                .prop_flat_map(|names| {
                    let count = names.len();
                    (Just(names), vec("([\"\\\\]|[^\r\n]){0,12}", count))
                })
                .prop_map(|(names, values)| {
                    names.into_iter().map(str::to_owned).zip(values).collect()
                })
        }

        struct Expected {
            moves: Vec<String>,
            keys: Vec<u64>,
            errors: Vec<String>,
            outcome: String,
        }

        fn key(pos: &Chess) -> u64 {
            pos.zobrist_hash::<Zobrist64>(EnPassantMode::Legal).0
        }

        fn fen(pos: &Chess, halfmoves: u64, fullmoves: u64) -> String {
            let setup = Fen::from_position(pos, EnPassantMode::Legal).to_string();
            let fields: Vec<&str> = setup.split(' ').take(4).collect();
            format!("{} {halfmoves} {fullmoves}", fields.join(" "))
        }

        fn legal(pos: &Chess, word: &str) -> bool {
            word.parse::<San>().is_ok_and(|san| {
                let flipped = if let San::Normal {
                    role,
                    file,
                    rank,
                    capture,
                    to,
                    promotion,
                } = san
                {
                    San::Normal {
                        role,
                        file,
                        rank,
                        capture: !capture,
                        to,
                        promotion,
                    }
                } else {
                    san
                };
                san.to_move(pos).is_ok() || flipped.to_move(pos).is_ok()
            }) || word
                .parse::<UciMove>()
                .is_ok_and(|uci| uci.to_move(pos).is_ok())
        }

        struct Writer {
            pos: Chess,
            halfmoves: u64,
            fullmoves: u64,
            words: Vec<(String, usize)>,
            expected: Expected,
            stopped: bool,
        }

        impl Writer {
            fn new() -> Self {
                let pos = Chess::default();
                let keys = vec![key(&pos)];
                Self {
                    pos,
                    halfmoves: 0,
                    fullmoves: 1,
                    words: Vec::new(),
                    expected: Expected {
                        moves: Vec::new(),
                        keys,
                        errors: Vec::new(),
                        outcome: String::new(),
                    },
                    stopped: false,
                }
            }

            fn play(&mut self, step: &Step) -> bool {
                let legal_moves = self.pos.legal_moves();
                let null = step.null && !self.pos.is_check();

                if legal_moves.is_empty() && !null {
                    return false;
                }

                let space = step.space.index(SPACES.len());
                let (mut word, played, alternatives): (String, Option<Move>, Vec<Move>) = if null {
                    (
                        NULLS[step.pick.index(NULLS.len())].to_owned(),
                        None,
                        legal_moves.to_vec(),
                    )
                } else {
                    let m = *step.pick.get(&legal_moves);
                    let word = if step.uci {
                        m.to_uci(CastlingMode::Standard).to_string()
                    } else {
                        SanPlus::from_move(self.pos.clone(), m).to_string()
                    };
                    (
                        word,
                        Some(m),
                        legal_moves
                            .iter()
                            .copied()
                            .filter(|other| *other != m)
                            .collect(),
                    )
                };

                if let Some((white, gap)) = &step.number {
                    let dots = if *white { "." } else { "..." };
                    let gap = SPACES[gap.index(SPACES.len())];
                    word = format!("{}{dots}{gap}{word}", self.fullmoves);
                }
                if let Some(glyph) = &step.glyph {
                    word.push_str(GLYPHS[glyph.index(GLYPHS.len())]);
                }
                self.words.push((word, space));

                if let (Some(pick), false) = (&step.variation, alternatives.is_empty()) {
                    let other = *pick.get(&alternatives);
                    let word = format!("({})", SanPlus::from_move(self.pos.clone(), other));
                    self.words.push((word, space));
                }

                self.advance(played);

                if let Some(comment) = &step.comment {
                    self.words.push((format!("{{{comment}}}"), space));
                }
                if let Some(rest) = &step.rest {
                    self.words.push((format!("; {rest}"), space));
                }
                if let Some(pick) = &step.stray {
                    self.stray(*pick, space);
                }
                true
            }

            fn advance(&mut self, played: Option<Move>) {
                let black = self.pos.turn().is_black();
                let uci = if let Some(m) = played {
                    self.halfmoves = if m.is_zeroing() {
                        0
                    } else {
                        self.halfmoves + 1
                    };
                    self.pos.play_unchecked(m);
                    m.to_uci(CastlingMode::Standard).to_string()
                } else {
                    self.halfmoves += 1;
                    self.pos = self
                        .pos
                        .clone()
                        .swap_turn()
                        .expect("a side not in check passes");
                    "0000".to_owned()
                };
                if black {
                    self.fullmoves += 1;
                }
                if !self.stopped {
                    self.expected.moves.push(uci);
                    self.expected.keys.push(key(&self.pos));
                }
            }

            fn stray(&mut self, pick: Index, space: usize) {
                let pos = &self.pos;
                let shaped: Vec<&str> = SHAPED.iter().copied().filter(|w| !legal(pos, w)).collect();
                let pool: Vec<&str> = SKIPPED
                    .iter()
                    .copied()
                    .filter(|w| !legal(pos, w))
                    .chain(shaped.iter().copied())
                    .collect();
                let stray = *pick.get(&pool);

                if shaped.contains(&stray) && !self.stopped {
                    let at = fen(pos, self.halfmoves, self.fullmoves);
                    let ambiguous = stray.parse::<San>().is_ok_and(|san| {
                        matches!(san.to_move(pos), Err(shakmaty::san::SanError::AmbiguousSan))
                    });
                    self.expected.errors.push(if stray == "e4e5" {
                        format!("no matching legal move for e4e5 (e4 -> e5) in {at}")
                    } else if ambiguous {
                        format!("ambiguous san: '{stray}' in {at}")
                    } else {
                        format!("illegal san: '{stray}' in {at}")
                    });
                    self.stopped = true;
                }
                self.words.push((stray.to_owned(), space));
            }
        }

        fn written(
            tags: &[(String, String)],
            steps: &[Step],
            result: Index,
            endings: &[Index],
        ) -> (String, Expected) {
            let ending = |at: usize| ENDINGS[endings[at % endings.len()].index(ENDINGS.len())];
            let mut writer = Writer::new();

            for step in steps {
                if !writer.play(step) {
                    break;
                }
            }

            let result = RESULTS[result.index(RESULTS.len())];
            writer.words.push((result.to_owned(), 0));

            let mut text = String::new();
            for (at, (name, value)) in tags.iter().enumerate() {
                text.push_str(&Tags::line(name, value));
                text.push_str(ending(at));
            }
            text.push_str(ending(0));
            for (at, (word, space)) in writer.words.iter().enumerate() {
                let after = if word.starts_with(';') {
                    ending(at + 1)
                } else {
                    SPACES[*space]
                };
                write!(text, "{word}{after}").expect("a String takes a write");
            }
            text.push_str(ending(1));

            let tagged = tags
                .iter()
                .find(|(name, _)| name == "Result")
                .map(|(_, value)| value.as_str());
            writer.expected.outcome = match tagged {
                Some(value) if value != "*" => value.to_owned(),
                _ => result.to_owned(),
            };

            (text, writer.expected)
        }

        proptest! {
            #![proptest_config(ProptestConfig {
                cases: 256,
                failure_persistence: None,
                ..ProptestConfig::default()
            })]

            #[test]
            fn a_generated_game_reads_back_its_tags_moves_keys_and_errors(
                tags in tags(),
                steps in vec(step(), 0..=40),
                result in any::<Index>(),
                endings in vec(any::<Index>(), 1..=4),
            ) {
                let (text, expected) = written(&tags, &steps, result, &endings);
                let games = read(&text);

                prop_assert_eq!(games.len(), 1, "{:?}", text);
                let game = &games[0];
                let roster = ROSTER.iter().map(|(name, placeholder)| {
                    let value = if *name == "Result" {
                        expected.outcome.clone()
                    } else {
                        tags.iter()
                            .find(|(tag, _)| tag == name)
                            .map_or(*placeholder, |(_, value)| value.as_str())
                            .to_owned()
                    };
                    ((*name).to_owned(), value)
                });
                let others = tags.iter().filter(|(name, _)| OTHERS.contains(&name.as_str())).cloned();
                let wanted: Vec<(String, String)> = roster.chain(others).collect();

                prop_assert_eq!(&game.tags, &wanted, "{:?}", text);
                prop_assert_eq!(&game.moves, &expected.moves, "{:?}", text);
                prop_assert_eq!(&game.keys, &expected.keys, "{:?}", text);
                prop_assert_eq!(&game.errors, &expected.errors, "{:?}", text);
            }
        }
    }
}
