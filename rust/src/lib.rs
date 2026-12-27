//! The sums behind each instrument in Mango, written to be read.
//!
//! Each module is one chapter of the Rust book in `docs/books`. The tests compare the
//! results with trades from the study account, so they agree with what is on screen.
//!
//! Prices are `f64` here to keep the code short. The app itself uses exact decimals for
//! money, and [`order_book`] shows another exact way: whole numbers of ticks.

pub mod bond;
pub mod date;
pub mod forex;
pub mod future;
pub mod option;
pub mod order_book;
pub mod position;
pub mod repo;
pub mod risk;
pub mod solve;
pub mod stock;
pub mod yields;

/// Whether two amounts are the same to within half a cent, or whatever `within` says.
pub fn close(a: f64, b: f64, within: f64) -> bool {
    (a - b).abs() <= within
}
