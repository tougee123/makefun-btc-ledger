"""Exact local replica of the BTC Ledger market (kit RULES.txt / ledger.ts), for backtesting only.

Integer accounting throughout: pBTC amounts, 10^-12 asset quantities, floor divisions,
next-open fills, rejections, end liquidation, equity curve and score = floor(F * (1 - D)).
The bot under test is driven through the same line protocol the grader uses: one JSON
candle line in, one JSON decision line out, assets in ETH, SOL, RAY order per step.
"""
import gzip
import json
import os
import subprocess
import sys

PBTC = 10 ** 12
QTY = 10 ** 12
START = PBTC
STEP_MS = 900_000
UNIVERSE = ("ETH", "SOL", "RAY")
KIT = os.path.expanduser(
    "~/workspace/makefun/kits/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit"
)


def value(q, p):
    return q * p // QTY


def after_fee(x):
    return x * 9970 // 10000


def load_usd(series):
    path = os.path.join(KIT, "dataset", "candles", series + ".ndjson.gz")
    out = {}
    with gzip.open(path, "rt") as f:
        for line in f:
            c = json.loads(line)
            out[c["t"]] = c
    return out


def quoted(a, b):
    """BTC-quoted candle from USD candles a (asset) and b (BTC), ledger.ts btcQuotedCandle."""
    o = int(a["o"]) * PBTC // int(b["o"])
    c = int(a["c"]) * PBTC // int(b["c"])
    h = max(o, c, int(a["h"]) * PBTC // int(b["l"]))
    l = min(o, c, int(a["l"]) * PBTC // int(b["h"]))
    return {"t": a["t"], "o": o, "h": h, "l": l, "c": c}


def load_steps(step_range=None):
    """Steps of BTC-quoted candles: list of lists (universe order) of dicts with asset/t/o/h/l/c."""
    btc = load_usd("BTC")
    assets = {a: load_usd(a) for a in UNIVERSE}
    times = sorted(btc)
    steps = []
    for t in times:
        step = []
        for a in UNIVERSE:
            if t in assets[a]:
                cd = quoted(assets[a][t], btc[t])
                cd["asset"] = a
                step.append(cd)
        steps.append(step)
    if step_range is not None:
        lo, hi = step_range
        steps = steps[lo:hi]
    return steps


def line_of(cd):
    return json.dumps(
        {
            "asset": cd["asset"],
            "t": cd["t"],
            "open": str(cd["o"]),
            "high": str(cd["h"]),
            "low": str(cd["l"]),
            "close": str(cd["c"]),
            "volume": "0",
        },
        separators=(",", ":"),
    )


def parse_decision(text):
    try:
        x = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(x, dict):
        return None
    keys = sorted(x)
    if x.get("action") == "hold":
        return ("hold", None) if keys == ["action"] else None
    if x.get("action") not in ("buy", "sell") or keys != ["action", "pct"]:
        return None
    pct = x["pct"]
    if isinstance(pct, bool) or not isinstance(pct, (int, float)):
        return None
    if pct != int(pct) or not (20 <= pct <= 100):
        return None
    return (x["action"], int(pct))


class Engine:
    """Port of ledger.ts LedgerEngine: fills before the step's lines, then decisions, then curve."""

    def __init__(self, steps):
        self.steps = steps
        self.btc = START
        self.qty = {a: 0 for a in UNIVERSE}
        self.latest = {}
        self.pending = []  # dicts: asset, side, amount (buy spend / sell qty), step
        self.curve = [START]
        self.trades = 0
        self.fees = 0
        self.rejected = 0
        self.log = []

    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += value(q, self.latest[a])
        return e

    def run(self, decide):
        last = len(self.steps) - 1
        for k, step in enumerate(self.steps):
            self._fill(k, step)
            for cd in step:
                self.latest[cd["asset"]] = cd["c"]
                self._decide_one(k, cd, decide(k, cd), k == last)
            self.curve.append(self.equity())
        for p in self.pending:
            self._reject(last, p["asset"], "after_end")
        self.pending = []
        for a in UNIVERSE:
            q = self.qty[a]
            if q == 0:
                continue
            price = self.latest[a]
            gross = value(q, price)
            proceeds = after_fee(gross)
            self.btc += proceeds
            self.fees += gross - proceeds
            self.qty[a] = 0
            self.log.append({"step": last, "asset": a, "kind": "close", "price": price, "qty": q, "btc": proceeds})
        self.curve.append(self.btc)
        return self

    def _reject(self, k, asset, reason):
        self.rejected += 1
        self.log.append({"step": k, "asset": asset, "kind": "rejected", "reason": reason})

    def _decide_one(self, k, cd, text, is_last):
        d = parse_decision(text)
        if d is None:
            return self._reject(k, cd["asset"], "malformed")
        action, pct = d
        if action == "hold":
            self.log.append({"step": k, "asset": cd["asset"], "kind": "hold"})
            return
        if is_last:
            return self._reject(k, cd["asset"], "after_end")
        want = self.equity() * pct // 100
        if action == "buy":
            waiting = sum(p["amount"] for p in self.pending if p["side"] == "buy")
            if want > self.btc - waiting:
                return self._reject(k, cd["asset"], "insufficient_btc")
            self.pending.append({"asset": cd["asset"], "side": "buy", "amount": want, "step": k})
            return
        selling = sum(p["amount"] for p in self.pending if p["side"] == "sell" and p["asset"] == cd["asset"])
        left = self.qty[cd["asset"]] - selling
        if left <= 0:
            return self._reject(k, cd["asset"], "no_position")
        q = want * QTY // cd["c"]
        if q == 0:
            return self._reject(k, cd["asset"], "zero_qty")
        self.pending.append({"asset": cd["asset"], "side": "sell", "amount": min(q, left), "step": k})

    def _fill(self, k, step):
        opens = {cd["asset"]: cd["o"] for cd in step}
        for p in self.pending:
            open_ = opens.get(p["asset"])
            if open_ is None:
                self._reject(k, p["asset"], "no_candle")
                continue
            if p["side"] == "buy":
                q = after_fee(p["amount"]) * QTY // open_
                if q == 0:
                    self._reject(k, p["asset"], "zero_qty")
                    continue
                self.btc -= p["amount"]
                self.qty[p["asset"]] += q
                fee = p["amount"] - after_fee(p["amount"])
                self.fees += fee
                self.log.append({"step": k, "asset": p["asset"], "kind": "fill", "side": "buy",
                                 "price": open_, "qty": q, "btc": p["amount"], "fee": fee, "decided": p["step"]})
            else:
                gross = value(p["amount"], open_)
                proceeds = after_fee(gross)
                self.btc += proceeds
                self.qty[p["asset"]] -= p["amount"]
                self.fees += gross - proceeds
                self.log.append({"step": k, "asset": p["asset"], "kind": "fill", "side": "sell",
                                 "price": open_, "qty": p["amount"], "btc": proceeds,
                                 "fee": gross - proceeds, "decided": p["step"]})
            self.trades += 1
        self.pending = []


def score_of(curve, trades):
    peak = curve[0]
    num, den = 1, 1
    for e in curve:
        if e > peak:
            peak = e
        if e * den < num * peak:
            num, den = e, peak
    final = curve[-1]
    return {
        "final": final,
        "score": final * num // den,
        "drawdown_ppm": (den - num) * 1_000_000 // den,
        "trades": trades,
    }


def run_bot_object(bot, steps):
    """Drive a bot object with decide(asset, t, o, h, l, c) -> decision dict through the engine."""
    def decide(k, cd):
        d = bot.decide(cd["asset"], cd["t"], cd["o"], cd["h"], cd["l"], cd["c"])
        return json.dumps(d, separators=(",", ":"))

    eng = Engine(steps).run(decide)
    return eng, score_of(eng.curve, eng.trades)


def run_subprocess(argv, steps):
    """Feed every candle line to a bot process; return (decisions, engine, score)."""
    lines = [line_of(cd) for step in steps for cd in step]
    proc = subprocess.run(
        argv, input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=120
    )
    if proc.returncode != 0:
        raise RuntimeError(f"bot exited {proc.returncode}: {proc.stderr[:500]}")
    decisions = proc.stdout.splitlines()
    if len(decisions) != len(lines):
        raise RuntimeError(f"bot answered {len(decisions)} lines for {len(lines)} candles")
    it = iter(decisions)
    eng = Engine(steps).run(lambda k, cd: next(it))
    return decisions, eng, score_of(eng.curve, eng.trades)


def fmt(score):
    return (
        f"F={score['final'] / PBTC:.6f} BTC  D={score['drawdown_ppm'] / 10000:.2f}%  "
        f"score={score['score'] / PBTC:.6f}  trades={score['trades']}"
    )


if __name__ == "__main__":
    steps = load_steps()
    print(f"steps={len(steps)} lines={sum(len(s) for s in steps)}")
    # Hold baseline: never trades.
    eng, sc = run_bot_object(type("H", (), {"decide": lambda s, *a: {"action": "hold"}})(), steps)
    print("hold            ", fmt(sc), f"rejected={eng.rejected}")
    # Momentum baseline bot (kit), run as a subprocess exactly as the grader would.
    base = os.path.join(KIT, "baselines", "momentum-python", "main.py")
    _, eng, sc = run_subprocess([sys.executable, "-P", "-s", base], steps)
    print("momentum-python ", fmt(sc), f"rejected={eng.rejected} fees={eng.fees / PBTC:.6f}")
    fills = [e for e in eng.log if e["kind"] == "fill"][:3]
    for e in fills:
        print("  fill", e)
