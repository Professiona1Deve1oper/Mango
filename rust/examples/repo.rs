//! cargo run --example repo

use mango::date::Date;
use mango::repo::{Repo, carry_a_year, compounded};

fn main() {
    let day = |month, day| Date::new(2026, month, day).expect("a real date");
    let trades = [
        ("Borrow a week", 5e6, 3.68, day(10, 21), day(10, 28)),
        ("Lend over a weekend", 20e6, 3.695, day(10, 23), day(10, 26)),
        ("Lend a month", 10e6, 3.555, day(10, 29), day(11, 30)),
        ("Lend for the 10-year itself", 5e6, 3.48, day(11, 3), day(11, 4)),
        ("Borrow a week, large", 50e6, 3.565, day(11, 12), day(11, 19)),
    ];
    println!(
        "{:<28} {:>12} {:>7} {:>5} {:>11} {:>14}",
        "", "Cash", "Rate", "Days", "Interest", "Bonds held"
    );
    for (name, cash, rate_pct, start, end) in trades {
        let r = Repo { cash, rate_pct, start, end };
        println!(
            "{name:<28} {cash:>12.0} {rate_pct:>6.3}% {:>5} {:>11.2} {:>14.0}",
            r.days(),
            r.interest(),
            r.collateral(2.0)
        );
    }

    println!("\nHolding 5 million of the 4% 10-year at 99.625, funded in repo:");
    for rate in [2.0, 3.0, 3.68, 4.0, 5.0] {
        println!("  at {rate:.2}% it earns {:>9.0} a year", carry_a_year(5e6, 4.0, 99.625, rate));
    }
    println!("\n3.60% every night for 30 nights is {:.4}% for the month", compounded(3.6, 30));
}
