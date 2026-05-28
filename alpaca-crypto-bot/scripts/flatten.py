"""Emergency: close every open crypto position immediately.

Use when run_paper.py is stuck or you want to kill positions out-of-band.
"""
import os
import sys

# Make parent dir importable when running from scripts/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from broker import Broker


if __name__ == "__main__":
    b = Broker()
    print(f"Account equity: ${b.equity():.2f}  (paper={b.paper})")
    results = b.close_all()
    if not results:
        print("No open positions to close.")
    for r in results:
        print(f"Closed: {r}")
