//! Repo: borrowing cash against bonds, for a night or a few weeks.

use crate::date::Date;

/// A loan of `cash` from `start` to `end`.
#[derive(Debug, Clone, Copy)]
pub struct Repo {
    pub cash: f64,
    pub rate_pct: f64,
    pub start: Date,
    pub end: Date,
}

impl Repo {
    pub fn days(&self) -> i64 {
        self.end - self.start
    }

    /// Money markets count a year as 360 days.
    pub fn interest(&self) -> f64 {
        self.cash * self.rate_pct / 100.0 * self.days() as f64 / 360.0
    }

    /// Cash going back at the end.
    pub fn repaid(&self) -> f64 {
        self.cash + self.interest()
    }

    /// The bonds the lender holds meanwhile, worth a little more than the cash.
    pub fn collateral(&self, haircut_pct: f64) -> f64 {
        self.cash / (1.0 - haircut_pct / 100.0)
    }
}

/// What holding a bond earns each year after paying to fund it, in USD: positive carry
/// means you are paid to wait.
pub fn carry_a_year(face: f64, coupon_pct: f64, price: f64, repo_rate_pct: f64) -> f64 {
    face * coupon_pct / 100.0 - face * price / 100.0 * repo_rate_pct / 100.0 * 365.0 / 360.0
}

/// A rate that is paid every night and lent again the next, as one rate for the period.
pub fn compounded(rate_pct: f64, nights: i32) -> f64 {
    let growth = (1.0 + rate_pct / 100.0 / 360.0).powi(nights);
    (growth - 1.0) * 360.0 / f64::from(nights) * 100.0
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    fn date(m: u32, d: u32) -> Date {
        Date::new(2026, m, d).unwrap()
    }

    #[test]
    fn interest_in_the_study_account() {
        let week = Repo { cash: 5e6, rate_pct: 3.68, start: date(10, 21), end: date(10, 28) };
        assert!(close(week.interest(), 3577.78, 0.005));
        let weekend = Repo { cash: 20e6, rate_pct: 3.695, start: date(10, 23), end: date(10, 26) };
        assert_eq!(weekend.days(), 3); // Friday to Monday
        assert!(close(weekend.interest(), 6158.33, 0.005));
        let month = Repo { cash: 10e6, rate_pct: 3.555, start: date(10, 29), end: date(11, 30) };
        assert!(close(month.interest(), 31600.0, 0.005));
    }

    #[test]
    fn the_haircut_protects_the_lender() {
        let r = Repo { cash: 9_800_000.0, rate_pct: 3.6, start: date(12, 1), end: date(12, 2) };
        assert!(close(r.collateral(2.0), 10_000_000.0, 1e-6));
    }

    #[test]
    fn rolling_every_night_earns_slightly_more() {
        let month = compounded(3.6, 30);
        assert!(month > 3.6 && month < 3.61);
        assert!(close(compounded(3.6, 1), 3.6, 1e-9));
    }
}
