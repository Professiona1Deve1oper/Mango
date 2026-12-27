//! An exchange in miniature: buyers and sellers waiting in line, best price first.
//!
//! Prices are whole ticks, not `f64`. Whole numbers are exact, and they can be used as
//! keys, which is what keeps the lines in order here.

use crate::position::Side;
use std::collections::{BTreeMap, VecDeque};

/// A price in whole ticks. For a share, one tick is a cent, so 24350 is 243.50.
pub type Ticks = u64;

#[derive(Debug, Clone, PartialEq, Eq)]
struct Waiting {
    id: u64,
    quantity: u64,
}

/// One trade: whose waiting order it was, and how much at what price.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Trade {
    pub waiting_id: u64,
    pub quantity: u64,
    pub price: Ticks,
}

/// Orders waiting to trade. At each price, whoever came first is first in line.
#[derive(Debug, Default)]
pub struct OrderBook {
    bids: BTreeMap<Ticks, VecDeque<Waiting>>,
    asks: BTreeMap<Ticks, VecDeque<Waiting>>,
    last_id: u64,
}

impl OrderBook {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn best_bid(&self) -> Option<Ticks> {
        self.bids.keys().next_back().copied()
    }

    pub fn best_ask(&self) -> Option<Ticks> {
        self.asks.keys().next().copied()
    }

    /// The gap between the best buyer and the best seller.
    pub fn spread(&self) -> Option<Ticks> {
        Some(self.best_ask()? - self.best_bid()?)
    }

    /// Trade with what is waiting, up to `limit`, and wait in line with the rest.
    /// Returns the order's number and its trades so far.
    pub fn limit(&mut self, side: Side, quantity: u64, limit: Ticks) -> (u64, Vec<Trade>) {
        self.last_id += 1;
        let id = self.last_id;
        let (trades, left) = self.take(side, quantity, Some(limit));
        if left > 0 {
            let line = match side {
                Side::Buy => &mut self.bids,
                Side::Sell => &mut self.asks,
            };
            line.entry(limit).or_default().push_back(Waiting { id, quantity: left });
        }
        (id, trades)
    }

    /// Trade at whatever price there is. What cannot be filled is dropped.
    pub fn market(&mut self, side: Side, quantity: u64) -> Vec<Trade> {
        self.take(side, quantity, None).0
    }

    /// Take an order out of the line. `false` if it is not there, or no longer.
    pub fn cancel(&mut self, id: u64) -> bool {
        for lines in [&mut self.bids, &mut self.asks] {
            for line in lines.values_mut() {
                if let Some(place) = line.iter().position(|w| w.id == id) {
                    line.remove(place);
                    lines.retain(|_, line| !line.is_empty());
                    return true;
                }
            }
        }
        false
    }

    fn take(&mut self, side: Side, quantity: u64, limit: Option<Ticks>) -> (Vec<Trade>, u64) {
        let mut left = quantity;
        let mut trades = Vec::new();
        while left > 0 {
            // A buyer meets the cheapest seller, and a seller the highest buyer.
            let best = match side {
                Side::Buy => self.asks.first_entry(),
                Side::Sell => self.bids.last_entry(),
            };
            let Some(mut line) = best else { break };
            let price = *line.key();
            let too_far = limit.is_some_and(|limit| match side {
                Side::Buy => price > limit,
                Side::Sell => price < limit,
            });
            if too_far {
                break;
            }
            let queue = line.get_mut();
            while left > 0 {
                let Some(first) = queue.front_mut() else { break };
                let traded = left.min(first.quantity);
                trades.push(Trade { waiting_id: first.id, quantity: traded, price });
                first.quantity -= traded;
                left -= traded;
                if first.quantity == 0 {
                    queue.pop_front();
                }
            }
            if queue.is_empty() {
                line.remove();
            }
        }
        (trades, left)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn book() -> OrderBook {
        let mut book = OrderBook::new();
        book.limit(Side::Sell, 100, 24350); // 1
        book.limit(Side::Sell, 200, 24350); // 2
        book.limit(Side::Sell, 500, 24351); // 3
        book.limit(Side::Buy, 300, 24349); // 4
        book
    }

    #[test]
    fn best_price_first_then_who_came_first() {
        let trades = book().market(Side::Buy, 350);
        let found: Vec<_> = trades.iter().map(|t| (t.waiting_id, t.quantity, t.price)).collect();
        assert_eq!(found, [(1, 100, 24350), (2, 200, 24350), (3, 50, 24351)]);
    }

    #[test]
    fn a_limit_order_waits_with_the_rest() {
        let mut book = book();
        assert_eq!(book.spread(), Some(1));
        let (id, trades) = book.limit(Side::Buy, 400, 24350);
        assert_eq!(trades.iter().map(|t| t.quantity).sum::<u64>(), 300);
        assert_eq!((book.best_bid(), book.best_ask()), (Some(24350), Some(24351)));
        assert!(book.cancel(id));
        assert!(!book.cancel(id));
        assert_eq!(book.best_bid(), Some(24349));
    }

    #[test]
    fn a_market_order_takes_what_there_is() {
        let mut book = book();
        let sold: u64 = book.market(Side::Sell, 1000).iter().map(|t| t.quantity).sum();
        assert_eq!((sold, book.best_bid(), book.spread()), (300, None, None));
    }
}
