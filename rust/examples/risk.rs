//! cargo run --release --example risk

use mango::risk::{Random, daily, value_at_risk};

fn main() {
    // How much each moves in a year, and how much of that is the market as a whole.
    let holdings = [
        ("SPY", 488_000.0, 0.16, 1.0),
        ("IWM", 732_000.0, 0.22, 0.9),
        ("AMZN", 266_000.0, 0.30, 0.65),
    ];

    let one_day = |random: &mut Random, only: Option<&str>| -> f64 {
        let market = random.normal();
        holdings
            .iter()
            .map(|(name, value, yearly, follows)| {
                let own = random.normal();
                let share: f64 = *follows;
                let move_today = share * market + (1.0 - share * share).sqrt() * own;
                if only.is_none_or(|o| o == *name) {
                    value * daily(*yearly) * move_today
                } else {
                    0.0
                }
            })
            .sum()
    };

    println!("{:<10} {:>10} {:>10} {:>12}", "One day", "95% loss", "99% loss", "Worst 1%");
    let mut apart = 0.0;
    for only in holdings.iter().map(|h| Some(h.0)).chain([None]) {
        let v = value_at_risk(100_000, 1, |r| one_day(r, only)).expect("enough days");
        if only.is_some() {
            apart += v.loss_95;
        }
        println!(
            "{:<10} {:>10.0} {:>10.0} {:>12.0}",
            only.unwrap_or("Together"),
            v.loss_95,
            v.loss_99,
            v.worst_days
        );
    }
    println!("\nAdded up they would be {apart:.0}. Holding several things that do not move");
    println!("exactly together takes the difference off.");
}
