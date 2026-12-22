# Hermes Engine

**A local-first, paper-only cryptocurrency trading engine with pluggable strategies, explicit risk limits, and auditable state.**

> **This is the engine, not a strategy.** The repository ships no live configuration: you write your own strategy in `state/strategy.yaml` (see [Fill in your strategy](#fill-in-your-strategy)). Two strategy types are registered in the code — `rsi_signal` and `grid` — and any new type can be added via the registry.

> **Status:** experimental / paper trading only. This repository does not execute live orders. Nothing here is a promise or forecast of performance.

## Overview

Hermes Engine processes closed one-minute spot-market candles, evaluates your configured strategy across a set of USDT pairs, and maintains a persistent simulated portfolio. It also collects auxiliary on-chain, news, and macro data so that each run can expose a broader market context in its heartbeat state.

The engine core (`hermes_trading/engine.py`) is strategy-agnostic: it handles buys, partial sells, close-all, marking to market, fees/slippage, and finalization. Strategies live in `hermes_trading/strategies/` and are resolved from configuration through a fail-closed registry — an unknown or incomplete strategy type stops the worker instead of guessing.

## Current capabilities

- Paper-only execution mode, enforced at startup.
- Binance Spot one-minute OHLC candles for configured USDT pairs.
- Pluggable strategies via a validated registry (`rsi_signal`, `grid` registered; add your own in `strategies/`).
- Portfolio-level accounting with fees, slippage, position sizing, and drawdown monitoring.
- Persistent portfolio state, JSONL closed-trade export, heartbeat/status output, and a single-worker lock.
- Auxiliary context adapters for on-chain data, crypto news, and the US Federal Reserve's DFF rate.
- Retry/backoff for transient data-source failures and schema validation. Repeated price failures stop the worker (circuit breaker); auxiliary context failures only mark the heartbeat as degraded.
- Restart recovery: with open positions, missed one-minute candles are fetched and replayed in order.
- Offline checks for portfolio behavior, risk halts, schema validation, strategy resolution, and restart consistency.

## Architecture

```text
                    ┌────────────────────────┐
                    │ hermes_trading.run     │
                    │ CLI / configuration    │
                    └───────────┬────────────┘
                                │
                    ┌───────────▼────────────┐
                    │      loop.worker       │
                    │ polling, validation,   │
                    │ persistence, heartbeat │
                    └──────┬───────┬─────────┘
                           │       │
             ┌─────────────┘       └─────────────────────┐
             ▼                                           ▼
  ┌─────────────────────────┐              ┌──────────────────────────┐
  │ Data adapters           │              │ Engine + strategy        │
  │ • Binance Spot candles  │              │ • engine.py: accounting, │
  │ • On-chain              │              │   fills, fees, marks     │
  │ • Crypto news           │              │ • strategies/: your      │
  │ • FRED macro data       │              │   rules (registry)       │
  └─────────────────────────┘              └────────────┬─────────────┘
                                                        │
                                             ┌──────────▼───────────┐
                                             │ Persistent state     │
                                             │ portfolio.json       │
                                             │ trades.jsonl         │
                                             │ heartbeat.json       │
                                             └──────────────────────┘
```

### Main modules

| Module | Responsibility |
|---|---|
| `run.py` | CLI entry point; validates the requested USDT pairs and starts the worker. |
| `loop.py` | Coordinates data requests, retries, schema checks, strategy dispatch, persistence, heartbeat, and worker locking. |
| `engine.py` | Strategy-agnostic portfolio engine: buys, partial sells, close-all, marking to market, fees/slippage, finalization. |
| `strategies/` | Strategy registry (`build_strategy`, fail-closed) and registered types: `rsi_signal`, `grid`. Add your own here. |
| `score.py` | Calculates realized return, drawdown, annualized daily Sharpe, and the configured evaluation score. |
| `adapters/` | Retrieves market, on-chain, news, and macro context from external sources. |
| `state/*.yaml` | Strategy configuration (yours) and evaluation objectives. |

## Fill in your strategy

The repository ships a template with placeholders: `state/strategy.example.yaml`. Copy it and fill every `<...>` field:

```bash
cp state/strategy.example.yaml state/strategy.yaml
```

Then edit `state/strategy.yaml`:

- Set `type` to one of the registered types: `rsi_signal` or `grid`.
- Fill the common fields (`version`, `initial_usdt`, fees, slippage) and the parameters of your chosen type; delete the block you do not use.
- The worker validates the configuration on every reload and **refuses to start with unfilled placeholders** (fail-closed).

The default asset universe in `state/goal.yaml` is `BTC/USDT`, `ETH/USDT`, `SOL/USDT`. You can override it from the command line. Note that a saved portfolio is tied to its asset list; changing the list requires resetting `state/portfolio.json`.

### Registered strategy types

| Type | Idea | Key parameters |
|---|---|---|
| `rsi_signal` | Long entries when RSI(14) drops below a threshold; exit at a higher RSI or stop-loss. | `entry.threshold`, `exit_rsi`, `stop_loss_pct`, `position_size_r`, `rsi_period` |
| `grid` | Ladder of buy levels under an anchor price, with exposure cap and range halt. Operates on a single asset. | `lower_pct`, `upper_pct`, `levels`, `spacing_pct`, `order_usdt`, `max_exposure_pct` |

In the engine, **1R is defined as 1% of current equity**. Position sizing rules are strategy-specific; see each strategy module for details.

## Risk controls

- **Paper-only guard:** startup rejects any mode other than `paper`.
- **Fail-closed configuration:** unknown strategy types or unfilled placeholders stop the worker rather than defaulting silently.
- **Portfolio drawdown halt:** the worker halts and closes open simulated positions when drawdown reaches the configured limit in `state/goal.yaml`.
- **Execution costs:** entry and exit calculations include configured fees and slippage.
- **Data integrity:** invalid response schemas or inconsistent candle sequences stop processing rather than silently updating the portfolio.
- **Worker exclusivity:** a file lock prevents multiple workers from modifying the same local portfolio simultaneously.

These are simulation controls, not guarantees against loss or execution differences in real markets.

## Data sources

| Data | Source | Current use |
|---|---|---|
| One-minute OHLC candles | Binance Spot public market-data endpoint; authenticated Binance endpoint when an API key is configured | Drives strategy signals and simulated fills |
| On-chain context | Glassnode when configured; otherwise Blockstream | Included in heartbeat context |
| News context | NewsAPI when configured; otherwise CoinDesk RSS | Included in heartbeat context |
| Macro context | FRED API when configured; otherwise FRED CSV graph endpoint | Includes the DFF rate in heartbeat context |

The auxiliary feeds are informational in the current implementation; they are not yet inputs to trading decisions.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) for dependency and environment management
- Internet access for the configured market and context data sources

The project dependencies are intentionally minimal: `httpx` (HTTP client) and `PyYAML` (configuration).

## Getting started

### 1. Clone the repository

```bash
git clone https://github.com/asifer2005/hermes-engine.git
cd hermes-engine
```

### 2. Install dependencies

```bash
uv sync --locked
```

### 3. Write your strategy

Copy and fill `state/strategy.example.yaml` as `state/strategy.yaml` (see [Fill in your strategy](#fill-in-your-strategy)), and review `state/goal.yaml` for the asset universe and evaluation objectives. The configured target return, Sharpe target, and drawdown limit are evaluation parameters only; they are not expected or guaranteed outcomes.

### 4. Run one paper-trading cycle

```bash
uv run python -m hermes_trading.run --once
```

### 5. Start the continuous paper worker

```bash
uv run python -m hermes_trading.run
```

The worker polls on a one-minute cadence until it is stopped or a configured halt condition is reached. Use `Ctrl+C` to stop it.

To select a different set of pairs:

```bash
uv run python -m hermes_trading.run --asset BTC/USDT ETH/USDT
```

## Configuration and API keys

Optional credentials can be supplied in a root `.env` file. Do not commit this file.

| Variable | Purpose |
|---|---|
| `EXCHANGE_API_KEY` | Uses the authenticated Binance market-data endpoint. The current adapter does not submit orders. |
| `GLASSNODE_API_KEY` | Enables Glassnode active-address data; otherwise Blockstream is used. |
| `NEWS_API_KEY` | Enables NewsAPI; otherwise CoinDesk RSS is used. |
| `FRED_API_KEY` | Enables the FRED observations API; otherwise the public FRED CSV endpoint is used. |
| `HERMES_TRADING_MODE` | Must remain `paper`; other values are rejected. |

The default mode is paper trading. Keep credentials private and use read-only API permissions wherever an external provider supports them.

## State and generated files

Runtime state is stored under `state/` and is excluded from Git, except for the YAML configuration files: `goal.yaml`, `strategy.example.yaml`, and your own `strategy.yaml` once you create it (version it if you like; it stays local otherwise).

| File | Purpose |
|---|---|
| `portfolio.json` | Persistent portfolio snapshot, including cash, equity, open positions, closed trades, and halt state. |
| `trades.jsonl` | Rebuilt export of closed simulated trades, one JSON object per line. |
| `heartbeat.json` | Latest worker status, data-source context/failures, equity, and portfolio metrics. |
| `worker.lock` | Lock used to prevent concurrent workers. |

Back up the runtime state before changing strategy parameters or performing manual state maintenance. Note that a halted portfolio stays halted until you reset it (delete `state/portfolio.json`).

## Validation

Run the offline local checks with:

```bash
uv run python check_local.py
```

The check uses synthetic data and temporary state to exercise portfolio accounting, stop/drawdown behavior, schema validation, strategy resolution (including placeholder rejection), scoring, and restart consistency. It does not validate profitability or guarantee live-market behavior.

## Docker

A `Dockerfile` is included. It installs dependencies with the committed lockfile, seeds `goal.yaml` and copies `strategy.example.yaml` to `state/strategy.yaml` on first start (without overwriting an existing one), and starts the paper worker. Its startup command expects a persistent volume mounted at `/app/state` and the environment variable `RAILWAY_VOLUME_MOUNT_PATH=/app/state`. No live deployment is implied by the presence of this Dockerfile.

## Learning and roadmap status

The repository currently includes:

- A portfolio scoring function based on realized return, Sharpe, and drawdown.
- Goal/configuration fields for periodic evaluation and one-variable-at-a-time experimentation.
- A `REFLECTIONS_ENABLED` flag that is currently `False`.

It does **not** currently implement an active autonomous agent team, automated reflection cycles, or automatic strategy mutation. The on-chain, news, and macro adapters currently collect context rather than make trading decisions.

## Disclaimer

Hermes Engine is an experimental software project for development and paper-trading research. It is not financial advice. Cryptocurrency markets are volatile, simulated fills differ from real execution, and backtests or paper results do not establish future performance. **Do not use this project to trade real funds.**

## License

MIT — see [LICENSE](LICENSE).