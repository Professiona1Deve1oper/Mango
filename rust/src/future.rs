//! Futures: a promise to trade later, settled in cash every day.

/// What a contract is and how much of it you need to put up.
#[derive(Debug, Clone, Copy)]
pub struct Contract {
    pub name: &'static str,
    pub multiplier: f64, // USD for a move of 1.00
    pub tick: f64,       // the smallest move
    pub margin_pct: f64, // of the full value, to open one
}

pub const SP500: Contract = Contract { name: "ES", multiplier: 50.0, tick: 0.25, margin_pct: 8.0 };
pub const CRUDE: Contract =
    Contract { name: "CL", multiplier: 1000.0, tick: 0.01, margin_pct: 10.0 };
pub const NOTE: Contract =
    Contract { name: "ZN", multiplier: 1000.0, tick: 1.0 / 64.0, margin_pct: 2.0 };

impl Contract {
    /// The full value of what one contract controls.
    pub fn notional(&self, price: f64) -> f64 {
        price * self.multiplier
    }

    pub fn tick_value(&self) -> f64 {
        self.tick * self.multiplier
    }

    pub fn margin(&self, price: f64) -> f64 {
        self.notional(price) * self.margin_pct / 100.0
    }

    /// How many times larger the position is than the cash behind it.
    pub fn leverage(&self) -> f64 {
        100.0 / self.margin_pct
    }

    /// Cash in or out at the end of each day, for `contracts` bought at `entry`
    /// (sold, if below zero). The first day is measured from the entry.
    pub fn daily_cash(&self, contracts: f64, entry: f64, closes: &[f64]) -> Vec<f64> {
        let befores = std::iter::once(&entry).chain(closes);
        befores
            .zip(closes)
            .map(|(before, after)| (after - before) * contracts * self.multiplier)
            .collect()
    }

    /// How many contracts offset `stock_value` of stocks, rounded to a whole number.
    pub fn to_hedge(&self, stock_value: f64, price: f64) -> f64 {
        -(stock_value / self.notional(price)).round()
    }
}

/// The price at which holding the thing itself and holding the future cost the same:
/// today's price, plus interest until then, less any income from it.
pub fn fair_price(spot: f64, rate: f64, income: f64, years: f64) -> f64 {
    spot * (1.0 + (rate - income) * years)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    #[test]
    fn values_on_the_screen() {
        assert!(close(SP500.notional(6021.0), 301_050.0, 1e-6));
        assert!(close(SP500.tick_value(), 12.5, 1e-9));
        assert!(close(NOTE.tick_value(), 15.625, 1e-9));
        assert!(close(CRUDE.leverage(), 10.0, 1e-9));
    }

    #[test]
    fn daily_cash_adds_up_to_the_whole_gain() {
        let days = SP500.daily_cash(3.0, 6021.0, &[6040.0, 6010.0, 6100.75]);
        assert_eq!(days, [2850.0, -4500.0, 13612.5]);
        assert!(close(days.iter().sum(), (6100.75 - 6021.0) * 3.0 * 50.0, 1e-6));
        assert!(SP500.daily_cash(3.0, 6021.0, &[]).is_empty());
    }

    #[test]
    fn hedges_go_the_other_way() {
        assert_eq!(SP500.to_hedge(935_000.0, 6148.875), -3.0);
        assert_eq!(SP500.to_hedge(-935_000.0, 6148.875), 3.0);
    }
}
