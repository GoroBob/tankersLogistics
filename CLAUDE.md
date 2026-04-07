# Claude Code context — Hormuz Tanker Simulation

Read this file at the start of every session. It contains everything you need to understand the project without reading the full codebase.

---

## What this project is

An agent-based simulation (ABM) of crude oil tanker logistics through the Strait of Hormuz. The goal is to model how long the corridor takes to normalise after a disruption (e.g. conflict-driven closure) reopens.

Each tanker is a simple Python agent with state and rules. Emergent behaviour (queue cascades, convoy clustering) arises from two physical bottlenecks: loading terminal capacity and strait daily throughput.

---

## Architecture

```
config.py              ← all tunable parameters live here, nowhere else
data/
  synthetic.py         ← generates a realistic starting fleet (no API needed)
  ais_loader.py        ← real AIS data interface (plugs in later)
simulation/
  agent.py             ← Tanker class
  environment.py       ← Strait, loading terminals, queues
  runner.py            ← simulation loop (1 tick = 1 hour)
validation/
  suez_2021.py         ← validate against known event before touching Hormuz
  hormuz_2025.py       ← Hormuz 2025 extended disruption validation
dashboard/
  app.py               ← Plotly Dash visualisation
notebooks/
  results.ipynb        ← analysis only, no simulation logic here
```

---

## Key parameters (all in config.py)

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `TICK_HOURS` | 1 | Hours per simulation tick |
| `SIM_DAYS` | 300 | Total simulation duration in days |
| `MAX_SHIPS_PER_DAY` | 50 | Tanker transits through strait per day (calibrated from IMF PortWatch, Oct–Nov 2025) |
| `MAX_SIMULTANEOUS_LOADING` | 5 (config.py default) / 16 (Hormuz scenario) | Ships loading at once across all terminals |
| `FLEET_SIZE` | 300 | Total tankers in simulation |
| `DISRUPTION_START_DAY` | 120 | When closure begins |
| `DISRUPTION_END_DAY` | 160 | When strait reopens |
| `DISRUPTION_TRANSIT_RATE` | 0.05 | Fraction of MAX_SHIPS_PER_DAY still allowed during closure (5% trickle) |

---

## Tanker agent states

A tanker is always in exactly one of these 8 states:

- `QUEUING` — waiting at loading terminal, no berth available
- `LOADING` — at berth, countdown timer active
- `WAITING_OUTBOUND` — queued at strait entrance, waiting to transit out
- `TRANSITING_OUT` — moving through strait outbound (loaded)
- `ON_VOYAGE` — long-haul to destination, countdown timer active (invisible to strait)
- `WAITING_INBOUND` — queued at strait entrance, waiting to transit in
- `TRANSITING_IN` — returning through strait empty
- `REPOSITIONING` — moving from strait exit back to loading terminal

State transitions are defined in `agent.py`. Do not add logic anywhere else.

Timer-based transitions (fired by `agent.step()` when countdown_timer reaches 0):
- `LOADING` → `WAITING_OUTBOUND`
- `TRANSITING_OUT` → `ON_VOYAGE`
- `ON_VOYAGE` → `WAITING_INBOUND`
- `TRANSITING_IN` → `REPOSITIONING`
- `REPOSITIONING` → `QUEUING`

Environment-driven transitions (no timer; `environment.py` calls the helper):
- `QUEUING` → `LOADING` via `start_loading()`
- `WAITING_OUTBOUND` → `TRANSITING_OUT` via `start_transit_out()`
- `WAITING_INBOUND` → `TRANSITING_IN` via `start_transit_in()`

---

## Tanker types

| Type | Loading hours | % of fleet |
|------|--------------|------------|
| VLCC | 24–36 h | 40% |
| Suezmax | 16–24 h | 35% |
| Aframax | 10–14 h | 25% |

Voyage times (round-trip hours, mean ± 10% noise):
- China/Japan: 960 h
- Europe via Cape: 1200 h
- India/regional: 300 h

---

## Visualisation

Plotly Dash app running locally at `http://localhost:8050`.

Tanker dot colours:
- Blue = empty, returning
- Red = loaded, outbound
- Yellow = queuing at terminal
- Grey = on long voyage (off-map)

---

## Validation status

Suez 2021 — PASS (engine mechanics confirmed, see `validation/suez_2021.py`)

Hormuz 2025 — ALL 4 METRICS PASS (see `validation/hormuz_2025.py`)
- Peak queue during disruption: 118 ships (target 100–250)
- Recovery time: 54 days after reopening (target 20–60)
- Convoy flush: 6 days (target 5–15)
- Second wave: day 183 — 23 days after reopening (target day 172–220)

Key finding: second wave arrives day 183 (23 days after reopening)
Full recovery: 54 days after reopening

---

## Design rules

- All parameters in `config.py` only. Never hardcode numbers in simulation files.
- Agent logic only in `agent.py`. Environment logic only in `environment.py`.
- The data layer (`ais_loader.py`) must be swappable without touching simulation code.
- No simulation logic in the dashboard or notebooks.
- Keep it simple. The model's value is in clean, reproducible structure, not complexity.

---

## Dependencies

```
mesa              # agent-based modelling framework
plotly
dash
pandas
numpy
python-dotenv
requests          # for AIS API calls
```

---

## What to work on next

Check the open issues in the repo or ask the user. The typical session flow is:
1. Implement or fix one module
2. Run the simulation with synthetic data to check behaviour
3. Check that `validation/suez_2021.py` and `validation/hormuz_2025.py` still pass
4. Commit

---

## Real data

IMF PortWatch data loaded in `data/arrivals-of-ships_1_.csv` and `data/chart.csv`
- Pre-disruption baseline: ~50 tankers/day (Oct–Nov 2025)
- Disruption onset: ~2025-11-25
- Current level: 2–3 tankers/day = 5% of normal (March 2026)
