//! cargo run --example bonds

use mango::bond::{Bond, in_32nds};
use mango::date::Date;

fn main() {
    let settle = Date::new(2026, 10, 22).expect("a real date");
    let maturity = Date::new(2036, 8, 15).expect("a real date");
    let ten_year = Bond { coupon_pct: 4.0, maturity };

    // Every step here can fail for a bond that has been repaid, and `?` passes that on.
    let lesson = || -> Option<()> {
        let price = 99.625;
        let accrued = ten_year.accrued(settle)?;
        let yield_pct = ten_year.yield_pct(settle, price)?;
        println!("UST 10Y Aug36 at {price}, or {} in 32nds", in_32nds(price));
        println!("  yield          {yield_pct:>9.4}%");
        println!("  accrued        {accrued:>9.4} per 100");
        let face = 5_000_000.0;
        println!("  5 million cost {:>12.2}", face * (price + accrued) / 100.0);
        println!("  DV01           {:>12.2}", face / 100.0 * ten_year.dv01(settle, yield_pct)?);

        println!("\nPrice against yield. The steps get smaller: that is convexity.");
        let mut before = None;
        for tenth in (20..=60).step_by(5) {
            let y = f64::from(tenth) / 10.0;
            let p = ten_year.price(settle, y)?;
            let change = before.map_or(String::new(), |b: f64| format!("{:+.2}", p - b));
            println!("  {y:.1}%  {p:>7.2} {change:>7}  {}", "#".repeat((p / 3.0) as usize));
            before = Some(p);
        }

        println!("\nThe longer the bond, the more it moves:");
        for (name, coupon_pct, years) in
            [("2Y", 3.5, 2), ("5Y", 3.625, 5), ("10Y", 4.0, 10), ("30Y", 4.625, 30)]
        {
            let bond = Bond { coupon_pct, maturity: Date::new(2026 + years, 8, 15)? };
            println!(
                "  {name:>3}: {:>7.2} USD per bp on 1 million",
                10_000.0 * bond.dv01(settle, coupon_pct)?
            );
        }
        Some(())
    };
    lesson().expect("the bond has not been repaid yet");
}
