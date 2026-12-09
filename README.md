# BTC Ledger entry

Paper-trading bot for the make.fun BTC Ledger bounty (ETH, SOL, RAY quoted in
BTC, 15-minute candles, 288 steps). Drawdown-first momentum strategy; see
STRATEGY.md. Entry point: `main.py` (Python 3.12, standard library only),
speaking the agent-fun/btc-ledger/v1 line protocol on stdin/stdout.

Local development tools (not run by the grader): `sim.py` is an exact integer
replica of the market rules used for backtesting on the practice window.
