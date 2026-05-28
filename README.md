This repository records a systematic attempt to find edge in price-derived
signals for automated crypto trading on a $100 Alpaca paper account. Four
strategy archetypes were tested — RSI mean-reversion, dual-EMA trend-following,
and two variants of a Hurst exponent regime-switching strategy — with proper
in-sample/out-of-sample discipline and two independent null tests (random-entry
baseline, block-bootstrap shuffle test); none passed. The reusable deliverable
is the validation framework; the honest finding is that hourly OHLC technical
signals on long-only crypto show no measurable edge net of fees at retail scale.

# Alpaca Crypto Paper-Trading: An Investigation Log

## Overview

This project set out to test whether a $100 paper-trading account could
extract statistically meaningful edge from automated crypto trading on Alpaca
Markets, using price-derived technical signals at hourly resolution. After
testing four strategy archetypes — RSI mean-reversion, dual-EMA trend
following, and two variants of a regime-switching Hurst exponent strategy
(R/S and DFA estimators) — with proper in-sample/out-of-sample discipline
and two independent null tests per strategy, the finding is:

**Price-derived technical signals on hourly, single-asset, long-only BTC/USD
and ETH/USD show no edge separable from random chance, net of Alpaca's 0.25%
taker fee.**

No strategy passed both null tests out-of-sample. The methodology is
described in full below so the conclusion can be evaluated, not just asserted.

---

## Methodology

The validation framework has three components. Each is independent; a
strategy must clear all three to count as evidence of edge.

### In-sample / out-of-sample split

Parameters were tuned exclusively on 2024 full-year hourly bar data
(BTC/USD and ETH/USD, ~8,760 bars each). After locking parameters, each
strategy was run **once** on the out-of-sample period (2025-01-01 to
2026-05-27, ~12,260 bars). No parameters were adjusted after seeing
out-of-sample results. The IS period (2024) was a strong bull year for
both assets; the OOS period (2025–2026) was broadly a bear/sideways market
(BTC/USD −19.34% buy-and-hold, ETH/USD −38.04% buy-and-hold).

### Random-entry baseline

A strategy that appears to beat the market may simply be expressing the
market's direction through its timing of entry and exit. To control for
this, a random-entry simulation runs the same number of trades and average
holding period as the actual strategy, but with entry times chosen uniformly
at random. This is repeated across 100 random seeds and the mean return is
reported. A strategy that cannot beat random entry is indistinguishable from
luck at the trade-selection level.

### Block-bootstrap shuffle test

Even beating random entry could occur by chance if the market has momentum
that any trend-following rule captures. The block-bootstrap test destroys
serial memory while preserving local volatility clustering: the bar sequence
is divided into non-overlapping 48-bar blocks (≈2 calendar days of hourly
data), the block order is randomly permuted, and a synthetic price series is
reconstructed. The strategy is run on each of 200 such permutations,
producing a null distribution of strategy returns under "no serial memory."
The real strategy must land above the 95th percentile of this null
distribution to pass. A result below the 95th percentile means the strategy
cannot be distinguished from a rule that fits the local volatility structure
but contains no predictive content about future price direction.

**Pass rule: beats random-entry AND top-5% of block-shuffle distribution,
out-of-sample. Both conditions must hold. No strategy tested here met this
bar.**

---

## Strategies Tested

### 1. RSI Mean-Reversion

**Hypothesis:** Crypto prices exhibit short-term mean-reversion; an RSI(14)
below 30 signals an oversold condition that reverts within a few bars.

**Parameters:** RSI period 14, oversold entry threshold 30, overbought exit
threshold 70, stop-loss 2%, take-profit 3%. Tested on 15-minute bars (the
original default timeframe, before it was changed to 60-minute for
subsequent strategies).

**Result:** The strategy generated approximately 240 round trips per
180-day window (source: conversation log; trades.db was not persisted from
these runs). At 20% position size, each round trip costs approximately 0.5%
of equity: two fills × 0.25% taker fee × 20% position = 0.10% of equity =
$0.10 per round trip on a $100 account. At 240 round trips that is
approximately $24 in fees — roughly 24% of starting equity per 180-day
window — before any market return is considered. Returns were within 1σ of
the random-entry baseline across all four test windows (BTC and ETH, two
time periods each).

**Why it failed:** Fee drag is the dominant force at this account size and
trade frequency. A strategy must gross more than 24% per half-year simply
to break even on fees. At 15-minute bars with RSI-triggered entries, no
signal extracted from closing prices has a plausible path to that hurdle.

---

### 2. TrendFollowDualEMA

**Hypothesis:** An hourly dual-EMA crossover (fast crosses above slow) with
an ATR-based trailing stop reduces trade frequency enough to escape fee
bleed while capturing multi-day trends.

**Parameters (locked from 2024 grid search):** fast EMA 15, slow EMA 100,
ATR period 14, ATR multiplier 3.0, minimum hold 0 bars. Bar timeframe
changed to 60-minute.

**In-sample (2024):** Best grid score +0.51% average return on BTC/USD
against a buy-and-hold return of approximately +117% (source: conversation
log; no persisted output file). The strategy underperformed buy-and-hold
by a wide margin even in-sample.

**Out-of-sample:** −16.75 percentage-point IS→OOS gap (source: conversation
log). Approximately 40 round trips with roughly 4% total fees. Returns were
indistinguishable from the random-entry baseline across all four test
windows.

**Why it failed:** Reducing trade frequency solved the fee problem but
revealed a signal problem. A +117% bull year is the ideal environment for
trend-following and the strategy showed no edge even in-sample. The large
IS→OOS gap is consistent with overfitting to the 2024 bull-market return
distribution rather than genuine edge.

---

### 3. RegimeSwitchingFractal (R/S Hurst estimator)

**Hypothesis:** The Hurst exponent detects whether price is in a trending
(persistent, H > threshold) or mean-reverting (anti-persistent, H < threshold)
regime. Entering long-only on trending breakouts and exiting when trend memory
exhausts should produce positive-expectation trades.

**Parameters (locked from 2024 grid search):** lookback 150, h_upper 0.60,
h_lower 0.40, boundary_std 2.5, h_exit 0.50. Average in-sample return:
+7.50% (BTC +3.00%, ETH +12.00%).

**Out-of-sample (2025-01-01 to 2026-05-27):**

| Metric | BTC/USD | ETH/USD |
|---|---|---|
| Strategy return | −1.24% | −3.10% |
| Buy-and-hold | −19.34% | −38.04% |
| Round trips | 17 | 21 |
| Win rate | 35.3% | 23.8% |
| Random-entry mean | −2.15% | −3.10% |
| Beats random? | Yes (+0.91 pp) | No (tied) |
| Shuffle p95 | −0.22% | +6.31% |
| Shuffle percentile | **89.0th** | **47.5th** |
| Pass? | **No** | **No** |

**Regime diagnostics (OOS period):**

| | BTC/USD | ETH/USD |
|---|---|---|
| Mode A bars (H > 0.60) | 38.3% | 45.6% |
| Dead zone (0.40–0.60) | 61.2% | 53.9% |
| Mode B bars (H < 0.40) | 0.5% | 0.5% |
| Regime flips | 1,297 | 1,376 |
| Avg regime run | 9.3 h | 8.8 h |

**IS→OOS gap:** BTC −4.24 pp; ETH −15.10 pp.

**Why it failed:** Two structural problems. First, R/S on 150-bar windows
has a small-sample upward bias: random walks read ~0.572 (not 0.5), and
a positive-drift random walk reads ~0.581 — indistinguishable within 1σ.
The h_upper threshold of 0.60 sits only 0.5σ above the random-walk mean,
so the "trending" classifier fires as frequently on pure noise as on
genuine trending prices, producing a regime flip every 9 hours on average.
Second, Mode B (mean-reverting entry) is disabled because Alpaca is
long-only spot; only 0.5% of bars qualified as mean-reverting, so half
the strategy's logic was structurally inert. The BTC shuffle percentile of
89.0th was the closest any of the four strategy-symbol tests came to the
95th threshold, but with four independent tests, reaching the 89th once is
consistent with no edge — the expected maximum of four draws from a uniform
distribution is the 80th percentile. It is not evidence of signal.

---

### 4. RegimeSwitchingFractal (DFA Hurst estimator)

**Hypothesis:** If R/S regime detection is too noisy, DFA (Detrended
Fluctuation Analysis) — which has no upward bias and cleaner separation
on genuinely persistent series — may produce more stable regime
classifications and expose the strategy's edge.

**Hurst estimator validation (50 trials, 200-bar windows, identical
generators for both estimators):**

| Series | DFA mean ± std | R/S mean ± std |
|---|---|---|
| Random walk (GBM, zero drift) | 0.483 ± 0.076 | 0.572 ± 0.059 |
| Positive-drift random walk | 0.487 ± 0.068 | 0.581 ± 0.062 |
| Mean-reverting | 0.247 ± 0.047 | 0.379 ± 0.042 |

Cohen's d for positive-drift vs zero-drift random walk: DFA 0.06, R/S 0.16.
Both estimators correctly read the two series as nearly identical, because
the "trending" generator uses i.i.d. positive-drift returns with no serial
autocorrelation — it tests drift detection, not persistence detection. The
Hurst exponent measures persistence (autocorrelation in returns), not
directional drift; a GBM with positive mu has the same Hurst signature as
a GBM with zero mu. A genuinely autocorrelated series — one where each
return is correlated with the previous, as in a persistent fractional
Brownian motion — would produce clearly elevated H values in both
estimators. The failure of the live strategies reflects live-market
evidence (shuffle test, regime diagnostics, long-only structural mismatch),
not a fundamental blindness of these estimators to persistent trends.

DFA is unbiased (0.483 ≈ 0.5 for random walk vs R/S's 0.572), enabling
relative thresholds tied to the true baseline. Mean-reversion detection
is strong for both: DFA Cohen's d = 3.2, R/S = 3.5.

**Relative thresholds used in tuning and OOS testing:** h_upper = 0.596,
h_lower = 0.317, h_exit = 0.503. These were derived from a separate
DFA validation run (μ = 0.503, σ = 0.093) that used explicitly
autocorrelated generators. The canonical validate_hurst.py generators
give DFA μ = 0.483, σ = 0.076, which would yield h_upper = 0.559,
h_lower = 0.331 — slightly different thresholds. All OOS results reported
in this document used the 0.596/0.317/0.503 thresholds. The conclusion is
robust to this difference: the DFA strategy failed the shuffle test by a
wide margin (BTC 76.5th percentile vs 95th required), so the small gap
between the two threshold sets does not affect the verdict.

**Parameters (locked from 2024 grid search):** lookback 200, boundary_std
2.5. Average in-sample return: +1.80% (BTC +1.27%, ETH +2.33%).

**Out-of-sample (2025-01-01 to 2026-05-27):**

| Metric | BTC/USD | ETH/USD |
|---|---|---|
| Strategy return | −0.20% | −1.87% |
| Buy-and-hold | −19.34% | −38.04% |
| Round trips | 4 | 9 |
| Win rate | 50.0% | 22.2% |
| Random-entry mean | −0.60% | −1.07% |
| Beats random? | Yes (+0.40 pp) | No |
| Shuffle p95 | +1.08% | +5.12% |
| Shuffle percentile | **76.5th** | **32.5th** |
| Pass? | **No** | **No** |

**Regime diagnostics (OOS period, DFA):**

| | BTC/USD | ETH/USD |
|---|---|---|
| Mode A bars (H > 0.596) | 12.2% | 17.7% |
| Dead zone (0.317–0.596) | 86.1% | 81.6% |
| Mode B bars (H < 0.317) | 1.7% | 0.6% |
| Regime flips | 805 | 915 |
| Avg regime run | 15.0 h | 13.2 h |

**Why it failed:** DFA produced meaningfully more stable regimes — 38%
fewer flips, 60% longer average runs — and Mode B came alive at 1.7% of
BTC bars (vs 0.5% under R/S). Despite this, the OOS shuffle percentile
fell relative to R/S on both symbols (BTC 89th → 76.5th; ETH 47.5th →
32.5th). A better estimator produced worse results. This isolates estimator
quality as a variable and shows it was not the binding constraint. The OOS
period (2025–2026) was structurally adverse for long-only trend-following:
the shuffle null distribution has a negative mean (−1.1% BTC, −0.6% ETH),
meaning any trend-following rule tends to lose money in an environment
with no sustained upward trends. A long-only Hurst strategy detecting
"persistent" price movement during a persistent downtrend correctly
identifies the regime but cannot profit from it without short exposure.
Mode B's revived 1.7% only affects exits — Mode B entry is disabled by
the long-only constraint.

---

## Key Findings

**Fees dominate at $100 scale.** At 20% position size and 0.25% taker fees,
a round trip costs 0.10% of equity — $0.10 on a $100 account. The RSI
strategy's ~240 round trips per 180-day window consumed roughly $24 in
fees before any market return. A strategy trading multiple times daily
must gross more than 24% per half-year simply to break even on execution
costs.

**Better measurement of a non-predictive signal yields better measurement
of nothing.** Replacing R/S with DFA produced statistically cleaner regime
detection: verified on synthetic data, confirmed by reduced flip rates and
longer runs in live OOS data. The strategy still failed, and failed more
decisively. The DFA experiment is the cleanest result in the set: it
isolates estimator quality as a single variable and holds everything else
fixed. The outcome getting worse when the estimator improves rules out
"noisy signal" as the explanation for failure.

**Long-only momentum in a downtrend is structurally broken.** A high Hurst
exponent in the OOS period correctly identifies that prices are trending —
trending down. A long-only strategy has no mechanism to profit from this.
The R/S strategy's shuffle p95 of −0.22% on BTC is informative: even in
the 95th-percentile random permutation, a trend-following rule on BTC in
this period loses money. Better signal quality cannot rescue a strategy
whose structural assumption (prices trend upward) is violated by the
environment.

**The shuffle test controls for market environment.** "It was a tough year"
is a common excuse that the shuffle test directly answers. By permuting the
bar sequence, the test asks: given this environment's return distribution,
does the strategy extract disproportionate value compared to any ordering
of the same returns? Both Hurst strategies failed this test — they did not
extract value from the return distribution they faced. The failure is not
bad luck; it is indistinguishability from random permutation.

**The IS→OOS gaps are large and consistent with overfitting.** TrendFollowDualEMA:
−16.75 pp. RegimeSwitchingFractal (R/S) on ETH: −15.10 pp. A strategy
with genuine edge on 2024 data would not disappear so completely under a
different regime. These gaps indicate the strategies learned the specific
character of a 2024 bull market, not a durable statistical regularity.

**Capital scale was not the binding constraint.** The $100 account size did
not cause these failures. The shuffle test is scale-free: it compares the
strategy against scrambled versions of the same return sequence, and that
comparison is identical at any account size. The three strategies that failed
it — dual-EMA and both Hurst variants — had no signal edge that additional
capital could create. Fees are charged as a percentage of trade value, so fee
drag is also scale-invariant: a larger account running the RSI strategy would
still lose ~24% of equity to fees per 180-day window. Capital scales the
dollar amounts; it does not scale the edge. The one path where budget could
matter — accessing lower fee tiers or maker-rebate venues — only helps a
strategy that already has positive expectation underneath its execution costs,
which none of these demonstrated. The $100 constraint made the fee problem
visible sooner; it did not create it.

---

## What Would Be Required for Edge (and Why It Was Not Pursued Here)

The inefficiencies where edge plausibly exists each require something outside
the scope of this project:

**Order-flow and liquidation cascade data.** Crypto has documented
predictability in the hours around large forced liquidations. This requires
tick-level or order-book data, not OHLC bars from a public REST API.

**Funding-rate basis trades.** Perpetual futures consistently trade at a
premium to spot; collecting the funding rate while delta-neutral is a real
yield source. It requires a leveraged derivatives venue (contradicting the
"safe $100 paper account" goal) and produces bond-like returns (5–15%
annualized in normal conditions), not daily percentage gains.

**Maker-rebate market-making.** Posting limit orders and capturing the
maker rebate on tight bid-ask spreads can accumulate positive expectation
at scale. It requires fast infrastructure, inventory management, and
meaningful capital to produce any absolute return on a $100 account.

The combination of constraints in this project — long-only spot, $100
account, hourly OHLC bars, no leverage, taker fees — describes a setting
where the accessible edge sources are not present. "Safe + $100 + high
Sharpe + daily percentage gains" is not a combination the evidence supports.

---

## Project Structure

| File | Purpose |
|---|---|
| `config.py` | All tunables: symbols, risk limits, fees, timing |
| `broker.py` | Alpaca SDK wrapper: account, bars, orders |
| `strategy.py` | Base class + RSI, TrendFollowDualEMA, RegimeSwitchingFractal (R/S and DFA) |
| `risk.py` | Position sizing, daily loss halt, kill switch |
| `logger.py` | SQLite trade/event/equity log |
| `backtest.py` | Historical replay: fees + slippage + random baseline + block-shuffle test |
| `run_paper.py` | Live paper-trading loop |
| `scripts/flatten.py` | Emergency close-all |

The infrastructure is the deliverable. The backtest harness, block-bootstrap
shuffle test, IS/OOS split discipline, and random-entry baseline are all
reusable for any new strategy hypothesis. The strategies were falsified; the
framework is sound.

---

## Setup

1. **Get paper API keys.** Sign up at <https://alpaca.markets>, then go to
   the Paper Trading dashboard and generate keys. Paper keys are separate
   from live keys.

2. **Install dependencies:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Configure credentials:**
   ```bash
   cp .env.example .env
   # Edit .env with your PAPER keys. Leave ALPACA_PAPER=true.
   ```

---

## How to Reproduce

**Run a backtest:**
```bash
python backtest.py BTC/USD 2025-01-01 2026-05-27
```

**Re-run the in-sample grid search (DualEMA):**
```bash
python tune.py
```

**Validate the Hurst estimators on synthetic data:**
```bash
python validate_hurst.py
```

**Run the block-shuffle test programmatically (DFA variant, OOS period):**
```python
from backtest import fetch_bars, block_shuffle_test
from strategy import RegimeSwitchingFractal
from config import CONFIG
from datetime import datetime

bars = fetch_bars("BTC/USD", datetime(2025, 1, 1), datetime(2026, 5, 27),
                  CONFIG.bar_timeframe_minutes)
strategy = RegimeSwitchingFractal(
    lookback=200, h_upper=0.596, h_lower=0.317,
    h_exit=0.503, boundary_std=2.5, use_dfa=True
)
result = block_shuffle_test(bars, strategy, n_shuffles=200, block_size=48, seed=42)
print(result)
# BTC: shuffle percentile 76.5th (strategy return −0.20%)
```

**Inspect live-trading logs (if running paper mode):**
```bash
sqlite3 trades.db
sqlite3 trades.db "SELECT * FROM trades ORDER BY ts DESC LIMIT 20;"
sqlite3 trades.db "SELECT * FROM events WHERE kind='halt' OR kind='error';"
sqlite3 trades.db "SELECT ts, equity FROM equity_snapshots ORDER BY ts;"
```

---

## Safety Notes

All testing was and should remain in paper mode. The `.env` file must have
`ALPACA_PAPER=true`. The live-trading flag exists in the codebase but has
no guardrails beyond a startup warning — do not flip it.

**Emergency stop:**
```bash
touch KILL              # clean halt on next loop tick + flatten positions
python scripts/flatten.py   # close all positions immediately
```

Test both before relying on them.
