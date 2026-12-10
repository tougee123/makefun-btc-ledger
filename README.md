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

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tougee123/makefun-btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/tougee123/makefun-btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entered in the make.fun bounty [BTC Ledger: Trade 3 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).
