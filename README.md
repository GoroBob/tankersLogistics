# tankersLogistics

## Disclaimer

The projects contained in this repository are personal initiatives developed entirely in my individual capacity. All ideas, methodologies, analyses, and conclusions presented here are exclusively my own and do not represent, reflect, or relate in any way to the views, positions, or work of my employer or any other organization, institution, or third party. These projects are simulations and intellectual exercises intended for exploratory and educational purposes; their results do not imply certainty or constitute professional advice. You are welcome and encouraged to use, share, and build upon this work freely, with the understanding that you do so at your own discretion and responsibility.

An agent-based simulation of crude oil tanker dynamics through the Strait of Hormuz, modelling the logistics recovery curve when a disrupted corridor reopens.

## Motivation

The Strait of Hormuz is one of the world's most critical energy chokepoints. As of early 2026, an ongoing conflict has reduced daily tanker transits from ~50/day to 2–3/day — roughly 5% of normal. When the strait eventually reopens, the downstream effects on global oil supply will not be immediate. They will play out over weeks and months as tanker fleets reposition, loading queues form, and the corridor gradually absorbs backlogged demand.

This project simulates that recovery process using real IMF PortWatch data as calibration. Each tanker is modelled as an autonomous agent with simple rules. The bottlenecks are physical: loading terminal capacity and strait daily throughput. The interesting behaviour — queue cascades, convoy clustering, second wave congestion — emerges from the interaction of those constraints, not from programmed complexity.

The methodology is validated against the Suez Canal blockage of March 2021, a well-documented disruption that allows us to test whether the model reproduces known recovery dynamics before applying it to Hormuz.

## Key findings (current scenario)

Based on real IMF PortWatch data and a 40-day disruption scenario:

- **Convoy flush:** 6 days after reopening, the backlog of waiting ships surges through the strait
- **Second wave:** ~23 days after reopening, returning long-voyage ships create a second congestion peak at loading terminals
- **Full logistics recovery:** ~54 days after reopening, the system returns to pre-disruption equilibrium
- **Oil supply Z — flow recovery:** ~58 days after reopening, destination ports receive sustained 80% of pre-disruption oil supply
- **Oil supply Y — deficit repaid:** more than 300 days — the 823 million barrel cumulative deficit takes over a year to repay

## What it does

- Simulates a fleet of 300 tanker agents (VLCC, Suezmax, Aframax) over a configurable time window
- Models two physical bottlenecks: simultaneous loading terminal capacity and daily strait throughput
- Treats long-haul voyages as timed absences with realistic round-trip timers per destination
- Models partial closure — a configurable trickle of ships still transits during disruption (currently 5% of normal, matching real data)
- Tracks all 8 agent states at each hourly tick: QUEUING, LOADING, WAITING_OUTBOUND, TRANSITING_OUT, ON_VOYAGE, WAITING_INBOUND, TRANSITING_IN, REPOSITIONING
- Visualises results as an interactive Plotly Dash dashboard
- Calibrated from real IMF PortWatch AIS data (Oct 2025 – Mar 2026)
- Validated against Suez 2021 and Hormuz 2025 scenarios
- Converts tanker flow to barrels delivered at destination ports using real EIA baseline (17 Mb/day) and voyage time lags per destination
- Calculates Z (flow recovery day) and Y (deficit repaid day) and displays them in an Oil Supply Recovery dashboard tab

## Quickstart

```bash
git clone https://github.com/yourname/tankersLogistics
cd tankersLogistics
pip install -r requirements.txt
cp .env.example .env          # add your AIS API key if available
python simulation/runner.py   # run the simulation
python dashboard/app.py       # open the dashboard at http://127.0.0.1:8050
```

Without an AIS API key the simulation runs on synthetic data. See `data/synthetic.py`.

## Project structure

```
tankersLogistics/
├── CLAUDE.md               ← context file for Claude Code sessions (read first)
├── ASSUMPTIONS.md          ← scientific and modelling decisions
├── README.md
├── requirements.txt
├── .env.example
├── config.py               ← all parameters in one place, calibrated from real data
├── data/
│   ├── synthetic.py        ← generates a realistic equilibrium fleet (no API needed)
│   ├── ais_loader.py       ← real AIS data interface (plugs in when key available)
│   ├── arrivals-of-ships_1_.csv  ← IMF PortWatch daily transit counts 2019–2026
│   └── chart.csv           ← IMF PortWatch cargo volume data
├── simulation/
│   ├── agent.py            ← Tanker class and 8-state machine
│   ├── environment.py      ← Strait, loading terminals, queues, trickle cap
│   └── runner.py           ← main simulation loop (1 tick = 1 hour)
├── analysis/
│   ├── barrels_delivered.py  ← converts tanker flow to barrels, calculates Z and Y
│   └── config_barrels.py     ← barrel constants, voyage lags, port absorption rates
├── validation/
│   ├── suez_2021.py        ← Ever Given blockage validation (PASS)
│   └── hormuz_2025.py      ← Hormuz 2025 extended disruption validation (ALL PASS)
├── dashboard/
│   └── app.py               ← Plotly Dash — two tabs: Simulation and Oil Supply Recovery
└── notebooks/
    └── results.ipynb       ← analysis and charts
```

## Configuration

All parameters live in `config.py`. Key values calibrated from real data:

| Parameter | Value | Source |
|-----------|-------|--------|
| `MAX_SHIPS_PER_DAY` | 50 | IMF PortWatch Oct–Nov 2025 baseline |
| `DISRUPTION_TRANSIT_RATE` | 0.05 | IMF PortWatch Mar 2026 (2–3 tankers/day) |
| `DISRUPTION_REAL_START` | 2025-11-25 | IMF PortWatch 7-day MA drop |
| `FLEET_SIZE` | 300 | Estimated active Gulf tanker fleet |
| `SIM_DAYS` | 300 | Covers full disruption + recovery window |

## Tanker agent states

| State | Meaning |
|-------|---------|
| QUEUING | Waiting at loading terminal for a berth |
| LOADING | At berth, loading cargo |
| WAITING_OUTBOUND | Loaded, queued at strait entrance |
| TRANSITING_OUT | Moving through strait outbound |
| ON_VOYAGE | Long-haul to destination (off-map) |
| WAITING_INBOUND | Empty, queued at strait entrance to return |
| TRANSITING_IN | Moving through strait inbound |
| REPOSITIONING | Returning from strait to loading terminal |

## Validation

| Scenario | Metrics | Result |
|----------|---------|--------|
| Suez 2021 (Ever Given, 6-day blockage) | Peak queue, recovery time, convoy flush | PASS |
| Hormuz 2025 (40-day partial closure) | Peak queue, recovery time, convoy flush, second wave | ALL PASS |

See `ASSUMPTIONS.md` for full validation methodology and results, including important caveats on what the model does and does not prove.

## Oil supply analysis

A post-processing module (`analysis/barrels_delivered.py`) converts the simulation's tanker transit output into daily barrels delivered at destination ports. It uses the EIA published Hormuz oil flow figure (17 Mb/day) as the absolute baseline and applies the simulation's transit ratios to model the delivery curve.

| Output | Value | Meaning |
|--------|-------|---------|
| Z — flow recovery | 58 days | Days until 80% of pre-disruption oil supply is sustained at destination ports |
| Y — deficit repaid | > 300 days | Days until the total barrels shortfall is replenished |
| Peak deficit | 823 million barrels | Total oil missing from the global market during the disruption |

The dashboard Oil Supply Recovery tab visualises both the daily delivery curve and the cumulative deficit, with Z and Y marked.

See `ASSUMPTIONS.md` under *Barrels delivered analysis* for full methodology and caveats.

## Real data source

Transit data from [IMF PortWatch](https://portwatch.imf.org/pages/cb5856222a5b4105adc6ee7e880a1730) — an open platform using satellite AIS data to track maritime trade flows. Data covers the Strait of Hormuz from 2019 to present.

## Contributing

The model is intentionally simple. Contributions that add realism without breaking the clean agent-based structure are welcome. Key areas for improvement are listed in `ASSUMPTIONS.md` under *Known simplifications*. The most impactful open contribution is adding a `TRAFFIC_CONCENTRATION` parameter to enable geographic validation against real port-level AIS data.

## License

MIT
