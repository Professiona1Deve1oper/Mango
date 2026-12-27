//! cargo run --example options
//! cargo run --example options -- 250 235 30 27     (stock, strike, days, volatility %)

use mango::option::{Contract, Leg, Right, break_evens, profit_at_expiry};

fn main() {
    // Turning text into a number can fail, and one failure makes the whole list fail.
    let given: Result<Vec<f64>, _> = std::env::args().skip(1).map(|a| a.parse()).collect();
    let (spot, strike, days, volatility) = match given.as_deref() {
        Ok([]) => (243.52, 235.0, 23.0, 27.0),
        Ok(&[a, b, c, d]) if [a, b, c, d].iter().all(|n| *n > 0.0 && n.is_finite()) => (a, b, c, d),
        _ => {
            eprintln!("Give four numbers above 0: stock, strike, days, volatility %");
            std::process::exit(1);
        }
    };

    println!("Stock at {spot}, strike {strike}, {days} days, volatility {volatility}%\n");
    println!("{:<6} {:>8} {:>7} {:>7} {:>7} {:>7}", "", "Price", "Delta", "Gamma", "Vega", "Theta");
    for right in [Right::Call, Right::Put] {
        let c = Contract { right, spot, strike, years: days / 365.0, rate: 0.04 };
        let v = c.value(volatility / 100.0);
        println!(
            "{:<6} {:>8.2} {:>7.2} {:>7.3} {:>7.2} {:>7.2}",
            format!("{right:?}"),
            v.price,
            v.delta,
            v.gamma,
            v.vega,
            v.theta
        );
    }

    println!("\nWhat waiting does to the call, if the stock stays put:");
    for left in [90.0, 60.0, 30.0, 14.0, 7.0, 1.0] {
        let c =
            Contract { right: Right::Call, spot, strike: spot, years: left / 365.0, rate: 0.04 };
        let v = c.value(volatility / 100.0);
        println!(
            "  {left:>2} days left: {:>6.2}  {}",
            v.price,
            "#".repeat((v.price * 2.0) as usize)
        );
    }

    let leg = |contracts, right, strike, price| Leg { contracts, right, strike, price };
    let condor = [
        leg(5.0, Right::Put, 590.0, 1.21),
        leg(-5.0, Right::Put, 600.0, 3.06),
        leg(-5.0, Right::Call, 620.0, 4.80),
        leg(5.0, Right::Call, 630.0, 2.19),
    ];
    println!("\nThe SPY iron condor, by where SPY ends:");
    draw(&condor, 580, 640);
    for at in break_evens(&condor) {
        println!("  breaks even at {at:.2}");
    }
}

/// A sideways picture of the profit: losses to the left of the line, gains to the right.
fn draw(legs: &[Leg], from: u32, to: u32) {
    let results: Vec<_> =
        (from..=to).step_by(5).map(|s| (s, profit_at_expiry(legs, s.into()))).collect();
    let largest = results.iter().map(|(_, p)| p.abs()).fold(1.0, f64::max);
    for (spot, profit) in results {
        let bar = "#".repeat((profit.abs() / largest * 20.0).round() as usize);
        let (loss, gain) = if profit < 0.0 { (bar, String::new()) } else { (String::new(), bar) };
        println!("  {spot} {loss:>20}|{gain:<20} {profit:>8.0}");
    }
}
