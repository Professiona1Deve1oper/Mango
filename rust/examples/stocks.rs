//! cargo run --example stocks

use mango::position::{Position, Side};
use mango::stock;

fn main() {
    // Apple in the study account: bought 1,000, sold 400, then 500 were taken by a call.
    let mut aapl = Position::new(1.0);
    let trades = [
        ("21 Oct", Side::Buy, 1000.0, 229.91526, 5.0),
        ("20 Nov", Side::Sell, 400.0, 248.0758, 2.0),
        ("23 Nov", Side::Sell, 500.0, 235.0, 0.0),
    ];
    println!(
        "{:<8} {:>5} {:>8} {:>10} {:>9} {:>12}",
        "Day", "Side", "Shares", "Price", "Held", "Realized"
    );
    for (day, side, quantity, price, fee) in trades {
        aapl.trade(side, quantity, price, fee);
        println!(
            "{day:<8} {:>5} {quantity:>8} {price:>10.4} {:>9} {:>12.2}",
            format!("{side:?}"),
            aapl.quantity,
            aapl.realized
        );
    }
    println!(
        "At 243.525 the last {} have a paper gain of {:.2}",
        aapl.quantity,
        aapl.unrealized(243.525)
    );
    println!("Fees {:.2}, so {:.2} in all\n", aapl.fees, aapl.profit(243.525));

    println!("Shares to risk $1,000 when buying at 256.51:");
    for stop in [254.0, 251.38, 243.68, 230.0] {
        let shares = stock::shares_for_risk(1000.0, 256.51, stop).unwrap_or(0);
        println!("  stop at {stop:>7.2}: {shares:>4} shares");
    }

    println!("\nTo get back to where you were:");
    for fall in [5.0, 10.0, 20.0, 50.0, 80.0] {
        println!(
            "  after a fall of {fall:>2}%, it has to rise {:>5.1}%",
            stock::rise_to_recover(fall)
        );
    }
}
