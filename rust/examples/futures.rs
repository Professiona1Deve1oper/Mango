//! cargo run --example futures

use mango::future::{CRUDE, NOTE, SP500, fair_price};

fn main() {
    println!(
        "{:<4} {:>10} {:>12} {:>10} {:>10} {:>9}",
        "", "Price", "Full value", "One tick", "Margin", "Leverage"
    );
    for (contract, price) in [(SP500, 6148.875), (CRUDE, 67.015), (NOTE, 112.2265625)] {
        println!(
            "{:<4} {price:>10.3} {:>12.0} {:>10.3} {:>10.0} {:>8.1}x",
            contract.name,
            contract.notional(price),
            contract.tick_value(),
            contract.margin(price),
            contract.leverage()
        );
    }

    // Three S&P futures bought at 6,021, with made-up closes on the way to the real exit.
    println!("\nLong 3 ES from 6,021.00. Cash moves every evening:");
    let closes = [6034.5, 6012.0, 5978.25, 6041.75, 6077.0, 6100.75];
    let mut total = 0.0;
    for (close, cash) in closes.iter().zip(SP500.daily_cash(3.0, 6021.0, &closes)) {
        total += cash;
        println!("  close {close:>8.2}  {cash:>10.2}  total {total:>10.2}");
    }

    println!(
        "\nShort ES to cover $935,000 of stock at 6,148.875: {} contracts",
        SP500.to_hedge(935_000.0, 6148.875)
    );
    println!(
        "Fair price in 3 months with the S&P 500 at 6,105, rates at 4% and dividends of 1.3%: {:.2}",
        fair_price(6105.0, 0.04, 0.013, 0.25)
    );
}
