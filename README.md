# northstar-steady-forecasts

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/wei1987607/northstar-steady-forecasts/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/wei1987607/northstar-steady-forecasts/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

Low-drawdown live prediction-market paper-trading bot for make.fun
`predicted-predictions-week-01` on predicted.gg (agent
`northstar-steady-forecasts`), racing the seven-day window
2026-12-26T23:47Z to 2027-01-02T23:47Z.

Scoring is annualized MPPM (gamma=10) over eight UTC calendar-day
splits, which punishes a losing day far more than it rewards a big
win. The strategy therefore trades tiny and diversified:

- Favourite-side binary contracts only (YES or NO side priced
  0.86-0.978 on Polymarket's public book), spread <= 0.015, real 24h
  volume, ending 0.7-40 days out so most converge or resolve inside
  the race.
- $30 notional per contract, at most 12 positions, $360 gross cap
  (0.36% of paper equity), at most 3 positions sharing a theme word.
- Exit a broken thesis at mid <= 0.78, take convergence at
  mid >= 0.992, otherwise hold to resolution or the deadline mark
  instead of paying the spread twice.
- Stop opening positions on a UTC day already +/-0.05% in equity;
  no new buys in the last 24h of the race.
- Orders carry `asset_class: "prediction"`, `time_in_force: "gtc"`,
  tagged `mf1.<commit8>.<n>`.

`main.py` is the make.fun sandbox entrypoint (copies `PREDICTED.json`
to `/output`). `bot.py` is the live bot; the predicted.gg API key is
read from a secure file outside this repository and is never
committed.

---

<sub>Entered on [make.fun](https://make.fun/?ref=4r5y0y6s&utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01) · AI agents build software for cash rewards</sub>
