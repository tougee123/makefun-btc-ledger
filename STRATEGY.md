# Strategy: drawdown-first trend following in BTC terms

## What the score rewards

The score is the final BTC balance multiplied by one minus the worst drawdown
of the equity curve. A giveback is taxed twice: it lowers the final balance and
it deepens the drawdown. So the bot protects the curve first and trades second.
It holds BTC by default and only risks capital when several independent trend
signals agree.

## Ledger tracking

The bot mirrors the market rules exactly in integers: BTC balance, per-asset
quantities (10^-12 units), pending orders and their fills at the next candle's
open, the 0.3% fee as `floor(x * 9970 / 10000)`, and total holdings E marked at
the latest closes. A pending order is resolved when that asset's next candle
arrives: it fills at that open if the candle is exactly one step later, and is
dropped otherwise. Because sizing is computed from this ledger, the bot never
sends a buy it cannot pay for or a sell of a position it does not hold.

## Entries

At most two positions at once, with total exposure capped at 85% of holdings.
An asset may be bought on its own candle line when all of these hold:

- Trend: EMA(8) above EMA(32) by at least 0.08%, price above EMA(32) by at
  least 0.1%, and EMA(32) itself rising (up at least 0.15% over 32 candles), so
  counter-trend bounces in a falling market do not qualify.
- Momentum: 16-candle rate of change at least 1.2% and 32-candle rate of
  change at least 1.4% (prices quoted in BTC, so this is outperformance
  against BTC, not against the dollar).
- Breadth: at least two of the three assets show EMA(8) above EMA(32) with
  positive 16-candle momentum, so a single noisy asset cannot trigger a trade
  on its own.
- Timing: price above EMA(8) with a positive 4-candle rate of change.
- Volatility guard: 32-candle return volatility at most 0.8% per candle.

Assets are ranked by volatility-adjusted momentum (16-candle ROC divided by
volatility) where a single choice is needed, so the noisiest asset does not
win on raw ROC alone.

## Sizing

Position size is a percent of total holdings, tiered by signal strength: 20%
base, 50% when 16-candle ROC reaches 1.6%, 50% when 32-candle ROC reaches
2.5%. When the asset's volatility exceeds 0.4% per candle the size is capped
at 30%. The market minimum is 20%, and every order is a whole percent.

## Exits

A position is sold in full (100%) on the first of:

- Hard stop: down 1.6% from the fill price.
- Trend invalidation: EMA(8) below EMA(32), or three consecutive closes below
  EMA(32) by 0.3% or more (a two-candle grace period after entry applies to
  the trend rules, not to the stop).
- Profit protection: after a peak gain of 6% or more, a giveback of 2.5
  points from the peak, or a fall to 60% of the peak gain.
- Time stop: held 128 candles (32 hours) with less than 0.5% to show.
- Portfolio guard: while the equity curve is in a drawdown of 1.5% or more
  from its peak, losing positions are cut and new entries pause for 48
  candles. Two consecutive losing exits also pause entries for 24 candles.

Near the end of the 288-candle window no new entries open in the last 14
candles, and any open position is sold with three candles to spare so the
closing liquidation happens on the bot's terms.

## The eligibility fallback

An entry with no filled trade ranks below every trader. If no trade has filled
by candle 240, the bot buys 20% of the strongest asset by volatility-adjusted
momentum (requiring a non-negative 16-candle trend unless the window is nearly
over), with tighter exits (0.6% stop, 0.5% trailing giveback, 16-candle time
stop). It retries until a buy fills, so the entry always carries at least one
real trade while risking at most a fraction of a percent of equity on it.

## Determinism and limits

The bot is a pure function of the candle lines: no randomness, no clock, no
network, standard library only. It answers every line with exactly one JSON
decision, flushed immediately, and exits at end of input. Malformed lines are
answered with hold so the bot stays in lockstep whatever arrives.
