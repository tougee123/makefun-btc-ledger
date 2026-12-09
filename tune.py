"""Backtest + parameter robustness sweep for the BTC Ledger bot (development tool, not graded)."""
import itertools
import sys

import main as botmod
from sim import fmt, load_steps, run_bot_object, run_subprocess

STEPS = load_steps()
H1 = load_steps((0, 144))
H2 = load_steps((144, 288))


def run(params, steps, total):
    p = dict(params)
    p["total_steps"] = total
    eng, sc = run_bot_object(botmod.Bot(p), steps)
    return eng, sc


def show(label, params):
    print(label)
    for name, steps, total in (("full", STEPS, 288), ("H1  ", H1, 144), ("H2  ", H2, 144)):
        eng, sc = run(params, steps, total)
        print(f"  {name} {fmt(sc)} rejected={eng.rejected} fees={eng.fees / 1e12:.6f}")
    eng, _ = run(params, STEPS, 288)
    for e in eng.log:
        if e["kind"] == "fill":
            print(f"    step {e['step']:3d} {e['side']:4s} {e['asset']} px={e['price'] / 1e12:.6f} fee={e['fee'] / 1e12:.6f}")


if __name__ == "__main__":
    show("defaults", {})
    if len(sys.argv) > 1 and sys.argv[1] == "sweep":
        grid = {
            "max_positions": [1, 2],
            "ema_fast": [6, 8],
            "size_base": [20, 30],
            "stop": [0.016, 0.024],
            "roc32_min": [0.006, 0.01],
        }
        keys = list(grid)
        rows = []
        for combo in itertools.product(*(grid[k] for k in keys)):
            params = dict(zip(keys, combo))
            _, s_full = run(params, STEPS, 288)
            _, s_h1 = run(params, H1, 144)
            _, s_h2 = run(params, H2, 144)
            worst = min(s_h1["score"], s_h2["score"]) / 1e12
            rows.append((worst, s_full["score"] / 1e12, s_h1["score"] / 1e12, s_h2["score"] / 1e12,
                         s_full["trades"], params))
        rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
        print("\nranked by worst-half score (robustness first):")
        for worst, full, h1, h2, trades, params in rows[:15]:
            print(f"  worst={worst:.4f} full={full:.4f} H1={h1:.4f} H2={h2:.4f} trades={trades} {params}")
        print("  ...")
        for worst, full, h1, h2, trades, params in rows[-5:]:
            print(f"  worst={worst:.4f} full={full:.4f} H1={h1:.4f} H2={h2:.4f} trades={trades} {params}")
