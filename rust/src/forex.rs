//! Forex: one currency priced in another.

/// A pair such as EUR/USD: how many `quote` one `base` costs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pair {
    pub base: String,
    pub quote: String,
}

/// Why a piece of text is not a pair.
#[derive(Debug, PartialEq, Eq)]
pub enum BadPair {
    NoSlash,
    NotACurrency(String),
    SameTwice,
}

/// Lets you write `"EUR/USD".parse::<Pair>()`.
impl std::str::FromStr for Pair {
    type Err = BadPair;

    fn from_str(text: &str) -> Result<Self, BadPair> {
        let (base, quote) = text.split_once('/').ok_or(BadPair::NoSlash)?;
        for code in [base, quote] {
            if code.len() != 3 || !code.chars().all(|c| c.is_ascii_uppercase()) {
                return Err(BadPair::NotACurrency(code.to_string()));
            }
        }
        if base == quote {
            return Err(BadPair::SameTwice);
        }
        Ok(Pair { base: base.to_string(), quote: quote.to_string() })
    }
}

impl Pair {
    /// The smallest move people talk about: 0.0001, or 0.01 when the yen is priced.
    pub fn pip(&self) -> f64 {
        if self.quote == "JPY" { 0.01 } else { 0.0001 }
    }

    pub fn pips(&self, from: f64, to: f64) -> f64 {
        (to - from) / self.pip()
    }

    /// Profit in USD on `amount` of the base currency (below zero when sold).
    /// It is made in the quote currency, so for USD/JPY it is changed back to dollars at
    /// the closing price. `None` for a pair without the dollar.
    pub fn profit_usd(&self, amount: f64, entry: f64, exit: f64) -> Option<f64> {
        let made = (exit - entry) * amount;
        match (self.base.as_str(), self.quote.as_str()) {
            (_, "USD") => Some(made),
            ("USD", _) => Some(made / exit),
            _ => None,
        }
    }
}

/// The price of one pair from two others that share the dollar:
/// EUR/USD times USD/JPY is EUR/JPY.
pub fn cross(eur_usd: f64, usd_jpy: f64) -> f64 {
    eur_usd * usd_jpy
}

/// The fair price for exchanging later. The currency with the higher rate is worth less
/// in the future, or there would be free money.
pub fn forward(spot: f64, base_rate: f64, quote_rate: f64, years: f64) -> f64 {
    spot * (1.0 + quote_rate * years) / (1.0 + base_rate * years)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    #[test]
    fn reads_pairs() {
        let pair: Pair = "EUR/USD".parse().unwrap();
        assert_eq!((pair.base.as_str(), pair.quote.as_str()), ("EUR", "USD"));
        assert_eq!("EURUSD".parse::<Pair>(), Err(BadPair::NoSlash));
        assert_eq!("EUR/usd".parse::<Pair>(), Err(BadPair::NotACurrency("usd".into())));
        assert_eq!("USD/USD".parse::<Pair>(), Err(BadPair::SameTwice));
    }

    #[test]
    fn trades_in_the_study_account() {
        let gbp: Pair = "GBP/USD".parse().unwrap();
        assert!(close(gbp.profit_usd(400_000.0, 1.26342, 1.2553).unwrap(), -3248.0, 0.01));
        assert!(close(gbp.pips(1.26342, 1.2553), -81.2, 1e-6));
        let yen: Pair = "USD/JPY".parse().unwrap();
        let made = yen.profit_usd(2_000_000.0, 151.748, 147.9145).unwrap();
        assert!(close(made, -51_834.0, 0.5));
    }

    #[test]
    fn higher_rates_mean_a_lower_forward() {
        assert!(forward(1.05, 0.02, 0.04, 1.0) > 1.05);
        assert!(close(cross(1.05, 150.0), 157.5, 1e-9));
    }
}
