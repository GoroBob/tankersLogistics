"""data/synthetic.py — generates a realistic starting fleet for tankersLogistics.

The fleet is spread across 5 of the 6 TankerStatus states to approximate a
pre-disruption steady state.  LOADING is intentionally excluded (see note
below).

Timers for non-ON_VOYAGE states are randomised within the expected range.
ON_VOYAGE timers are assigned differently: within each destination bucket,
timers are evenly spaced across the full round-trip window so that ships
arrive back at a constant rate from tick 0.  Random uniform timers produce
a burst of returning ships in the first 40-50 days (half-trip clustering);
evenly-spaced timers give a true steady-state fleet from the start.

Why LOADING is excluded from starting states
--------------------------------------------
Environment._loading_count starts at 0 and is only incremented through
Environment.start_loading().  If tankers were constructed directly in LOADING,
the environment would never know berths are occupied and would over-admit from
the loading_queue on the first tick.  Starting those tankers in QUEUING instead
is correct: the environment admits up to MAX_SIMULTANEOUS_LOADING of them on
tick 1, and the rest wait their turn in the loading_queue.

Starting-state proportions
---------------------------
Computed dynamically from config.py via Little's Law (see _STATE_WEIGHTS below).
Loading berths are the binding bottleneck:

  λ = MAX_SIMULTANEOUS_LOADING / avg_loading_hours
  N_state = λ × avg_time_in_state

For default config values this makes QUEUING the dominant state (~68 %) because
the 5-berth terminal cannot keep up with 300 ships cycling; ON_VOYAGE drops to
~31 %.  The old hardcoded 75 % ON_VOYAGE was above equilibrium and caused the
loading queue to drift upward for the first 90 days of every run.
"""

from __future__ import annotations

import random
from collections import Counter
from typing import Dict, List

import config
from simulation.agent import Tanker, TankerStatus


# ---------------------------------------------------------------------------
# Equilibrium state counts — derived from config.py, not hardcoded
# ---------------------------------------------------------------------------
# Little's Law:  N_state = λ × avg_time_in_state
# Throughput λ is bottlenecked at the loading berths.

# Fleet-composition-weighted mean loading duration (average of min and max per type)
_avg_loading_hours: float = sum(
    (lo + hi) / 2 * w
    for (lo, hi), w in zip(
        config.LOADING_HOURS.values(),
        config.FLEET_COMPOSITION.values(),
    )
)

# Destination-weighted mean one-way voyage hours.
# agent.py sets ON_VOYAGE countdown = round_trip_hours // 2 on entry, so the
# time a ship actually spends in ON_VOYAGE is the one-way leg, not the full trip.
_avg_one_way_hours: float = sum(
    config.VOYAGE_HOURS[d] / 2 * config.DESTINATION_WEIGHTS[d]
    for d in config.VOYAGE_HOURS
)

_throughput: float = config.MAX_SIMULTANEOUS_LOADING / _avg_loading_hours  # ships/hour

# Little's Law counts for each state that appears in _STATE_WEIGHTS.
# LOADING ships are intentionally started as QUEUING (see module docstring),
# so their steady-state count (= MAX_SIMULTANEOUS_LOADING) is folded into
# _N_queuing rather than given its own weight.
_N_on_voyage:     float = _throughput * _avg_one_way_hours
_N_transit_out:   float = _throughput * config.STRAIT_TRANSIT_HOURS
_N_transit_in:    float = _throughput * config.STRAIT_TRANSIT_HOURS
_N_repositioning: float = max(1.0, _throughput * 1.0)   # 1 h repositioning leg
_N_queuing:       float = max(
    1.0,
    config.FLEET_SIZE - _N_on_voyage - _N_transit_out - _N_transit_in - _N_repositioning,
)

# Build normalised weights (guaranteed to sum to 1.0; LOADING absent by design)
_raw: Dict[TankerStatus, float] = {
    TankerStatus.QUEUING:        _N_queuing,
    TankerStatus.TRANSITING_OUT: _N_transit_out,
    TankerStatus.ON_VOYAGE:      _N_on_voyage,
    TankerStatus.TRANSITING_IN:  _N_transit_in,
    TankerStatus.REPOSITIONING:  _N_repositioning,
}
_STATE_WEIGHTS: Dict[TankerStatus, float] = {
    s: n / sum(_raw.values()) for s, n in _raw.items()
}

# All valid destinations (keys from config.VOYAGE_HOURS)
_DESTINATIONS: List[str] = list(config.VOYAGE_HOURS.keys())

# Tanker types and composition weights from config.FLEET_COMPOSITION
_TYPES:   List[str]   = list(config.FLEET_COMPOSITION.keys())
_WEIGHTS: List[float] = list(config.FLEET_COMPOSITION.values())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_fleet(
    n: int = config.FLEET_SIZE,
    seed: int = 42,
) -> List[Tanker]:
    """Return *n* Tanker objects in a realistic pre-disruption starting state.

    Parameters
    ----------
    n : int
        Total fleet size.  Defaults to config.FLEET_SIZE.
    seed : int
        Top-level RNG seed for full reproducibility.

    Returns
    -------
    List[Tanker]
        Ready to be passed to Environment.add_tanker().
        Types follow config.FLEET_COMPOSITION (VLCC 40 %, Suezmax 35 %,
        Aframax 25 %).  Destinations are drawn equally from config.VOYAGE_HOURS.
    """
    rng = random.Random(seed)

    # Assign one starting state to each of the n tanker slots
    states: List[TankerStatus] = _assign_states(n, _STATE_WEIGHTS, rng)

    fleet: List[Tanker] = []
    for i, status in enumerate(states):
        tanker_type = rng.choices(_TYPES, weights=_WEIGHTS, k=1)[0]
        destination = rng.choices(
            _DESTINATIONS,
            weights=[config.DESTINATION_WEIGHTS[d] for d in _DESTINATIONS],
            k=1,
        )[0]

        # Give each tanker its own sub-RNG so the fleet-level seed controls
        # everything deterministically without coupling tanker internals to
        # the fleet iteration order.
        tanker_rng = random.Random(rng.randint(0, 2**32))

        # --- Constructor call (must match agent.py Tanker.__init__ exactly) ---
        tanker = Tanker(
            tanker_id   = f"{tanker_type}-{i + 1:04d}",
            tanker_type = tanker_type,
            destination = destination,
            rng         = tanker_rng,
        )

        # Override default QUEUING state with the assigned starting state and
        # a randomised mid-progress timer.
        _set_starting_state(tanker, status, rng)

        fleet.append(tanker)

    # ------------------------------------------------------------------
    # Steady-state ON_VOYAGE timer assignment
    # ------------------------------------------------------------------
    # Goal: combined return rate of all ON_VOYAGE ships == λ (loading throughput).
    #
    # Per-destination grouping over each ship's own R produces the wrong total
    # return rate because DESTINATION_WEIGHTS ≠ equilibrium voyage weights
    # (which are proportional to dest_weight × voyage_hours).  The imbalance
    # is largest for india_regional (short voyages, high weight) and would
    # cause the loading queue to grow even with the correct N_ON_VOYAGE.
    #
    # The correct approach: space ALL ON_VOYAGE ships globally over the window
    # [1, avg_one_way_hours].  Then:
    #
    #   return_rate = N_ov / avg_one_way_hours = λ  (exactly, by construction)
    #
    # Ships with short voyages may receive an initial timer above their normal
    # R/2.  That is an initialisation artefact only; from their second cycle
    # agent.step() resets the timer to the correct R/2.
    ov_ships = [t for t in fleet if t.status == TankerStatus.ON_VOYAGE]
    N_ov = len(ov_ships)
    if N_ov > 0:
        slot = _avg_one_way_hours / N_ov
        for i, tanker in enumerate(ov_ships):
            base   = (i + 1) / N_ov * _avg_one_way_hours
            jitter = rng.uniform(-slot * 0.5, slot * 0.5)
            tanker.countdown_timer = max(1, round(base + jitter))

    return fleet


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _assign_states(
    n: int,
    weights: Dict[TankerStatus, float],
    rng: random.Random,
) -> List[TankerStatus]:
    """Distribute n slots across states by weight, returning a shuffled list.

    Each state gets floor(n * weight) slots.  The remainder (due to flooring)
    is filled by weighted random draws until the list is exactly length n.
    The result is shuffled so tanker IDs are not sorted by state.
    """
    states_list = list(weights.keys())
    w_list      = list(weights.values())

    counts: Dict[TankerStatus, int] = {s: int(n * w) for s, w in weights.items()}

    # Top up rounding shortfall
    for _ in range(n - sum(counts.values())):
        pick = rng.choices(states_list, weights=w_list, k=1)[0]
        counts[pick] += 1

    result: List[TankerStatus] = []
    for state, count in counts.items():
        result.extend([state] * count)

    rng.shuffle(result)
    return result


def _set_starting_state(
    tanker: Tanker,
    status: TankerStatus,
    rng: random.Random,
) -> None:
    """Mutate tanker to the given starting state with a plausible timer.

    Sets .status, .cargo, and .countdown_timer to values consistent with
    what agent.step() and environment.py expect for that state.

    QUEUING is a no-op: the Tanker constructor already sets
      status=QUEUING, cargo="empty", countdown_timer=0.
    """

    if status == TankerStatus.QUEUING:
        # Constructor default — nothing to change.
        return

    if status == TankerStatus.TRANSITING_OUT:
        # Outbound through the strait; cargo is loaded.
        # Timer: random position within the 8 h crossing.
        tanker.status          = TankerStatus.TRANSITING_OUT
        tanker.cargo           = "loaded"
        tanker.countdown_timer = rng.randint(1, config.STRAIT_TRANSIT_HOURS)

    elif status == TankerStatus.ON_VOYAGE:
        # On the outbound delivery leg; cargo is loaded.
        # Timer is set to a placeholder here; generate_fleet() overwrites it
        # with an evenly-spaced value after the full fleet is built.
        tanker.status          = TankerStatus.ON_VOYAGE
        tanker.cargo           = "loaded"
        tanker.countdown_timer = max(1, tanker.round_trip_hours)

    elif status == TankerStatus.TRANSITING_IN:
        # Returning through the strait empty after delivery.
        # Timer: random position within the 8 h crossing.
        tanker.status          = TankerStatus.TRANSITING_IN
        tanker.cargo           = "empty"
        tanker.countdown_timer = rng.randint(1, config.STRAIT_TRANSIT_HOURS)

    elif status == TankerStatus.REPOSITIONING:
        # Approaching the loading terminal, cargo empty.
        # agent.py always sets this timer to 1, so mirror that.
        tanker.status          = TankerStatus.REPOSITIONING
        tanker.cargo           = "empty"
        tanker.countdown_timer = 1


# ---------------------------------------------------------------------------
# Smoke test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    fleet = generate_fleet()
    counts = Counter(t.status.name for t in fleet)
    print(f"Fleet of {len(fleet)} tankers  (seed=42)\n")
    for state in TankerStatus:
        n = counts.get(state.name, 0)
        bar = "█" * (n // 3)
        print(f"  {state.name:<20} {n:>4}  ({n / len(fleet) * 100:4.1f} %)  {bar}")
    print()
    print("First 5 tankers:")
    for t in fleet[:5]:
        print(" ", t)
