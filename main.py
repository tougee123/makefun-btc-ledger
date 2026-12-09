"""BTC Ledger bot: drawdown-first momentum on ETH, SOL, RAY quoted in BTC.

Score is final BTC times (1 - worst drawdown), so this bot protects the equity
curve first and trades second: it holds BTC by default, takes one position at a
time in the strongest trending asset, sizes small, and exits fast. It keeps an
exact integer ledger of its own paper account (BTC balance, quantities, pending
fills) mirroring the market rules, so it never depends on an order the replay
would reject. Standard library only, deterministic, no network.
"""
import json
import math
import sys

STEP_MS = 900_000
QTY = 10 ** 12
START = 10 ** 12
HOLD = {"action": "hold"}

DEFAULTS = {
    "total_steps": 288,
    "ema_fast": 8,
    "ema_slow": 32,
    "roc_span": 16,
    "roc_min": 0.012,
    "roc_strong": 0.016,
    "size_base": 20,
    "size_strong": 50,
    "size_very": 50,
    "vol_size_cap": 0.004,
    "vol_cap_size": 30,
    "max_positions": 2,
    "exposure_cap": 85,
    "roc32_min": 0.014,
    "roc32_very": 0.025,
    "breadth_min": 2,
    "slope_min": 0.0015,
    "loss_streak_pause": 24,
    "dd_pause": 0.02,
    "dd_pause_steps": 48,
    "lock_arm": 0.06,
    "lock_keep": 0.6,
    "stop": 0.016,
    "trail": 0.025,
    "trail_arm": 0.06,
    "time_stop": 128,
    "entry_mode": "trend",
    "dd_kill": 0.015,
    "warmup": 40,
    "cooldown": 8,
    "max_entries": 16,
    "vol_max": 0.008,
    "no_entry_last": 14,
    "fallback_from_end": 48,
    "force_exit_from_end": 3,
    "fb_stop": 0.006,
    "fb_trail": 0.005,
    "fb_time_stop": 16,
}


def after_fee(x):
    return x * 9970 // 10000


def value(q, p):
    return q * p // QTY


class AssetState:
    __slots__ = ("closes", "ema_f", "ema_s", "ema_s_hist", "latest", "qty", "pending", "entry_price",
                 "entry_step", "peak_close", "fallback", "below_slow")

    def __init__(self):
        self.closes = []
        self.ema_f = None
        self.ema_s = None
        self.ema_s_hist = []
        self.latest = None
        self.qty = 0
        self.pending = None  # (side, amount, decided_t)
        self.entry_price = None
        self.entry_step = None
        self.peak_close = None
        self.fallback = False
        self.below_slow = 0


class Bot:
    def __init__(self, params=None):
        p = dict(DEFAULTS)
        if params:
            p.update(params)
        self.p = p
        self.kf = 2.0 / (p["ema_fast"] + 1)
        self.ks = 2.0 / (p["ema_slow"] + 1)
        self.assets = {}
        self.btc = START
        self.first_t = None
        self.cur_t = None
        self.step = -1
        self.peak_equity = START
        self.trades = 0
        self.entries = 0
        self.cooldown_until = -1
        self.pause_until = -1
        self.loss_streak = 0
        self.holding = None  # asset name with an open position

    # -- ledger -------------------------------------------------------------
    def equity(self):
        e = self.btc
        for st in self.assets.values():
            if st.qty > 0 and st.latest is not None:
                e += value(st.qty, st.latest)
        return e

    def _resolve_pending(self, st, t, open_):
        """Apply or drop this asset's pending order now that its candle for step t is known."""
        if st.pending is None:
            return
        side, amount, decided_t = st.pending
        st.pending = None
        if t != decided_t + STEP_MS:
            return  # no candle at the next step: rejected, nothing changed
        if side == "buy":
            q = after_fee(amount) * QTY // open_
            if q == 0:
                return
            self.btc -= amount
            st.qty += q
            st.entry_price = open_
            st.entry_step = self.step
            st.peak_close = open_
            self.holding = self._asset_name(st)
            self.trades += 1
        else:
            proceeds = after_fee(value(amount, open_))
            self.btc += proceeds
            st.qty -= amount
            self.trades += 1
            if st.qty == 0:
                st.entry_price = None
                st.entry_step = None
                st.peak_close = None
                st.fallback = False
                self.holding = None
                self.cooldown_until = self.step + self.p["cooldown"]

    def _asset_name(self, st):
        for name, s in self.assets.items():
            if s is st:
                return name
        return None

    # -- signals ------------------------------------------------------------
    def _roc(self, st, span):
        if len(st.closes) <= span:
            return None
        return st.closes[-1] / st.closes[-1 - span] - 1.0

    def _vol(self, st, span=32):
        cs = st.closes[-(span + 1):]
        if len(cs) < 8:
            return None
        rets = [math.log(cs[i] / cs[i - 1]) for i in range(1, len(cs))]
        m = sum(rets) / len(rets)
        return math.sqrt(sum((r - m) ** 2 for r in rets) / len(rets))

    def _strongest(self):
        """Rank by volatility-adjusted momentum so a noisy asset does not win on raw ROC alone."""
        best, best_score = None, None
        for name, st in self.assets.items():
            r = self._roc(st, self.p["roc_span"])
            if r is None:
                continue
            vol = self._vol(st)
            score = r / vol if vol else r
            if best_score is None or score > best_score:
                best, best_score = name, score
        return best, best_score

    # -- decision -----------------------------------------------------------
    def decide(self, asset, t, open_, high, low, close):
        if self.first_t is None:
            self.first_t = t
        if t != self.cur_t:
            self.cur_t = t
            self.step = (t - self.first_t) // STEP_MS
        st = self.assets.get(asset)
        if st is None:
            st = self.assets[asset] = AssetState()
        self._resolve_pending(st, t, open_)
        st.latest = close
        c = close / QTY
        st.closes.append(c)
        if len(st.closes) > 400:
            del st.closes[:-400]
        st.ema_f = c if st.ema_f is None else st.ema_f + self.kf * (c - st.ema_f)
        st.ema_s = c if st.ema_s is None else st.ema_s + self.ks * (c - st.ema_s)
        st.ema_s_hist.append(st.ema_s)
        if len(st.ema_s_hist) > 200:
            del st.ema_s_hist[:-200]
        if st.qty > 0 and (st.peak_close is None or close > st.peak_close):
            st.peak_close = close

        e = self.equity()
        if e > self.peak_equity:
            self.peak_equity = e
        dd = 1.0 - e / self.peak_equity if self.peak_equity > 0 else 0.0
        if dd >= self.p["dd_kill"] and self.step + self.p["dd_pause_steps"] > self.pause_until:
            self.pause_until = self.step + self.p["dd_pause_steps"]

        total = self.p["total_steps"]
        # Force-exit near the end so the final liquidation is on our terms.
        if st.qty > 0 and self.step >= total - self.p["force_exit_from_end"]:
            return self._sell(st, asset, t, 100)
        if st.qty > 0:
            return self._exit_check(st, asset, t, c, dd)
        if st.pending is not None:
            return HOLD
        open_positions = sum(1 for s in self.assets.values() if s.qty > 0 or (s.pending and s.pending[0] == "buy"))
        if open_positions >= self.p["max_positions"]:
            return HOLD
        return self._entry_check(st, asset, t, c)

    def _sell(self, st, asset, t, pct):
        if st.qty <= 0 or st.pending is not None:
            return HOLD
        e = self.equity()
        want = e * pct // 100
        q = want * QTY // st.latest
        if q == 0:
            q = st.qty
        st.pending = ("sell", min(q, st.qty), t)
        return {"action": "sell", "pct": pct}

    def _exit_check(self, st, asset, t, c, dd):
        if st.pending is not None:
            return HOLD
        p = self.p
        stop = p["fb_stop"] if st.fallback else p["stop"]
        trail = p["fb_trail"] if st.fallback else p["trail"]
        time_stop = p["fb_time_stop"] if st.fallback else p["time_stop"]
        ret = c * QTY / st.entry_price - 1.0
        peak_ret = st.peak_close / st.entry_price - 1.0
        held = self.step - st.entry_step
        roc4 = self._roc(st, 4)
        st.below_slow = st.below_slow + 1 if c < st.ema_s * 0.997 else 0
        trend_break = held >= 2 and (st.ema_f < st.ema_s or st.below_slow >= 3)
        if (
            ret <= -stop
            or (peak_ret >= p["trail_arm"] and peak_ret - ret >= trail)
            or (peak_ret >= p["lock_arm"] and ret <= peak_ret * p["lock_keep"])
            or trend_break
            or (held >= time_stop and ret < 0.005)
            or (dd >= p["dd_kill"] and ret < 0)
        ):
            self.loss_streak = self.loss_streak + 1 if ret < 0 else 0
            if self.loss_streak >= 2:
                self.cooldown_until = max(self.cooldown_until, self.step + p["loss_streak_pause"])
                self.loss_streak = 0
            return self._sell(st, asset, t, 100)
        return HOLD

    def _entry_check(self, st, asset, t, c):
        p = self.p
        total = p["total_steps"]
        if self.step < p["warmup"] or self.step >= total - p["no_entry_last"]:
            return HOLD
        if self.step < self.cooldown_until or self.entries >= p["max_entries"]:
            return HOLD
        if self.step < self.pause_until and not (self.trades == 0 and self.step >= total - p["fallback_from_end"]):
            return HOLD
        if st.ema_f is None or st.ema_s is None:
            return HOLD
        roc = self._roc(st, p["roc_span"])
        if roc is None:
            return HOLD
        strongest, _ = self._strongest()
        fallback = self.trades == 0 and self.step >= total - p["fallback_from_end"]
        roc32 = self._roc(st, 32)
        breadth = sum(
            1 for s in self.assets.values()
            if s.ema_f is not None and s.ema_s is not None and s.ema_f > s.ema_s
            and (self._roc(s, p["roc_span"]) or 0) > 0
        )
        if not fallback:
            vol = self._vol(st)
            if p["entry_mode"] == "breakout":
                recent_high = max(st.closes[-16:])
                setup = c >= recent_high * 0.999
            else:
                roc4 = self._roc(st, 4)
                setup = c > st.ema_f and roc4 is not None and roc4 > 0
            slope = None
            if len(st.ema_s_hist) > 32:
                slope = st.ema_s / st.ema_s_hist[-33] - 1.0
            if not (
                st.ema_f > st.ema_s * 1.0008
                and c > st.ema_s * 1.001
                and roc >= p["roc_min"]
                and (roc32 is None or roc32 >= p["roc32_min"])
                and (slope is None or slope >= p["slope_min"])
                and breadth >= p["breadth_min"]
                and setup
                and (vol is None or vol <= p["vol_max"])
            ):
                return HOLD
        else:
            # Eligibility fallback: take the best available setup late in the window.
            if asset != strongest:
                return HOLD
            desperate = self.step >= total - 20
            if not desperate and not (roc > -0.003 and c > st.ema_s * 0.995):
                return HOLD
        if fallback:
            size = p["size_base"]
        elif roc32 is not None and roc32 >= p["roc32_very"]:
            size = p["size_very"]
        elif roc >= p["roc_strong"]:
            size = p["size_strong"]
        else:
            size = p["size_base"]
        vol_now = self._vol(st)
        if vol_now is not None and vol_now > p["vol_size_cap"]:
            size = min(size, p["vol_cap_size"])
        e = self.equity()
        spend = e * size // 100
        waiting = sum(s.pending[1] for s in self.assets.values() if s.pending and s.pending[0] == "buy")
        exposure = sum(value(s.qty, s.latest) for s in self.assets.values() if s.qty > 0 and s.latest)
        if e > 0 and (exposure + waiting + spend) * 100 > e * p["exposure_cap"]:
            return HOLD
        if spend > self.btc - waiting or spend <= 0:
            return HOLD
        st.pending = ("buy", spend, t)
        st.fallback = fallback
        self.entries += 1
        return {"action": "buy", "pct": size}


def parse_line(line):
    try:
        c = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(c, dict):
        return None
    asset, t = c.get("asset"), c.get("t")
    if not isinstance(asset, str) or type(t) is not int:
        return None
    prices = []
    for key in ("open", "high", "low", "close"):
        v = c.get(key)
        if not (isinstance(v, str) and v.isascii() and v.isdigit() and 0 < len(v) <= 20):
            return None
        prices.append(int(v))
    if prices[0] <= 0 or prices[3] <= 0:
        return None
    return asset, t, prices[0], prices[1], prices[2], prices[3]


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        parsed = parse_line(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
        decision = HOLD if parsed is None else bot.decide(*parsed)
        out.write(json.dumps(decision, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
