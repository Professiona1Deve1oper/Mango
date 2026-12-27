//! cargo run --example forex

use mango::forex::{BadPair, Pair, cross, forward};

fn main() -> Result<(), BadPair> {
    println!("Closed and open trades in the study account:");
    for (name, amount, entry, exit) in [
        ("USD/JPY", -1_000_000.0, 150.253664, 150.399),
        ("GBP/USD", 400_000.0, 1.26342, 1.2553),
        ("EUR/USD", -750_000.0, 1.06528, 1.052595),
        ("USD/JPY", 2_000_000.0, 151.748, 147.9145),
    ] {
        let pair: Pair = name.parse()?; // a typo here would end the program with the reason
        let profit = pair.profit_usd(amount, entry, exit).expect("all have the dollar");
        println!(
            "  {name} {amount:>10.0} from {entry:>10.5} to {exit:>10.5}: {:>7.1} pips, {profit:>10.2} USD",
            pair.pips(entry, exit)
        );
    }

    println!("\nEUR/USD 1.0526 and USD/JPY 147.91 make EUR/JPY {:.2}", cross(1.0526, 147.91));
    println!(
        "USD/JPY in a year, with 4% in the US and 0.75% in Japan: {:.2}",
        forward(147.91, 0.04, 0.0075, 1.0)
    );

    println!("\nWhat is wrong with these?");
    for text in ["EURUSD", "EUR/dollar", "USD/USD"] {
        println!("  {text:<12} {:?}", text.parse::<Pair>().unwrap_err());
    }
    Ok(())
}
