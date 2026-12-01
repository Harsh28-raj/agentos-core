//! Restart policy (SPEC-P1.3): wait 1 s, 2 s, 4 s … up to 30 s between attempts; give up after
//! `MAX_FAILURES` failures within `WINDOW`, so a backend that can't start doesn't spin forever.

use std::collections::VecDeque;
use std::time::{Duration, Instant};

pub const MAX_FAILURES: usize = 5;
pub const WINDOW: Duration = Duration::from_secs(120);
const FIRST_DELAY: Duration = Duration::from_secs(1);
const MAX_DELAY: Duration = Duration::from_secs(30);

#[derive(Debug, PartialEq, Eq)]
pub enum Decision {
    Retry { attempt: u32, delay: Duration },
    GiveUp,
}

#[derive(Default)]
pub struct Backoff {
    failures: VecDeque<Instant>,
}

impl Backoff {
    pub fn record_failure(&mut self, now: Instant) -> Decision {
        self.failures.push_back(now);
        while self.failures.front().is_some_and(|first| now.duration_since(*first) > WINDOW) {
            self.failures.pop_front();
        }
        let attempt = self.failures.len() as u32;
        if self.failures.len() >= MAX_FAILURES {
            return Decision::GiveUp;
        }
        Decision::Retry { attempt, delay: delay_for(attempt) }
    }

    pub fn reset(&mut self) {
        self.failures.clear();
    }
}

fn delay_for(attempt: u32) -> Duration {
    let factor = 2u32.saturating_pow(attempt.saturating_sub(1));
    FIRST_DELAY.saturating_mul(factor).min(MAX_DELAY)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn delays_double_up_to_the_cap() {
        let delays: Vec<_> = (1..=7).map(delay_for).map(|d| d.as_secs()).collect();
        assert_eq!(delays, [1, 2, 4, 8, 16, 30, 30]);
    }

    #[test]
    fn gives_up_after_five_failures_in_the_window() {
        let start = Instant::now();
        let mut backoff = Backoff::default();
        for i in 1..MAX_FAILURES as u32 {
            assert_eq!(
                backoff.record_failure(start + Duration::from_secs(i as u64)),
                Decision::Retry { attempt: i, delay: delay_for(i) }
            );
        }
        assert_eq!(backoff.record_failure(start + Duration::from_secs(10)), Decision::GiveUp);
    }

    #[test]
    fn old_failures_fall_out_of_the_window() {
        let start = Instant::now();
        let mut backoff = Backoff::default();
        for i in 0..4 {
            backoff.record_failure(start + Duration::from_secs(i));
        }
        let later = start + WINDOW + Duration::from_secs(10);
        assert_eq!(backoff.record_failure(later), Decision::Retry { attempt: 1, delay: delay_for(1) });
    }
}
