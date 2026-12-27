//! Calendar dates, with just what bonds and repo need.

use std::fmt;
use std::ops::Sub;

/// A date. Fields are in this order so that comparing dates compares years first.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Date {
    year: i32,
    month: u32,
    day: u32,
}

impl Date {
    /// `None` if there is no such day, such as 30 February.
    pub fn new(year: i32, month: u32, day: u32) -> Option<Self> {
        let valid = (1..=12).contains(&month) && (1..=days_in_month(year, month)).contains(&day);
        valid.then_some(Date { year, month, day })
    }

    /// The same day some months later, or earlier if negative. The last day of a shorter
    /// month stands in for days it does not have.
    pub fn add_months(self, months: i32) -> Self {
        let count = self.year * 12 + self.month as i32 - 1 + months;
        let (year, month) = (count.div_euclid(12), count.rem_euclid(12) as u32 + 1);
        Date { year, month, day: self.day.min(days_in_month(year, month)) }
    }

    /// Days since 1 January of year 1.
    fn number(self) -> i64 {
        let before = i64::from(self.year) - 1;
        let years =
            before * 365 + before.div_euclid(4) - before.div_euclid(100) + before.div_euclid(400);
        let months: u32 = (1..self.month).map(|m| days_in_month(self.year, m)).sum();
        years + i64::from(months + self.day) - 1
    }
}

/// `later - earlier` is a number of days.
impl Sub for Date {
    type Output = i64;

    fn sub(self, earlier: Date) -> i64 {
        self.number() - earlier.number()
    }
}

impl fmt::Display for Date {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}-{:02}-{:02}", self.year, self.month, self.day)
    }
}

fn days_in_month(year: i32, month: u32) -> u32 {
    let leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
    match month {
        2 if leap => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn date(y: i32, m: u32, d: u32) -> Date {
        Date::new(y, m, d).unwrap()
    }

    #[test]
    fn counts_days_across_months_and_leap_years() {
        assert_eq!(date(2026, 11, 30) - date(2026, 10, 29), 32);
        assert_eq!(date(2028, 3, 1) - date(2028, 2, 28), 2);
        assert_eq!(date(2027, 1, 1) - date(2026, 1, 1), 365);
        assert_eq!(date(2026, 1, 1) - date(2026, 1, 2), -1);
    }

    #[test]
    fn months_end_where_they_can() {
        assert_eq!(date(2026, 8, 31).add_months(-6), date(2026, 2, 28));
        assert_eq!(date(2026, 1, 15).add_months(-1), date(2025, 12, 15));
        assert_eq!(date(2026, 12, 15).add_months(1), date(2027, 1, 15));
    }

    #[test]
    fn impossible_dates_do_not_exist() {
        assert_eq!(Date::new(2026, 2, 30), None);
        assert_eq!(Date::new(2026, 13, 1), None);
    }
}
