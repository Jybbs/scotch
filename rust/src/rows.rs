//! Lays the games a PGN text carries out as the columns one batch of the
//! index keeps, so a file's games reach Python as columns rather than as
//! one record each.

use std::mem;

use blake2::{Blake2b, Digest, digest::consts::U8};
use rayon::prelude::*;

use crate::{STANDARD, positions::rating, positions::standing, problems, read_encoded};

/// The most digits python-chess's `int` converts, per
/// `sys.get_int_max_str_digits`.
const DIGITS: usize = 4300;

/// The fewest bytes of text a part holds, so a small file is read whole.
const LEAST: usize = 1 << 20;

/// One game left out, as its place in the text and the `Date` and rating it
/// carried.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Left {
    /// The `Date` tag as `dated` reads it.
    pub dated: u32,
    /// The place of the game, counting from the first the caller names.
    pub place: u32,
    /// The higher of the two ratings, or 0 for none.
    pub rating: u32,
}

/// One problem line of a game left out: its place, its players, and each
/// problem it holds.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Note {
    /// The place of the game.
    pub place: u32,
    /// The players, as `White vs. Black`.
    pub players: String,
    /// Each problem of the game.
    pub problems: Vec<String>,
}

/// The games read with no problem and rated at or above the floor, one entry
/// in each column per game.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Kept {
    /// The `Date` tag as `dated` reads it.
    pub dated: Vec<u32>,
    /// The `FEN` tag.
    pub fen: Vec<Option<String>>,
    /// The 64-bit hash `key` sets of the game's fields.
    pub key: Vec<u64>,
    /// The mainline as `encoded` writes it.
    pub moves: Vec<Vec<u8>>,
    /// The count of the mainline's plies.
    pub plies: Vec<u32>,
    /// The place of the game, counting from the first the caller names.
    pub place: Vec<u32>,
    /// The key of each position the mainline reaches, each as 8 bytes in
    /// little-endian order, the first being the position it starts from.
    pub positions: Vec<Vec<u8>>,
    /// The higher of the two ratings, or 0 for none.
    pub rating: Vec<u32>,
    /// The `Result` tag.
    pub result: Vec<String>,
    /// The values of the Seven Tag Roster in order.
    pub roster: Vec<Vec<String>>,
    /// The rank `standing` gives the game.
    pub standing: Vec<u16>,
    /// The index of the game in these columns, once for each tag other than
    /// `Result` it carries, beside that tag's name and value.
    pub tag_rows: Vec<u32>,
    /// The name of each such tag.
    pub tag_names: Vec<String>,
    /// The value of each such tag.
    pub tag_values: Vec<String>,
    /// The `Variant` tag.
    pub variant: Vec<Option<String>>,
}

/// The games of a text laid out as columns.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct Rows {
    /// The count of games the text carries.
    pub games: u32,
    /// The games rated below the floor.
    pub below: Vec<Left>,
    /// The games read with no problem and rated at or above the floor.
    pub kept: Kept,
    /// The problems of each standard game left out for one.
    pub notes: Vec<Note>,
    /// The standard games left out for a problem.
    pub unread: Vec<Left>,
    /// The games naming a variant other than standard chess.
    pub variant: Vec<Left>,
}

/// Reads a `Date` tag as the number `YYYYMMDD`, a part it leaves unknown as
/// 0, so a later date reads as a larger number. A part counts only where it
/// holds ASCII digits, and reads as 0 where it holds more digits than
/// `DIGITS`.
#[must_use]
pub fn dated(date: &str) -> u32 {
    let mut parts = date.split('.').chain(["", ""]).map(|part| {
        if part.is_empty() || part.len() > DIGITS || !part.bytes().all(|b| b.is_ascii_digit()) {
            return 0;
        }

        part.bytes().fold(0u32, |sum, digit| {
            sum.saturating_mul(10)
                .saturating_add(u32::from(digit - b'0'))
        })
    });
    let (year, month, day) = (
        parts.next().unwrap_or(0),
        parts.next().unwrap_or(0),
        parts.next().unwrap_or(0),
    );

    year.min(9999) * 10000 + month.min(99) * 100 + day.min(99)
}

impl Rows {
    /// Appends `other`, whose places count from 0, numbering its first game
    /// `first` past this one's last place.
    fn append(&mut self, other: Rows, first: u32) {
        let at = self.games + first;
        let row = u32::try_from(self.kept.place.len()).unwrap_or(u32::MAX);
        let shifted = |lefts: Vec<Left>| {
            lefts.into_iter().map(move |left| Left {
                place: left.place + at,
                ..left
            })
        };

        self.games += other.games;
        self.below.extend(shifted(other.below));
        self.notes.extend(other.notes.into_iter().map(|note| Note {
            place: note.place + at,
            ..note
        }));
        self.unread.extend(shifted(other.unread));
        self.variant.extend(shifted(other.variant));

        let (kept, other) = (&mut self.kept, other.kept);

        kept.dated.extend(other.dated);
        kept.fen.extend(other.fen);
        kept.key.extend(other.key);
        kept.moves.extend(other.moves);
        kept.place
            .extend(other.place.into_iter().map(|place| place + at));
        kept.plies.extend(other.plies);
        kept.positions.extend(other.positions);
        kept.rating.extend(other.rating);
        kept.result.extend(other.result);
        kept.roster.extend(other.roster);
        kept.standing.extend(other.standing);
        kept.tag_names.extend(other.tag_names);
        kept.tag_rows
            .extend(other.tag_rows.into_iter().map(|at| at + row));
        kept.tag_values.extend(other.tag_values);
        kept.variant.extend(other.variant);
    }
}

/// Hashes the `Variant` tag, the values of the Seven Tag Roster, the `FEN`
/// tag, and the mainline `moves`, each led by its length as 4 little-endian
/// bytes and an absent tag as one zero byte, with `BLAKE2b` into 64 bits, read as
/// a little-endian number.
fn keyed(variant: Option<&str>, roster: &[String], fen: Option<&str>, moves: &[u8]) -> u64 {
    let mut hash = Blake2b::<U8>::new();
    let mut part = |data: Option<&[u8]>| {
        let data = data.unwrap_or(&[0]);

        hash.update(u32::try_from(data.len()).unwrap_or(u32::MAX).to_le_bytes());
        hash.update(data);
    };

    part(variant.map(str::as_bytes));
    for value in roster {
        part(Some(value.as_bytes()));
    }
    part(fen.map(str::as_bytes));
    part(Some(moves));

    u64::from_le_bytes(hash.finalize().into())
}

/// Lays out the games `text` carries, numbering the first `first`, reading
/// the text in parts across the threads rayon holds. A part opens on a line
/// holding an `[Event` tag, and a part the reader's own run from the one
/// before does not reach is read again from where that run ends, so the
/// games are those a single run over the text reads.
#[must_use]
pub fn rows(text: &str, floor: u16, first: u32) -> Rows {
    split(text, floor, first, rayon::current_num_threads() * 4, LEAST)
}

/// Lays out `text` as `rows` does, in at most `parts` parts of at least
/// `least` bytes.
fn split(text: &str, floor: u16, first: u32, parts: usize, least: usize) -> Rows {
    let starts = starts(text, parts, least);
    let ends = starts
        .iter()
        .skip(1)
        .copied()
        .chain([text.len()])
        .collect::<Vec<_>>();
    let held = starts
        .par_iter()
        .zip(&ends)
        .map(|(&from, &to)| chunk(text, from, to, floor))
        .collect::<Vec<_>>();
    let mut rows = Rows::default();
    let mut reached = 0;

    for ((&from, &to), part) in starts.iter().zip(&ends).zip(held) {
        let (part, end) = if from == reached {
            part
        } else {
            chunk(text, reached, to, floor)
        };

        reached = end.max(reached);
        rows.append(part, first);
    }

    rows
}

/// Lists the byte each part of `text` opens at, the first at 0 and each
/// other on a line opening `[Event` at least `least` bytes and a share of
/// the text past the one before, at most `parts` of them.
fn starts(text: &str, parts: usize, least: usize) -> Vec<usize> {
    let step = (text.len() / parts.max(1)).max(least);
    let mut starts = vec![0];
    let mut target = step;

    while target < text.len() {
        let from = text.floor_char_boundary(target);

        let Some(found) = text[from..].find("\n[Event ") else {
            break;
        };

        starts.push(from + found + 1);
        target = from + found + step;
    }

    starts
}

/// Lays out the games whose lines open in `text` from the byte `from` up to
/// the byte `to`, numbering them from 0, beside the byte the reader stops at.
fn chunk(text: &str, from: usize, to: usize, floor: u16) -> (Rows, usize) {
    let mut rows = Rows::default();
    let mut at = from;

    while at < to {
        let Some((mut game, next)) = read_encoded(text, at) else {
            break;
        };

        at = next;
        let tag = |name: &str| {
            game.tags
                .iter()
                .find(|(held, _)| held == name)
                .map(|(_, value)| value.as_str())
        };
        let rated = [tag("WhiteElo"), tag("BlackElo")]
            .into_iter()
            .filter_map(rating)
            .max()
            .map_or(0, u32::from);
        let place = rows.games;
        let left = Left {
            dated: dated(tag("Date").unwrap_or_default()),
            place,
            rating: rated,
        };

        rows.games += 1;

        if rated < u32::from(floor) {
            rows.below.push(left);
            continue;
        }

        let variant = tag("Variant").map(str::to_owned);
        let found = problems(variant.as_deref(), mem::take(&mut game.errors));

        if !found.is_empty() {
            let standard = variant.as_deref().is_none_or(|name| {
                STANDARD
                    .iter()
                    .any(|known| known.eq_ignore_ascii_case(name))
            });

            rows.notes.push(Note {
                place,
                players: format!(
                    "{} vs. {}",
                    tag("White").unwrap_or_default(),
                    tag("Black").unwrap_or_default()
                ),
                problems: found,
            });
            (if standard {
                &mut rows.unread
            } else {
                &mut rows.variant
            })
            .push(left);
            continue;
        }

        let fen = tag("FEN").map(str::to_owned);
        let kept = &mut rows.kept;
        let row = u32::try_from(kept.place.len()).unwrap_or(u32::MAX);

        kept.standing
            .push(standing(tag("WhiteElo"), tag("BlackElo")));
        kept.result
            .push(tag("Result").unwrap_or_default().to_owned());
        kept.roster.push(
            game.tags
                .iter()
                .take(7)
                .map(|(_, value)| value.clone())
                .collect(),
        );

        for (name, value) in game.tags.iter().filter(|(name, _)| name != "Result") {
            kept.tag_rows.push(row);
            kept.tag_names.push(name.clone());
            kept.tag_values.push(value.clone());
        }

        let roster = kept.roster.last().map_or(&[][..], Vec::as_slice);

        kept.key.push(keyed(
            variant.as_deref(),
            roster,
            fen.as_deref(),
            &game.encoded,
        ));
        kept.dated.push(left.dated);
        kept.plies
            .push(u32::try_from(game.keys.len().saturating_sub(1)).unwrap_or(u32::MAX));
        kept.positions
            .push(game.keys.iter().flat_map(|key| key.to_le_bytes()).collect());
        kept.moves.push(mem::take(&mut game.encoded));
        kept.place.push(place);
        kept.rating.push(rated);
        kept.fen.push(fen);
        kept.variant.push(variant);
    }

    (rows, at)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::encoded;

    #[test]
    fn parts_read_the_games_a_single_run_reads() {
        let text = (0..40)
            .map(|at| {
                let second = if at % 7 == 0 { "2. Ke5" } else { "2. Nf3" };

                format!(
                    "[Event \"E{at}\"]\n[White \"A\"]\n[WhiteElo \"{}\"]\n\n{{ [Event \"x\"]\n\n[Event \"y\"] }} 1. e4 e5 {second} *\n\n",
                    2000 + at * 20
                )
            })
            .collect::<Vec<_>>()
            .concat();
        let whole = split(&text, 2400, 3, 1, usize::MAX);

        assert_eq!(whole.games, 40);

        for (parts, least) in [(4, 10), (13, 1), (40, 200)] {
            assert_eq!(split(&text, 2400, 3, parts, least), whole);
        }
    }

    #[test]
    fn a_key_hashes_its_fields_as_the_python_digest_does() {
        let roster =
            ["Event", "Site", "2000.01.01", "1", "White", "Black", "1-0"].map(str::to_owned);

        assert_eq!(
            keyed(Some("Standard"), &roster, None, &[1, 2]),
            11_493_572_174_049_232_594
        );
        assert_eq!(
            keyed(
                None,
                &["a", "b", "c", "d", "e", "f", "g"].map(str::to_owned),
                Some("8/8/8/8/8/8/8/K6k w - - 0 1"),
                &[]
            ),
            17_354_312_212_475_325_075
        );
    }

    #[test]
    fn a_game_is_written_and_keyed_in_the_one_pass_that_reads_it() {
        let text = "[Event \"A\"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *\n\n\
            [Event \"B\"]\n[Variant \"Chess960\"]\n[FEN \"bbqnnrkr/pppppppp/8/8/8/8/PPPPPPPP/BBQNNRKR w HFhf - 0 1\"]\n\n\
            1. g3 g6 2. O-O O-O *\n\n\
            [Event \"C\"]\n[FEN \"8/8/8/8/8/8/8/K6k w - - 0 1\"]\n\n1. Kb1 --  2. Ka1 *\n";
        let rows = rows(text, 0, 1);
        let games = crate::read(text);

        assert_eq!((rows.kept.moves.len(), rows.variant.len()), (2, 1));

        for (at, &place) in rows.kept.place.iter().enumerate() {
            let game = &games[place as usize - 1];
            let tag = |name: &str| {
                game.tags
                    .iter()
                    .find(|(held, _)| held == name)
                    .map(|(_, value)| value.as_str())
            };

            assert_eq!(
                rows.kept.moves[at],
                encoded(tag("FEN"), tag("Variant"), game.moves.clone()).unwrap()
            );
            assert_eq!(
                rows.kept.positions[at],
                game.keys
                    .iter()
                    .flat_map(|key| key.to_le_bytes())
                    .collect::<Vec<u8>>()
            );
        }
    }

    #[test]
    fn a_date_reads_each_part_it_holds_and_leaves_an_unknown_one_as_zero() {
        for (date, expected) in [
            ("1981.08.30", 19_810_830),
            ("1981.??.??", 19_810_000),
            ("1981", 19_810_000),
            ("????.??.??", 0),
            ("99999999999.1.1", 99_990_101),
            ("1981.8.30.5", 19_810_830),
        ] {
            assert_eq!(dated(date), expected, "{date}");
        }
    }

    #[test]
    fn a_game_rated_below_the_floor_is_counted_and_keeps_nothing() {
        let rows = rows(
            "[WhiteElo \"2400\"]\n\n1. e4 e5 *\n\n[WhiteElo \"2600\"]\n\n1. d4 *\n",
            2500,
            5,
        );

        assert_eq!(rows.games, 2);
        assert_eq!(rows.below.len(), 1);
        assert_eq!(rows.below[0].place, 5);
        assert_eq!(rows.kept.place, [6]);
        assert_eq!(rows.kept.plies, [1]);
    }

    #[test]
    fn a_game_with_a_problem_is_left_out_with_its_players_and_each_problem() {
        let rows = rows("[White \"A\"]\n[Black \"B\"]\n\n1. e4 e5 2. Ke5 *\n", 0, 1);

        assert_eq!(rows.kept.place.len(), 0);
        assert_eq!(rows.unread.len(), 1);
        assert_eq!(rows.notes[0].players, "A vs. B");
        assert_eq!(rows.notes[0].problems.len(), 1);
    }

    #[test]
    fn a_game_naming_another_variant_is_left_out_as_a_variant() {
        let rows = rows("[Variant \"Atomic\"]\n\n1. e4 *\n", 0, 1);

        assert_eq!(rows.variant.len(), 1);
        assert_eq!(rows.notes[0].problems, ["unsupported variant: Atomic"]);
    }
}
