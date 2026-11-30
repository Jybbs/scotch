//! Lays the columns of the games `rows` read out as one Arrow record batch
//! under the columns the index's `ROWS` schema declares, so Python takes them
//! as a frame without building a value for each game.

use std::sync::Arc;

use arrow_array::{
    ArrayRef, BinaryArray, ListArray, RecordBatch, StringArray, StructArray, UInt16Array,
    UInt32Array, UInt64Array,
};
use arrow_buffer::OffsetBuffer;
use arrow_schema::{DataType, Field};

use crate::Kept;

/// Wraps `values` as a list column whose entry `at` holds the next
/// `lengths[at]` of them.
fn list(values: ArrayRef, lengths: impl IntoIterator<Item = usize>) -> ArrayRef {
    let field = Arc::new(Field::new_list_field(values.data_type().clone(), true));

    Arc::new(ListArray::new(
        field,
        OffsetBuffer::from_lengths(lengths),
        values,
        None,
    ))
}

/// Lays `kept` out one row per game under the columns of `ROWS`, naming the
/// file the games came from `address`.
///
/// # Panics
///
/// Never, since each column holds one entry per game.
#[must_use]
pub fn batch(kept: Kept, address: &str) -> RecordBatch {
    let games = kept.place.len();
    let mut tagged = vec![0; games];

    for &row in &kept.tag_rows {
        tagged[row as usize] += 1;
    }

    let strings =
        |values: &[String]| -> ArrayRef { Arc::new(StringArray::from_iter_values(values)) };
    let tags = StructArray::from(vec![
        (
            Arc::new(Field::new("name", DataType::Utf8, false)),
            strings(&kept.tag_names),
        ),
        (
            Arc::new(Field::new("value", DataType::Utf8, false)),
            strings(&kept.tag_values),
        ),
    ]);
    let origin = StructArray::from(vec![
        (
            Arc::new(Field::new("address", DataType::Utf8, false)),
            Arc::new(StringArray::from_iter_values(std::iter::repeat_n(
                address, games,
            ))) as ArrayRef,
        ),
        (
            Arc::new(Field::new("place", DataType::UInt32, false)),
            Arc::new(UInt32Array::from(kept.place)) as ArrayRef,
        ),
    ]);
    let roster = list(
        strings(&kept.roster.concat()),
        kept.roster.iter().map(Vec::len),
    );

    RecordBatch::try_from_iter([
        ("dated", Arc::new(UInt32Array::from(kept.dated)) as ArrayRef),
        (
            "errors",
            list(
                Arc::new(StringArray::from_iter_values(std::iter::empty::<&str>())),
                std::iter::repeat_n(0, games),
            ),
        ),
        ("fen", Arc::new(StringArray::from(kept.fen)) as ArrayRef),
        ("key", Arc::new(UInt64Array::from(kept.key)) as ArrayRef),
        (
            "moves",
            Arc::new(BinaryArray::from_iter_values(kept.moves)) as ArrayRef,
        ),
        ("origin", Arc::new(origin) as ArrayRef),
        (
            "plies",
            Arc::new(UInt16Array::from_iter_values(
                kept.plies
                    .into_iter()
                    .map(|plies| u16::try_from(plies).unwrap_or(u16::MAX)),
            )) as ArrayRef,
        ),
        (
            "positions",
            Arc::new(BinaryArray::from_iter_values(kept.positions)) as ArrayRef,
        ),
        (
            "rating",
            Arc::new(UInt32Array::from(kept.rating)) as ArrayRef,
        ),
        ("result", strings(&kept.result)),
        ("roster", roster),
        (
            "standing",
            Arc::new(UInt16Array::from(kept.standing)) as ArrayRef,
        ),
        ("tags", list(Arc::new(tags), tagged)),
        (
            "variant",
            Arc::new(StringArray::from(kept.variant)) as ArrayRef,
        ),
    ])
    .expect("every column holds one entry per game")
}
