"""REFERENCE IMPLEMENTATION — do not blindly overwrite your local code.

This is a known-validated Hurst exponent estimator (rescaled-range / R/S).
Use it to CHECK your local hurst_rs() against, not to replace it wholesale.

Validation behavior (verified): on 200-bar synthetic series, this returns
~0.57 for BOTH random-walk and trending series (R/S has a small-sample
upward bias), and ~0.38 for mean-reverting series. If your local
implementation disagrees materially, investigate before trusting any
regime classification built on top of it.
"""
import numpy as np


def hurst_rs(series: np.ndarray, min_chunk: int = 8, max_chunks: int = 8) -> float:
    """Estimate the Hurst exponent via rescaled-range (R/S) analysis.

    H > 0.5  -> persistent / trending
    H ~ 0.5  -> random walk
    H < 0.5  -> anti-persistent / mean-reverting

    NOISY on short windows. ~0.06 stdev on 200 bars. Treat as a weak,
    laggy signal, not a precise measurement.
    """
    n = len(series)
    if n < min_chunk * 2:
        return 0.5

    rets = np.diff(np.log(series))
    n = len(rets)
    if n < min_chunk * 2:
        return 0.5

    sizes = []
    size = min_chunk
    while size <= n // 2 and len(sizes) < max_chunks:
        sizes.append(size)
        size *= 2
    if len(sizes) < 2:
        return 0.5

    rs_values = []
    for w in sizes:
        n_chunks = n // w
        rs_chunk = []
        for i in range(n_chunks):
            chunk = rets[i * w:(i + 1) * w]
            mean = chunk.mean()
            dev = np.cumsum(chunk - mean)
            R = dev.max() - dev.min()
            S = chunk.std(ddof=0)
            if S > 0:
                rs_chunk.append(R / S)
        if rs_chunk:
            rs_values.append(np.mean(rs_chunk))

    if len(rs_values) < 2:
        return 0.5

    logs = np.log(sizes[:len(rs_values)])
    logrs = np.log(rs_values)
    slope = np.polyfit(logs, logrs, 1)[0]
    return float(slope)
