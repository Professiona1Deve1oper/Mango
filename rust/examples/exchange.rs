//! cargo run --example exchange

use mango::order_book::{OrderBook, Trade};
use mango::position::Side;

fn main() {
    let mut book = OrderBook::new();
    for (side, quantity, cents) in [
        (Side::Sell, 400, 24350),
        (Side::Sell, 900, 24351),
        (Side::Sell, 1500, 24353),
        (Side::Buy, 500, 24349),
        (Side::Buy, 800, 24348),
    ] {
        book.limit(side, quantity, cents);
    }
    show("At first", &book);

    println!("You buy 1,000 at the market:");
    let trades = book.market(Side::Buy, 1000);
    report(&trades);
    show("Now", &book);

    println!("You offer to buy 300 at 243.50:");
    let (id, trades) = book.limit(Side::Buy, 300, 24350);
    report(&trades);
    show("You are the best bid", &book);

    println!("You cancel: {}", if book.cancel(id) { "done" } else { "too late" });
    show("As before", &book);
}

fn dollars(cents: u64) -> String {
    format!("{}.{:02}", cents / 100, cents % 100)
}

fn report(trades: &[Trade]) {
    if trades.is_empty() {
        println!("  nothing trades yet, so it waits");
        return;
    }
    let (mut shares, mut paid) = (0, 0);
    for t in trades {
        println!("  {} at {}", t.quantity, dollars(t.price));
        shares += t.quantity;
        paid += t.quantity * t.price;
    }
    println!("  {shares} in all, at {:.4} on average", paid as f64 / shares as f64 / 100.0);
}

fn show(when: &str, book: &OrderBook) {
    let price = |p: Option<u64>| p.map_or("nobody".to_string(), dollars);
    println!("{when}: best bid {}, best ask {}\n", price(book.best_bid()), price(book.best_ask()));
}
