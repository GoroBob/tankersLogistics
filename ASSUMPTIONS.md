# Modelling Assumptions

This document records every significant scientific and architectural decision made in building this simulation, and the reasoning behind each. Anyone wanting to improve, extend, or challenge the model should start here.

---

## Scope

The simulation covers the Strait of Hormuz corridor and the loading terminals immediately upstream (primarily Kharg Island, Iran and Ras Tanura / Ju'aymah, Saudi Arabia). Everything outside this zone is treated as a timed absence. A tanker that departs for China does not move through the simulation — it simply disappears and reappears after the expected round-trip duration.

**Why:** Modelling the entire world adds enormous complexity with marginal benefit for the core question, which is how long the corridor takes to normalise after reopening. The dynamics of interest are local to the strait and the loading queue.

---

## Time step

**1 hour per tick.**

This resolution captures:
- Loading duration (24–36 hours for a VLCC)
- Transit time through the strait (~8 hours)
- Queue dynamics at hourly granularity

A 300-day simulation runs 7,200 ticks, which completes in under 5 seconds on a laptop.

---

## Tanker types

The simulation uses three tanker classes, each with different loading durations and voyage times:

| Class | Capacity | Loading time | Example route duration (one way) |
|-------|----------|--------------|----------------------------------|
| VLCC | 2M barrels | 24–36 hours | China/Japan: 480 h, Europe (Cape): 600 h |
| Suezmax | 1M barrels | 16–24 hours | India: 120 h, Mediterranean: 360 h |
| Aframax | 600K barrels | 10–14 hours | India: 120 h, regional: 60–120 h |

Loading time is drawn from a uniform distribution within the range for each class to introduce realistic variance without adding unmodelled complexity.

**Sources:** Industry operator reports, Quora maritime professional answers, MOL shipping documentation.

---

## Physical bottlenecks

Two constraints drive all emergent behaviour:

### 1. Loading terminal capacity
`MAX_SIMULTANEOUS_LOADING` — the number of tankers that can load at the same time across all active terminals in the Gulf.

Default value in `config.py`: **5 ships simultaneously.**
Hormuz scenario value: **16 ships** (based on published Ras Tanura capacity: 4 Sea Island berths × 4 loading positions, source: Saudi Aramco operational reports via Ballast Markets / IMF PortWatch Oct 2024).

### 2. Strait throughput
`MAX_SHIPS_PER_DAY` — the maximum number of tankers that can transit the Strait of Hormuz per day.

Calibrated value: **50 tankers per day** — derived from IMF PortWatch daily tanker arrival data for October–November 2025 (pre-disruption baseline). Source file: `data/arrivals-of-ships_1_.csv`.

### 3. Partial closure trickle
`DISRUPTION_TRANSIT_RATE` — fraction of MAX_SHIPS_PER_DAY still transiting during disruption.

Calibrated value: **0.05 (5%)** — based on IMF PortWatch data showing 2–3 tankers/day still transiting as of March 2026, compared to the ~50/day pre-disruption baseline. The strait is not fully closed — a small number of ships continues to transit under special conditions.

All values are set in `config.py` and can be adjusted for sensitivity analysis.

---

## Voyage time model

Long voyages are modelled as a countdown timer, not as spatial movement. When a tanker clears the strait outbound, it is assigned a round-trip duration drawn from a normal distribution:

```
round_trip_hours = mean_voyage_hours * 2 + loading_at_destination_hours + noise
```

The tanker re-enters the simulation (as an empty vessel approaching the loading queue) when the timer reaches zero.

**Destination weights (calibrated from Gulf export data):**
- China/Japan: 50% of voyages (960 h round trip)
- India/regional: 30% of voyages (300 h round trip)
- Europe via Cape: 20% of voyages (1200 h round trip)

**Why a distribution, not a fixed number:** A fixed number would cause all ships dispatched at the same time to return simultaneously, creating artificial synchronisation. A ±10% noise distribution breaks this up.

---

## Agent state machine

Each tanker is always in exactly one of 8 states:

| State | Type | Driven by |
|-------|------|-----------|
| QUEUING | Waiting | Environment |
| LOADING | Timer | agent.step() |
| WAITING_OUTBOUND | Waiting | Environment |
| TRANSITING_OUT | Timer | agent.step() |
| ON_VOYAGE | Timer | agent.step() |
| WAITING_INBOUND | Waiting | Environment |
| TRANSITING_IN | Timer | agent.step() |
| REPOSITIONING | Timer | agent.step() |

Timer-based states advance automatically when the countdown reaches zero. Environment-driven states require the environment to call the appropriate helper method (`start_loading()`, `start_transit_out()`, `start_transit_in()`).

---

## Fleet initialisation

The synthetic fleet is initialised at true equilibrium — state proportions are computed dynamically from config.py parameters using Little's Law, not hardcoded. This ensures the pre-disruption period is flat (no artificial drift before the disruption starts).

Key equilibrium formula:
```
N_on_voyage = (MAX_SIMULTANEOUS_LOADING / avg_loading_hours) × avg_one_way_hours
N_queuing   = FLEET_SIZE − N_on_voyage − small allocations for transit states
```

With current parameters: N_on_voyage ≈ 92, N_queuing ≈ 200.

---

## Known simplifications

The following factors are deliberately excluded from v1. Each is a candidate for future improvement:

| Excluded factor | Impact if added | Priority |
|----------------|-----------------|----------|
| Weather / sea conditions | Small variance in transit times | Low |
| Crew changes, port inspections | Occasional delays at loading | Low |
| Oil price effects on dispatch decisions | Changes fleet utilisation rate | Medium |
| Sanctions / shadow fleet dynamics | Relevant to Hormuz specifically | High |
| Lightering (VLCC to smaller vessel transfer) | Affects effective port capacity | Medium |
| Geographic traffic concentration | Required for port-level AIS validation | High |
| Multiple simultaneous disruptions | Complex but realistic | Medium |
| Destination port absorption capacity | Required for barrels-delivered analysis | Medium |
| New tanker orders / fleet growth | Long-term only, irrelevant for 300d window | Low |
| RECOVERY_CONSECUTIVE_DAYS threshold | Currently 15 days — increase to validate against real post-disruption data when available | Medium |

---

## Real data calibration

Source: IMF PortWatch (`https://portwatch.imf.org/pages/cb5856222a5b4105adc6ee7e880a1730`)
Files: `data/arrivals-of-ships_1_.csv`, `data/chart.csv`

| Parameter | Real value | Source period |
|-----------|-----------|---------------|
| Pre-disruption tanker baseline | ~50/day | Oct–Nov 2025 |
| Disruption onset | ~2025-11-25 | 7-day MA drop below 50% |
| Current transit level | 2–3/day (~5%) | March 2026 |
| Prior year comparison (normal) | ~85–102 all vessels/day | Mar 2025 |

---

## Validation results

### Suez Canal 2021 — Ever Given blockage

Validation run date: April 2026
Simulation parameters: see `validation/suez_2021.py` SUEZ_CONFIG
Disruption: 6-day closure (days 60–66 of a 180-day run)
Fleet: 400 mixed vessels (container 35%, bulk 30%, tanker 20%, other 15%)

| Metric | Definition | Target | Actual | Result |
|--------|-----------|--------|--------|--------|
| Peak queue | Max waiting_outbound + transit_queue during closure | 50–150 ships | 86 ships | PASS |
| Recovery time | Days until loading_queue within 15% of pre-disruption mean | ≤13 days | 1 day | PASS |
| Convoy flush | Consecutive days transit_queue > 0 after reopening | 3–7 days (±2) | 1 day | PASS |

**Overall: PASS — with important caveats (read below)**

#### What this validation proves

The Suez validation confirms that the **simulation engine mechanics work correctly**:
- Queues form when the strait closes
- Ships accumulate in the correct states (WAITING_OUTBOUND, WAITING_INBOUND)
- The convoy flush fires on reopening
- State conservation holds throughout (total ships constant)
- The shape of the disruption curve — build up, peak, flush, recovery — is qualitatively correct

#### What this validation does NOT prove

The absolute numbers (1-day recovery, 1-day flush) are **not comparable to real Suez data** and should not be interpreted as such. This is because:

- The real Suez blockage had ~369 ships physically concentrated in or near the canal corridor when the Ever Given grounded. Recovery took 18–21 days because those ships had to physically clear, reschedule port calls, and rebalance downstream supply chains.
- Our model distributes the fleet globally across long voyages. Only a small fraction of ships are near the strait at any moment. A 6-day closure is too short to pull distant ships into the local queue.
- The model has no destination port logic — downstream congestion effects that dominated real Suez recovery are outside our scope.

#### Conclusion

The validation confirms the engine reproduces the **correct qualitative shape** of a corridor disruption: queue build-up during closure, convoy flush on reopening, rapid return to equilibrium. Absolute number matching against real Suez data requires geographic concentration of traffic, which is not implemented in v1.

#### Known limitation — geographic concentration

A `TRAFFIC_CONCENTRATION` parameter (controlling what fraction of the fleet starts near the strait) would make geographic validation possible. This is flagged as a recommended first contribution for anyone extending the model.

---

### Hormuz 2025 — extended disruption scenario

Validation run date: April 2026
Simulation parameters: see `validation/hormuz_2025.py` HORMUZ_CONFIG
Disruption: 40-day partial closure (days 120–160, 5% trickle allowed)
Fleet: 300 tankers (VLCC 40%, Suezmax 35%, Aframax 25%)
Calibration source: IMF PortWatch data (arrivals-of-ships_1_.csv)
Pre-disruption baseline: ~50 tankers/day (Oct–Nov 2025 real data)
Disruption level: ~2–3 tankers/day = 5% of normal (real March 2026 data)

| Metric | Definition | Target | Actual | Result |
|--------|-----------|--------|--------|--------|
| Peak queue | Max waiting_outbound + transit_queue during closure | 100–250 ships | 118 ships | PASS |
| Recovery time | First 5 consecutive days loading_queue within 15% of baseline | 20–60 days | 54 days | PASS |
| Convoy flush | Consecutive days transit_queue > 0 after reopening | 5–15 days | 6 days | PASS |
| Second wave | First loading_queue peak after day 175 | day 172–220 | day 183 | PASS |

**Overall: ALL PASS**

#### Key findings

- A 40-day partial closure (5% trickle) builds a queue of ~118 ships — significant but not catastrophic, because the trickle prevents full saturation.
- The convoy flush lasts 6 days — ships that accumulated during closure transit in a concentrated burst, creating a temporary supply spike at destination ports.
- The second wave arrives at day 183 (23 days after reopening) — returning long-voyage ships create a second congestion peak at loading terminals. This is the primary emerging property of the model and matches theoretical predictions.
- Full recovery takes 54 days — the system needs nearly 2 months to restabilise after a 40-day disruption. This is the normalization timeline this model was built to estimate.

#### Important caveat on metric interpretation

These metrics confirm the simulation engine mechanics are working correctly. They do not constitute a prediction of real-world normalization times for the current Hormuz disruption. Real normalization times will only be measurable once the strait reopens and simulation output can be compared against real PortWatch data as it becomes available.

#### What makes this scientifically useful

The model can be re-run as the real situation evolves:
- When real disruption duration becomes known, update `DISRUPTION_END_DAY`
- When strait reopens, compare real PortWatch daily transit recovery against the simulation's predicted 54-day normalization curve
- The second wave prediction (day 183 equivalent in real time) is testable against real AIS data approximately 3–4 weeks after reopening

---

## Barrels delivered analysis

Post-processing module: `analysis/barrels_delivered.py`. Converts the simulation's tanker transit output into daily barrels delivered at destination ports.

**Methodology:**
1. Scale raw transits to barrels using the EIA baseline (17 Mb/day ÷ 51.5 tankers/day = ~330,000 barrels effective average per transit)
2. Apply per-destination voyage lag (delta-from-baseline approach) — China/Japan: 20 days, India/regional: 6 days, Europe via Cape: 25 days
3. Apply port absorption cap at 1.2× pre-disruption baseline (20.4 Mb/day) to prevent unrealistic delivery spikes
4. Calculate Z: first day where delivered barrels ≥ 80% of baseline for 15 consecutive days (RECOVERY_CONSECUTIVE_DAYS)
5. Calculate Y: first day where cumulative deficit = 0

**Z definition:** 15 consecutive days required to filter out the convoy flush spike (days 166–172 post-sim-start, ~7 days wide) which briefly exceeds the 80% threshold but does not represent sustained recovery.

### Results

| Metric | Value |
|--------|-------|
| Pre-disruption baseline | 17 Mb/day (EIA) |
| Trickle during disruption | ~0.85 Mb/day (5%) |
| Peak cumulative deficit | 823 million barrels |
| Z — flow recovery (80%) | 58 days after reopening |
| Y — deficit fully repaid | > 300 days after reopening |

### Interpretation

**Z = 58 days** means the worst effects on consumers are functionally under control approximately 2 months after reopening. This reflects the full tanker cycle: convoy flush (6 days), followed by volatile recovery as different destination waves arrive, stabilising after the China/Japan second wave clears (~40 days after reopening).

**Y > 300 days** means strategic reserves globally will not be fully replenished within a year of reopening. The 823 Mb deficit requires sustained above-baseline delivery — constrained by port absorption capacity — to repay.

**The 823 Mb deficit in context:** global strategic petroleum reserves (IEA member countries) hold approximately 1,500 Mb. This disruption draws down roughly half of that buffer if countries choose to release reserves to compensate.

**Why Z changed from the earlier estimate of 20 days:** the original model was missing the return voyage leg — tankers teleported back from destinations instantly. With the full return voyage, discharge time at destination, and realistic repositioning time now modelled, the cycle time doubled and the recovery timeline became more realistic.
