//! Stocks: size, cost, and what it takes to break even.

use crate::position::Side;

/// How many shares to trade so that being stopped out loses about `risk` USD.
/// `None` if the entry and the stop are the same price.
pub fn shares_for_risk(risk: f64, entry: f64, stop: f64) -> Option<u64> {
    let loss_each = (entry - stop).abs();
    (loss_each > 0.0 && risk > 0.0).then(|| (risk / loss_each) as u64)
}

/// What a trade cost compared with the middle price when it was sent, in USD.
/// Below zero is better than the middle.
pub fn trading_cost(side: Side, quantity: f64, price: f64, middle: f64, fee: f64) -> f64 {
    (price - middle) * side.sign() * quantity + fee
}

/// The average price of several fills, each (quantity, price). `None` if there are none.
pub fn average_price(fills: &[(f64, f64)]) -> Option<f64> {
    let shares: f64 = fills.iter().map(|(quantity, _)| quantity).sum();
    let paid: f64 = fills.iter().map(|(quantity, price)| quantity * price).sum();
    (shares > 0.0).then(|| paid / shares)
}

/// What borrowing shares to sell short costs for some nights, in USD.
pub fn borrow_fee(value: f64, rate_pct: f64, nights: u32) -> f64 {
    value * rate_pct / 100.0 / 360.0 * f64::from(nights)
}

/// How much a price has to rise to get back from a fall, in percent.
/// A fall of half needs a rise of 100%.
pub fn rise_to_recover(fall_pct: f64) -> f64 {
    (1.0 / (1.0 - fall_pct / 100.0) - 1.0) * 100.0
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    #[test]
    fn size_comes_from_the_risk() {
        assert_eq!(shares_for_risk(1000.0, 100.0, 98.0), Some(500));
        assert_eq!(shares_for_risk(1000.0, 98.0, 100.0), Some(500)); // short
        assert_eq!(shares_for_risk(1000.0, 100.0, 100.0), None);
    }

    #[test]
    fn cost_of_the_aapl_trade() {
        let cost = trading_cost(Side::Buy, 1000.0, 229.91526, 229.905, 5.0);
        assert!(close(cost, 15.26, 0.005));
    }

    #[test]
    fn the_twap_in_iwm() {
        let fills = [
            (300.0, 230.20),
            (300.0, 230.26),
            (300.0, 230.18),
            (300.0, 230.26),
            (300.0, 230.27),
            (300.0, 230.23),
            (300.0, 230.20),
            (298.0, 230.08),
            (2.0, 230.08),
            (300.0, 229.99),
            (300.0, 229.91),
        ];
        assert!(close(average_price(&fills).unwrap(), 230.158, 1e-6));
        assert_eq!(average_price(&[]), None);
    }

    #[test]
    fn half_needs_double() {
        assert!(close(rise_to_recover(50.0), 100.0, 1e-9));
        assert!(close(borrow_fee(186_140.0, 0.3, 1), 1.55, 0.005));
    }
}
