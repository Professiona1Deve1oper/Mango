//! Bonds: price from yield, yield from price, and how much one moves the other.

use crate::date::Date;
use crate::solve::solve;

/// A US Treasury: two coupons a year, prices for each 100 of face value.
#[derive(Debug, Clone, Copy)]
pub struct Bond {
    pub coupon_pct: f64,
    pub maturity: Date,
}

impl Bond {
    /// How many coupons are left, and the share of the current half year still to run.
    /// `None` once it has been repaid.
    fn schedule(&self, settle: Date) -> Option<(i32, f64)> {
        if settle >= self.maturity {
            return None;
        }
        let mut count = 1;
        while self.maturity.add_months(-6 * count) > settle {
            count += 1;
        }
        let previous = self.maturity.add_months(-6 * count);
        let next = self.maturity.add_months(-6 * (count - 1));
        Some((count, (next - settle) as f64 / (next - previous) as f64))
    }

    /// Interest earned since the last coupon, which the buyer pays to the seller.
    pub fn accrued(&self, settle: Date) -> Option<f64> {
        let (_, left) = self.schedule(settle)?;
        Some(self.coupon_pct / 2.0 * (1.0 - left))
    }

    /// The clean price (without accrued interest) for a yield in percent.
    pub fn price(&self, settle: Date, yield_pct: f64) -> Option<f64> {
        let (count, left) = self.schedule(settle)?;
        let discount = 1.0 / (1.0 + yield_pct / 200.0); // for half a year
        let coupons: f64 =
            (0..count).map(|n| self.coupon_pct / 2.0 * discount.powf(left + f64::from(n))).sum();
        let repaid = 100.0 * discount.powf(left + f64::from(count - 1));
        Some(coupons + repaid - self.accrued(settle)?)
    }

    /// The yield in percent for a clean price.
    pub fn yield_pct(&self, settle: Date, price: f64) -> Option<f64> {
        self.schedule(settle)?;
        solve(|y| self.price(settle, y).unwrap_or(f64::NAN), price, -10.0, 100.0)
    }

    /// What 1 basis point less yield adds to the price of 100 face.
    pub fn dv01(&self, settle: Date, yield_pct: f64) -> Option<f64> {
        Some(self.price(settle, yield_pct - 0.005)? - self.price(settle, yield_pct + 0.005)?)
    }
}

/// Bond prices in 32nds, as dealers say them: 99.625 is `99-20`, and `99-20+` is half a
/// 32nd more.
pub fn in_32nds(price: f64) -> String {
    let halves = (price * 64.0).round() as i64;
    let plus = if halves % 2 == 1 { "+" } else { "" };
    format!("{}-{:02}{plus}", halves / 64, halves % 64 / 2)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    fn ten_year() -> (Bond, Date) {
        let maturity = Date::new(2036, 8, 15).unwrap();
        (Bond { coupon_pct: 4.0, maturity }, Date::new(2026, 10, 22).unwrap())
    }

    #[test]
    fn agrees_with_the_app() {
        let (bond, settle) = ten_year();
        assert!(close(bond.price(settle, 4.0461).unwrap(), 99.62494504282729, 1e-9));
        assert!(close(bond.yield_pct(settle, 99.625).unwrap(), 4.046093145896753, 1e-8));
        assert!(close(bond.dv01(settle, 4.0461).unwrap(), 0.08018125028408463, 1e-9));
        assert!(close(bond.accrued(settle).unwrap(), 0.7391304347826086, 1e-12));
    }

    #[test]
    fn a_yield_equal_to_the_coupon_means_a_price_of_100() {
        let bond = Bond { coupon_pct: 5.0, maturity: Date::new(2030, 5, 15).unwrap() };
        let on_a_coupon_date = Date::new(2026, 5, 15).unwrap();
        assert!(close(bond.price(on_a_coupon_date, 5.0).unwrap(), 100.0, 1e-9));
        assert!(bond.price(on_a_coupon_date, 6.0).unwrap() < 100.0);
    }

    #[test]
    fn nothing_after_it_is_repaid() {
        let (bond, _) = ten_year();
        assert_eq!(bond.price(bond.maturity, 4.0), None);
        assert_eq!(bond.yield_pct(bond.maturity, 100.0), None);
    }

    #[test]
    fn reads_like_a_dealer() {
        assert_eq!(in_32nds(99.625), "99-20");
        assert_eq!(in_32nds(100.484375), "100-15+");
        assert_eq!(in_32nds(100.0), "100-00");
    }
}
