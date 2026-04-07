"""simulation/runner.py — main simulation loop for tankersLogistics.

Run directly from the project root:
    python simulation/runner.py   OR   python -m simulation.runner

Or import and call from notebooks / dashboard:
    from simulation.runner import run_simulation
    df = run_simulation()

One tick = TICK_HOURS hours (default 1 h).
Total ticks = SIM_DAYS × 24.
The strait OPEN/CLOSED flag is toggled at DISRUPTION_START_DAY and
DISRUPTION_END_DAY — both sourced from config.py.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Path bootstrap — ensures project root is on sys.path when the script is
# invoked directly (python simulation/runner.py) rather than as a module.
# ---------------------------------------------------------------------------
import sys as _sys
import os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

import sys
import time
from pathlib import Path
from typing import List

import pandas as pd

import config
from simulation.environment import Environment

# ---------------------------------------------------------------------------
# Fleet generator import
# ---------------------------------------------------------------------------
# data/synthetic.py EXISTS but is NOT yet aligned with the new Tanker API.
#
# Current synthetic.py calls:
#     Tanker(name=..., capacity_dwt=..., speed_knots=..., lat=..., lon=...)
#
# The new Tanker constructor requires:
#     Tanker(tanker_id: str, tanker_type: str, destination: str, rng=None)
#   where tanker_type ∈ {"VLCC", "Suezmax", "Aframax"}  (config.LOADING_HOURS)
#         destination  ∈ {"china_japan", "europe_cape", "india_regional"}
#                                                       (config.VOYAGE_HOURS)
#
# synthetic.py also uses wrong types (Panamax, MR) and lat/lon destinations.
#
# Until synthetic.py is rewritten to match agent.py, calling run_simulation()
# will raise a TypeError.  Fix synthetic.py first, then come back here.
# ---------------------------------------------------------------------------
from data.synthetic import generate_fleet   # noqa: E402


# ---------------------------------------------------------------------------
# Paths and derived constants — all values come from config, no literals below
# ---------------------------------------------------------------------------

_OUTPUT_CSV = Path(__file__).parent.parent / "data" / "simulation_output.csv"

_TOTAL_TICKS: int = config.SIM_DAYS * 24           # one tick = TICK_HOURS = 1 h
_DISRUPTION_START_TICK: int = config.DISRUPTION_START_DAY * 24
_DISRUPTION_END_TICK: int   = config.DISRUPTION_END_DAY   * 24

# Print a progress line roughly every 1 % of total ticks
_PROGRESS_INTERVAL: int = max(1, _TOTAL_TICKS // 100)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_simulation(seed: int = 42) -> pd.DataFrame:
    """Run the full Hormuz tanker simulation and return the history.

    Parameters
    ----------
    seed : int
        RNG seed forwarded to generate_fleet() for reproducibility.

    Returns
    -------
    pd.DataFrame
        One row per tick with columns:
          tick, day, strait_open,
          loading_queue, transit_queue, transits_today,
          QUEUING, LOADING, WAITING_OUTBOUND, TRANSITING_OUT,
          ON_VOYAGE, TRANSITING_IN, WAITING_INBOUND, REPOSITIONING
        The DataFrame is also written to data/simulation_output.csv.
    """

    # ------------------------------------------------------------------
    # 1. Build the fleet
    # ------------------------------------------------------------------
    # generate_fleet() must return List[Tanker] using the new Tanker API.
    # See the import-block comment above for the required changes to synthetic.py.
    fleet = generate_fleet(n=config.FLEET_SIZE, seed=seed)

    # ------------------------------------------------------------------
    # 2. Initialise the environment
    # ------------------------------------------------------------------
    env = Environment()
    for tanker in fleet:
        env.add_tanker(tanker)

    # ------------------------------------------------------------------
    # 3. Print run header
    # ------------------------------------------------------------------
    print("tankersLogistics — starting simulation")
    print(f"  Fleet:       {config.FLEET_SIZE} tankers")
    print(f"  Duration:    {config.SIM_DAYS} days  ({_TOTAL_TICKS} ticks)")
    print(
        f"  Disruption:  day {config.DISRUPTION_START_DAY}"
        f" → {config.DISRUPTION_END_DAY}"
        f"  ({config.DISRUPTION_END_DAY - config.DISRUPTION_START_DAY} days closed)"
    )
    print()

    # ------------------------------------------------------------------
    # 4. Main loop
    # ------------------------------------------------------------------
    history: List[dict] = []
    wall_start = time.monotonic()

    for tick in range(_TOTAL_TICKS):

        # --- Disruption control (set flag BEFORE env.step() this tick) ---
        if tick == _DISRUPTION_START_TICK:
            env.strait_open = False
            print(f"\n  [day {tick // 24:>4}]  *** STRAIT CLOSED ***")

        elif tick == _DISRUPTION_END_TICK:
            env.strait_open = True
            print(f"\n  [day {tick // 24:>4}]  *** STRAIT REOPENED ***\n")

        # --- Advance the simulation by one tick ---
        env.step()

        # --- Record state for this tick ---
        stats = env.get_stats()
        stats["tick"] = tick            # 0-indexed loop variable (clearer than env._tick)
        stats["day"]  = tick / 24.0     # fractional day, useful for plotting
        history.append(stats)

        # --- Progress indicator ---
        if tick % _PROGRESS_INTERVAL == 0 or tick == _TOTAL_TICKS - 1:
            elapsed = time.monotonic() - wall_start
            _print_progress(tick, elapsed, stats)

    # ------------------------------------------------------------------
    # 5. Build DataFrame
    # ------------------------------------------------------------------
    df = pd.DataFrame(history)

    # Reorder columns for readability
    front_cols = ["tick", "day", "strait_open",
                  "loading_queue", "transit_queue", "transits_today"]
    state_cols = [c for c in df.columns if c not in front_cols]
    df = df[front_cols + state_cols]

    # ------------------------------------------------------------------
    # 6. Save to CSV
    # ------------------------------------------------------------------
    _OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(_OUTPUT_CSV, index=False)

    elapsed_total = time.monotonic() - wall_start
    print(f"\n  Saved → {_OUTPUT_CSV.resolve()}")
    print(
        f"  Done in {elapsed_total:.1f}s"
        f"  |  {_TOTAL_TICKS:,} ticks"
        f"  |  {config.FLEET_SIZE} tankers"
    )

    return df


# ---------------------------------------------------------------------------
# Progress display
# ---------------------------------------------------------------------------

def _print_progress(tick: int, elapsed: float, stats: dict) -> None:
    """Print a single progress line to stdout."""
    pct    = (tick + 1) / _TOTAL_TICKS * 100
    day    = tick // 24
    filled = int(30 * pct / 100)
    bar    = "█" * filled + "░" * (30 - filled)

    queuing   = stats.get("QUEUING", 0)
    on_voyage = stats.get("ON_VOYAGE", 0)
    t_q       = stats.get("transit_queue", 0)
    l_q       = stats.get("loading_queue", 0)
    open_str  = "OPEN  " if stats.get("strait_open") else "CLOSED"

    print(
        f"  [{bar}] {pct:5.1f}%"
        f"  day {day:>4}"
        f"  strait={open_str}"
        f"  load_q={l_q:>3}"
        f"  trans_q={t_q:>3}"
        f"  queuing={queuing:>3}"
        f"  on_voyage={on_voyage:>3}"
        f"  ({elapsed:.1f}s)",
        flush=True,
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    df = run_simulation()
    print()
    print("Last 5 rows of history:")
    print(df.tail(5).to_string(index=False))
    sys.exit(0)
