//! Finding the input that gives a known output.
//!
//! A bond's price is easy to work out from its yield, but not the other way round. The
//! same goes for an option's volatility. So guess, look, and halve what is left.

/// The `x` between `low` and `high` where `f(x)` is `target`, for an `f` that only rises
/// or only falls. `None` if there is no such `x`.
pub fn solve(f: impl Fn(f64) -> f64, target: f64, mut low: f64, mut high: f64) -> Option<f64> {
    let rises = f(low) < f(high);
    let below = |x: f64| (f(x) < target) == rises;
    // Written this way round so that "not a number" is turned away too.
    if !(f(low).min(f(high)) <= target && target <= f(low).max(f(high))) {
        return None;
    }
    while high - low > 1e-12 * high.abs().max(1.0) {
        let middle = (low + high) / 2.0;
        if below(middle) {
            low = middle;
        } else {
            high = middle;
        }
    }
    Some((low + high) / 2.0)
}

#[cfg(test)]
mod tests {
    use super::solve;

    #[test]
    fn finds_a_square_root() {
        let root = solve(|x| x * x, 2.0, 0.0, 10.0).unwrap();
        assert!((root - 2f64.sqrt()).abs() < 1e-9);
    }

    #[test]
    fn works_downhill_too() {
        let x = solve(|x| 10.0 - x, 3.0, 0.0, 10.0).unwrap();
        assert!((x - 7.0).abs() < 1e-9);
    }

    #[test]
    fn says_when_there_is_no_answer() {
        assert_eq!(solve(|x| x, 11.0, 0.0, 10.0), None);
        assert_eq!(solve(|x| x, f64::NAN, 0.0, 10.0), None);
    }
}
