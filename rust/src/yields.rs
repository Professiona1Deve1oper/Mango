//! Yields: basis points, yield futures and trading the shape of the curve.

/// One contract gains or loses this much for each basis point.
pub const YIELD_FUTURE_PER_BP: f64 = 10.0;

/// From one yield to another, in basis points. 4.00 to 4.25 is 25.
pub fn basis_points(from_pct: f64, to_pct: f64) -> f64 {
    (to_pct - from_pct) * 100.0
}

/// Profit on yield futures. Unlike a bond, they gain when yields rise.
pub fn future_profit(contracts: f64, entry_pct: f64, exit_pct: f64) -> f64 {
    basis_points(entry_pct, exit_pct) * contracts * YIELD_FUTURE_PER_BP
}

/// Yield futures that offset the rate risk of bonds with this total DV01.
/// Both are bought: when yields rise, the bonds lose and the futures gain.
pub fn futures_to_hedge(bond_dv01: f64) -> f64 {
    (bond_dv01 / YIELD_FUTURE_PER_BP).round()
}

/// How much of the second bond has the same DV01 as `face` of the first.
/// DV01s are for 100 face.
pub fn matching_face(face: f64, dv01: f64, other_dv01: f64) -> f64 {
    face * dv01 / other_dv01
}

/// A yield between two points on the curve, along a straight line. `curve` is
/// (years, yield) in order of years. `None` outside it.
pub fn at(curve: &[(f64, f64)], years: f64) -> Option<f64> {
    curve.windows(2).find_map(|ends| {
        let ((x0, y0), (x1, y1)) = (ends[0], ends[1]);
        (x0..=x1).contains(&years).then(|| y0 + (y1 - y0) * (years - x0) / (x1 - x0))
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    #[test]
    fn trades_in_the_study_account() {
        assert!(close(future_profit(20.0, 4.106, 4.120), 280.0, 1e-6));
        assert!(close(future_profit(-30.0, 4.205, 4.0125), 5775.0, 1e-6));
        assert!(close(future_profit(10.0, 3.937, 4.187), 2500.0, 1e-6));
    }

    #[test]
    fn hedge_and_curve() {
        assert_eq!(futures_to_hedge(4009.0), 401.0);
        assert!(close(matching_face(10e6, 0.0188, 0.17), 1_105_882.35, 0.01));
        let curve = [(2.0, 3.4), (5.0, 3.6), (10.0, 4.0)];
        assert!(close(at(&curve, 7.5).unwrap(), 3.8, 1e-9));
        assert_eq!(at(&curve, 10.0), Some(4.0));
        assert_eq!(at(&curve, 30.0), None);
    }
}
