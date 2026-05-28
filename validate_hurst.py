"""Validation harness for any Hurst estimator.

Run this against your LOCAL hurst function to confirm it behaves sanely
BEFORE trusting any regime classification built on it.

Usage:
    # Point this import at your real implementation:
    from strategy import hurst_rs
    # then: python validate_hurst.py

Expected results (R/S method on 200-bar windows):
    random walk     : H ~ 0.57 +/- 0.06   <-- note: NOT 0.50, R/S has upward bias
    trending        : H ~ 0.58 +/- 0.06   <-- indistinguishable from random walk!
    mean-reverting  : H ~ 0.38 +/- 0.04   <-- this is the only regime it detects well

KEY TAKEAWAY: if random-walk and trending both read ~0.57, the estimator
cannot reliably trigger a momentum regime (H>0.55) on genuine trends only --
it will also fire on pure noise. This is a property of R/S, not a bug, and
it's the central weakness of any momentum mode gated on this statistic.
"""
import numpy as np

# EDIT THIS IMPORT to point at the estimator you actually want to test:
try:
    from strategy import hurst_rs
except ImportError:
    from hurst_reference import hurst_rs


def gbm(n, mu=0.0, sigma=0.01):
    """Geometric Brownian motion -- a true random walk."""
    rets = np.random.normal(mu, sigma, n)
    return 100 * np.exp(np.cumsum(rets))


def trending(n, sigma=0.01):
    """Persistent / trending series."""
    rets = np.abs(np.random.normal(0.001, sigma, n))
    return 100 * np.exp(np.cumsum(rets))


def mean_reverting(n, sigma=0.01):
    """Anti-persistent series with strong pull to a level."""
    prices = [100.0]
    for _ in range(n):
        pull = (100 - prices[-1]) * 0.3
        prices.append(prices[-1] * np.exp(pull / 100 + np.random.normal(0, sigma)))
    return np.array(prices)


if __name__ == "__main__":
    np.random.seed(42)
    n_trials = 50
    window = 200

    print(f"Hurst validation ({n_trials} trials, {window}-bar windows)\n")
    for name, gen in [("random walk", gbm),
                      ("trending", trending),
                      ("mean-reverting", mean_reverting)]:
        hs = [hurst_rs(gen(window)) for _ in range(n_trials)]
        print(f"  {name:16s}: H = {np.mean(hs):.3f} +/- {np.std(hs):.3f}  "
              f"(range {min(hs):.2f}-{max(hs):.2f})")

    print("\nSanity checks:")
    rw = np.mean([hurst_rs(gbm(window)) for _ in range(n_trials)])
    mr = np.mean([hurst_rs(mean_reverting(window)) for _ in range(n_trials)])
    print(f"  mean-reverting H < random-walk H ? "
          f"{'PASS' if mr < rw else 'FAIL -- estimator may be broken'}")
    print(f"  mean-reverting H < 0.5 ? "
          f"{'PASS' if mr < 0.5 else 'FAIL -- estimator may be broken'}")
