//! A position: how many you hold, what you paid, and what you have made.

/// Which way an order goes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Buy,
    Sell,
}

impl Side {
    /// +1 for a buy and -1 for a sell, which saves many an `if`.
    pub fn sign(self) -> f64 {
        match self {
            Side::Buy => 1.0,
            Side::Sell => -1.0,
        }
    }
}

/// Holdings in one instrument. `multiplier` is what a price move of 1.00 is worth in USD
/// for one unit: 1 for a share, 100 for an option, 50 for an S&P future.
#[derive(Debug, Clone, PartialEq)]
pub struct Position {
    pub quantity: f64, // below zero when short
    pub average_price: f64,
    pub realized: f64,
    pub fees: f64,
    multiplier: f64,
}

impl Position {
    pub fn new(multiplier: f64) -> Self {
        Position { quantity: 0.0, average_price: 0.0, realized: 0.0, fees: 0.0, multiplier }
    }

    /// Take in one trade. This is the same logic as `Position.apply` in the app.
    pub fn trade(&mut self, side: Side, quantity: f64, price: f64, fee: f64) {
        self.fees += fee;
        let change = quantity * side.sign();

        // Opening, or adding to what is there: the average price moves.
        if self.quantity * change >= 0.0 {
            let total = self.quantity.abs() + quantity;
            let paid = self.average_price * self.quantity.abs() + price * quantity;
            self.average_price = paid / total;
            self.quantity += change;
            return;
        }

        // Closing some or all of it: this is when a profit becomes real.
        let closed = quantity.min(self.quantity.abs());
        self.realized +=
            (price - self.average_price) * closed * self.quantity.signum() * self.multiplier;
        let before = self.quantity;
        self.quantity += change;
        if self.quantity == 0.0 {
            self.average_price = 0.0;
        } else if self.quantity * before < 0.0 {
            self.average_price = price; // went straight from long to short, or back
        }
    }

    /// What closing at `price` would add. On paper only, until you do.
    pub fn unrealized(&self, price: f64) -> f64 {
        (price - self.average_price) * self.quantity * self.multiplier
    }

    /// Everything, after fees.
    pub fn profit(&self, price: f64) -> f64 {
        self.realized + self.unrealized(price) - self.fees
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    #[test]
    fn selling_part_keeps_the_average_price() {
        let mut aapl = Position::new(1.0);
        aapl.trade(Side::Buy, 1000.0, 229.91526, 5.0);
        aapl.trade(Side::Sell, 400.0, 248.0758, 2.0);
        assert_eq!(aapl.quantity, 600.0);
        assert!(close(aapl.average_price, 229.91526, 1e-9));
        assert!(close(aapl.realized, 7264.22, 0.01));
    }

    #[test]
    fn a_short_gains_when_the_price_falls() {
        let mut p = Position::new(1.0);
        p.trade(Side::Sell, 100.0, 50.0, 0.0);
        assert_eq!(p.unrealized(45.0), 500.0);
        assert_eq!(p.unrealized(60.0), -1000.0);
    }

    #[test]
    fn it_can_go_through_zero() {
        let mut p = Position::new(1.0);
        p.trade(Side::Buy, 100.0, 10.0, 0.0);
        p.trade(Side::Sell, 150.0, 12.0, 0.0);
        assert_eq!((p.quantity, p.average_price, p.realized), (-50.0, 12.0, 200.0));
    }
}
