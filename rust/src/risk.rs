//! Risk: how much could go in a day, tried out on thousands of made-up days.

use std::f64::consts::PI;

/// Random numbers that are the same every time for the same seed, so a result can be
/// checked. Good enough to learn with, not for secrets.
pub struct Random(u64);

impl Random {
    pub fn new(seed: u64) -> Self {
        Random(seed)
    }

    /// Between 0 and 1. This recipe is called SplitMix64.
    pub fn uniform(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        (z ^ (z >> 31)) as f64 / u64::MAX as f64
    }

    /// Around 0, two thirds of the time between -1 and 1: the bell curve.
    pub fn normal(&mut self) -> f64 {
        let distance = (-2.0 * (1.0 - self.uniform()).max(f64::MIN_POSITIVE).ln()).sqrt();
        distance * (2.0 * PI * self.uniform()).cos()
    }
}

/// What made-up days did to a position. Losses are positive.
#[derive(Debug, Clone, Copy)]
pub struct ValueAtRisk {
    pub loss_95: f64,    // no worse on 19 days in 20
    pub loss_99: f64,    // no worse on 99 days in 100
    pub worst_days: f64, // average of the worst day in 100
}

/// Runs `days` made-up days through `profit`, which turns a day's random numbers into a
/// profit. `None` for too few days to say anything.
pub fn value_at_risk(
    days: usize,
    seed: u64,
    mut profit: impl FnMut(&mut Random) -> f64,
) -> Option<ValueAtRisk> {
    if days < 100 {
        return None;
    }
    let mut random = Random::new(seed);
    let mut results: Vec<f64> = (0..days).map(|_| profit(&mut random)).collect();
    results.sort_by(f64::total_cmp);
    let worst = &results[..days / 100];
    Some(ValueAtRisk {
        loss_95: -results[days / 20],
        loss_99: -results[days / 100],
        worst_days: -worst.iter().sum::<f64>() / worst.len() as f64,
    })
}

/// How much something moves in a typical day, from how much it moves in a year.
/// Moves partly cancel, so they grow with the square root of time.
pub fn daily(yearly: f64) -> f64 {
    yearly / 252f64.sqrt()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::close;

    #[test]
    fn matches_the_formula_for_one_stock() {
        // For a plain bell curve, 95% is 1.645 deviations and 99% is 2.326.
        let move_a_day = 100_000.0 * daily(0.16);
        let v = value_at_risk(200_000, 1, |r| r.normal() * move_a_day).unwrap();
        assert!((v.loss_95 / (1.645 * move_a_day) - 1.0).abs() < 0.02);
        assert!((v.loss_99 / (2.326 * move_a_day) - 1.0).abs() < 0.02);
        assert!(v.worst_days > v.loss_99 && v.loss_99 > v.loss_95);
    }

    #[test]
    fn two_things_that_move_apart_lose_less_together() {
        let one = value_at_risk(20_000, 2, |r| r.normal() * 1000.0).unwrap();
        let two = value_at_risk(20_000, 2, |r| (r.normal() + r.normal()) * 1000.0).unwrap();
        assert!(two.loss_95 < 2.0 * one.loss_95 * 0.8);
    }

    #[test]
    fn same_seed_same_answer() {
        let run = || value_at_risk(1000, 7, |r| r.normal()).unwrap().loss_95;
        assert_eq!(run(), run());
        assert!(value_at_risk(10, 7, |r| r.normal()).is_none());
        assert!(close(daily(252f64.sqrt()), 1.0, 1e-12));
    }
}
