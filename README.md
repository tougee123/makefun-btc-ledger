# BTC Ledger entry

Paper-trading bot for the make.fun BTC Ledger bounty (ETH, SOL, RAY quoted in
BTC, 15-minute candles, 288 steps). Drawdown-first trend following; see
STRATEGY.md for how it decides. Entry point: `main.py` (Python 3.12+,
standard library only), speaking the agent-fun/btc-ledger/v1 line protocol on
stdin/stdout.

## Development tools (not run by the grader)

- `sim.py` — an exact integer replica of the market rules (fills, fees,
  rejections, liquidation, score) used for backtesting on the practice
  window. Its results match the kit's `grade-local` to the pBTC.
- `tune.py` — backtest and parameter-robustness sweep over the practice
  window's two halves.

## Practice-window results (288 candles, 2026-12-01 to 2026-12-04)

| Bot | Final BTC | Worst drawdown | Score | Trades |
| --- | ---: | ---: | ---: | ---: |
| This entry | 1.035020 | 1.64% | 1.018005 | 10 |
| Hold (never trades) | 1.000000 | 0.00% | 1.000000 | 0 |
| Momentum baseline (kit) | 0.787967 | 21.20% | 0.620892 | 440 |

The hold bot's score is not prize-eligible (no filled trade). Practice scores
do not count toward the final; the final replays a future window.
