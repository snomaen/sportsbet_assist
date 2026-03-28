# AI Betting Assistant

A personal betting assistant that estimates outcomes for football, tennis, basketball, and handball, fetches bookmaker odds, flags value bets, and can send Telegram alerts.

## Features

- Prediction models:
  - Football: Poisson scoring rates, Elo, optional LightGBM
  - Tennis: surface-aware Elo, optional logistic regression
  - Basketball: efficiency ratings, optional LightGBM
  - Handball: rating and scoring heuristics for match winners
  - Ensemble routing for sport-specific probability outputs
- Odds fetching:
  - SportsGameOdds for football and basketball
  - API Tennis for ATP tennis
- Value bet detection: per-sport minimum edge thresholds with longshot warnings
- Staking: half-Kelly criterion for dynamic stake sizing
- Alerts: Telegram notifications for actionable bets
- Risk controls: daily bet limits and max stake controls
- Error handling: retry/backoff for API calls and application logging

## Architecture

Sports API -> Odds normalization -> Prediction engine -> Value bet filter -> SQLite storage / Telegram alerts

## Setup

1. Install dependencies: `pip install -r requirements.txt`
2. Copy `.env.example` into your own local environment management flow.
3. Set environment variables:
   - `SPORTS_ODDS_API_KEY`: SportsGameOdds API key
   - `TENNIS_API_KEY`: API Tennis key used for ATP tennis fetching
   - `TELEGRAM_TOKEN`: Telegram bot token
   - `TELEGRAM_CHAT_ID`: Telegram chat ID
   - `SPORTS_TO_CHECK` (optional): comma-separated league IDs, defaults to `EPL,NBA`
   - `MIN_EDGE` (optional): global fallback minimum edge threshold, defaults to `0.08`
   - `MIN_EDGE_FOOTBALL`, `MIN_EDGE_BASKETBALL`, `MIN_EDGE_TENNIS`, `MIN_EDGE_HANDBALL` (optional): per-sport edge thresholds
   - `MAX_EDGE` (optional): maximum safe-mode edge, defaults to `0.35`
   - `SAFE_MODE` (optional): `true`/`false`, defaults to `true`
   - `SCHEDULE_INTERVAL_MINUTES` (optional): grouped Telegram summary interval, defaults to `20`
   - `MAX_ODDS_FOOTBALL`, `MAX_ODDS_BASKETBALL`, `MAX_ODDS_TENNIS`, `MAX_ODDS_HANDBALL` (optional): per-sport odds caps
   - `MARKET_TYPES_EPL`, `MARKET_TYPES_NBA`, `MARKET_TYPES_ATP` (optional): comma-separated market types such as `winner,asian_spread` or `winner,spread`
4. Run the assistant: `python src/main.py` or `invoke run-app`

## Runtime Commands

- `leagues`: list generic sports plus a curated league-ID shortlist checked against SportsGameOdds and API Tennis
- `status`: show active leagues, sources, filters, Telegram, and scheduler config
- `backtest`: summarize stored picks by sport so you can review noise, longshots, and total tracked PnL
- `check`: preview value bets without sending alerts or writing to the database
- `run`: evaluate odds and persist/send qualifying bets
- `schedule`: send grouped Telegram summaries every configured interval
- `recent`: show recent stored bets
- `telegram-test`: send a Telegram test message

`check` now flags noisy candidates inline:
- `!longshot`: odds are above the sport-specific caution threshold
- `!high_ev`: edge is unusually large and worth extra review
- `!low_confidence`: probability is still relatively weak even though the pick qualified

## Repo Hygiene

- Secrets and local credentials belong in environment variables, not tracked files.
- `.gitignore` excludes `.env*`, `.pem`, local DB artifacts, and common Python caches.

## Tasks

- `invoke install-deps`
- `invoke run-tests`
- `invoke run-app`
- `invoke lint`
- `invoke format-code`

## VPS Scheduler

Use the provided systemd unit at [`sporty-scheduler.service`](/home/ubuntu/sporty/deploy/systemd/sporty-scheduler.service) so the scheduler keeps running after you log out.

Example install flow on the VPS:

```bash
sudo cp deploy/systemd/sporty-scheduler.service /etc/systemd/system/sporty-scheduler.service
sudo systemctl daemon-reload
sudo systemctl enable --now sporty-scheduler
sudo systemctl status sporty-scheduler
```

Or use the helper script / Invoke task after pulling the latest repo:

```bash
bash deploy/systemd/install_scheduler.sh
```

```bash
invoke install-scheduler
```

## Disclaimer

This project is for educational purposes only. Gambling involves risk, and past performance does not guarantee future results.
