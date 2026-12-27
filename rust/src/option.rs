//! Options: what they are worth, how that changes, and what combinations pay.

use crate::solve::solve;
use std::f64::consts::{PI, SQRT_2};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Right {
    Call,
    Put,
}

/// Everything the price depends on, apart from the volatility.
#[derive(Debug, Clone, Copy)]
pub struct Contract {
    pub right: Right,
    pub spot: f64, // price of the stock
    pub strike: f64,
    pub years: f64, // until expiry
    pub rate: f64,  // interest rate, 0.04 for 4%
}

/// The price for one share, and how it moves.
#[derive(Debug, Clone, Copy)]
pub struct Value {
    pub price: f64,
    pub delta: f64, // for a 1.00 rise in the stock
    pub gamma: f64, // how much delta changes for that rise
    pub vega: f64,  // for one more point of volatility
    pub theta: f64, // for one day less
}

impl Contract {
    /// Black-Scholes, for no dividends and exercise only at the end.
    pub fn value(&self, volatility: f64) -> Value {
        let Contract { right, spot, strike, years, rate } = *self;
        let root = years.sqrt();
        let d1 = ((spot / strike).ln() + (rate + volatility.powi(2) / 2.0) * years)
            / (volatility * root);
        let d2 = d1 - volatility * root;
        let density = (-d1 * d1 / 2.0).exp() / (2.0 * PI).sqrt();
        let strike_today = strike * (-rate * years).exp();
        let sign = match right {
            Right::Call => 1.0,
            Right::Put => -1.0,
        };
        let theta_a_year = -spot * density * volatility / (2.0 * root)
            - sign * rate * strike_today * normal(sign * d2);
        Value {
            price: sign * (spot * normal(sign * d1) - strike_today * normal(sign * d2)),
            delta: sign * normal(sign * d1),
            gamma: density / (spot * volatility * root),
            vega: spot * density * root / 100.0,
            theta: theta_a_year / 365.0,
        }
    }

    /// The volatility that explains a price in the market.
    pub fn implied_volatility(&self, price: f64) -> Option<f64> {
        solve(|v| self.value(v).price, price, 0.01, 5.0)
    }

    /// What it pays at expiry, for one share, if the stock ends at `spot`.
    pub fn payoff(right: Right, strike: f64, spot: f64) -> f64 {
        match right {
            Right::Call => (spot - strike).max(0.0),
            Right::Put => (strike - spot).max(0.0),
        }
    }
}

/// One line of a spread: how many (below zero when sold), and at what price.
#[derive(Debug, Clone, Copy)]
pub struct Leg {
    pub contracts: f64,
    pub right: Right,
    pub strike: f64,
    pub price: f64,
}

/// Profit in USD at expiry, for all legs together. Each contract is 100 shares.
pub fn profit_at_expiry(legs: &[Leg], spot: f64) -> f64 {
    legs.iter()
        .map(|l| l.contracts * 100.0 * (Contract::payoff(l.right, l.strike, spot) - l.price))
        .sum()
}

/// Stock prices where the profit is zero. The profit is straight between strikes, so it
/// is enough to look for a change of sign in each stretch.
pub fn break_evens(legs: &[Leg]) -> Vec<f64> {
    let mut points: Vec<f64> = legs.iter().map(|l| l.strike).collect();
    points.sort_by(f64::total_cmp);
    points.dedup();
    let Some(&highest) = points.last() else { return Vec::new() };
    points.insert(0, 0.0);
    points.push(highest * 3.0);
    points
        .windows(2)
        .filter_map(|ends| {
            let (a, b) = (profit_at_expiry(legs, ends[0]), profit_at_expiry(legs, ends[1]));
            (a * b < 0.0).then(|| ends[0] + (ends[1] - ends[0]) * a / (a - b))
        })
        .collect()
}

/// The chance that a normal random number is below `x`.
///
/// From a series that adds ever smaller terms. The standard library has no such function.
pub fn normal(x: f64) -> f64 {
    if x.abs() > 8.0 {
        return if x > 0.0 { 1.0 } else { 0.0 };
    }
    let (mut term, mut sum, mut n) = (x, x, 1.0);
    while term.abs() > 1e-17 * sum.abs().max(1e-300) {
        n += 2.0;
        term *= x * x / n;
        sum += term;
    }
    0.5 + sum * (-x * x / 2.0).exp() / (SQRT_2 * PI.sqrt())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    const AAPL: Contract = Contract {
        right: Right::Call,
        spot: 243.52,
        strike: 235.0,
        years: 23.0 / 365.0,
        rate: 0.04,
    };

    #[test]
    fn agrees_with_the_app() {
        let v = AAPL.value(0.27);
        assert!(close(v.price, 12.011771484387111, 1e-9));
        assert!(close(v.delta, 0.724589615476385, 1e-9));
        assert!(close(v.gamma, 0.02023124391367249, 1e-9));
        assert!(close(v.vega, 0.2041223652297318, 1e-9));
        assert!(close(v.theta, -0.13783180738675538, 1e-9));
        let put = Contract { right: Right::Put, ..AAPL }.value(0.27);
        assert!(close(put.price, 2.9001885869938775, 1e-9));
        assert!(close(put.theta, -0.11214321373167521, 1e-9));
    }

    #[test]
    fn finds_the_volatility_again() {
        assert!(close(AAPL.implied_volatility(12.055).unwrap(), 0.27211517960106035, 1e-8));
        // Less than it is worth at once, so no volatility explains it.
        assert_eq!(AAPL.implied_volatility(5.0), None);
    }

    #[test]
    fn a_call_less_a_put_is_the_stock_less_the_strike() {
        let put = Contract { right: Right::Put, ..AAPL };
        let strike_today = AAPL.strike * (-AAPL.rate * AAPL.years).exp();
        let difference = AAPL.value(0.3).price - put.value(0.3).price;
        assert!(close(difference, AAPL.spot - strike_today, 1e-9));
    }

    #[test]
    fn the_nvda_spread_has_a_floor_and_a_cap() {
        let legs = [
            Leg { contracts: 10.0, right: Right::Call, strike: 145.0, price: 5.69 },
            Leg { contracts: -10.0, right: Right::Call, strike: 155.0, price: 2.43 },
        ];
        assert!(close(profit_at_expiry(&legs, 100.0), -3260.0, 1e-6));
        assert!(close(profit_at_expiry(&legs, 200.0), 6740.0, 1e-6));
        let found = break_evens(&legs);
        assert!(found.len() == 1 && close(found[0], 148.26, 1e-6));
    }
}
