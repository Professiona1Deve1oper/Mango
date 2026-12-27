//! cargo run --example yields

use mango::yields::{at, basis_points, future_profit, futures_to_hedge, matching_face};

fn main() {
    println!("Yield futures in the study account, $10 a basis point:");
    for (name, contracts, entry, exit) in [
        ("Yields up", 20.0, 4.106, 4.120),
        ("Yields down", -30.0, 4.205, 4.0125),
        ("Yields up again", 15.0, 4.009, 4.028),
        ("Target reached", 10.0, 3.937, 4.187),
    ] {
        println!(
            "  {name:<16} {contracts:>4} x {:>6.2} bp = {:>9.2}",
            basis_points(entry, exit),
            future_profit(contracts, entry, exit)
        );
    }

    // Per 100 face, from the bonds in the study account.
    let (dv01_2y, dv01_30y) = (0.0186, 0.1660);
    let face = 10e6;
    let other = matching_face(face, dv01_2y, dv01_30y);
    println!("\nSteepener: {face:.0} of the 2-year has the DV01 of {other:.0} of the 30-year");
    for (name, short, long) in [
        ("Both up 10 bp", 10.0, 10.0),
        ("30-year up 10 bp", 0.0, 10.0),
        ("30-year down 10 bp", 0.0, -10.0),
    ] {
        let profit = -face / 100.0 * dv01_2y * short + other / 100.0 * dv01_30y * long;
        println!("  {name:<20} {profit:>9.0}");
    }

    println!("\nTo hedge a DV01 of $4,009, buy {} yield futures", futures_to_hedge(4009.0));

    let curve = [(2.0, 3.42), (5.0, 3.59), (10.0, 3.98), (30.0, 4.40)];
    println!("\nThe curve, with the gaps filled in:");
    for years in [2, 3, 5, 7, 10, 20, 30] {
        if let Some(y) = at(&curve, years.into()) {
            println!("  {years:>2}Y {y:.2}% {}", "#".repeat(((y - 3.0) * 30.0) as usize));
        }
    }
}
