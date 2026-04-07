"""simulation/agent.py — Tanker agent for tankersLogistics.

Each Tanker is a self-contained state machine. It knows its own type, cargo
state, and countdown timer. It does NOT know about queues, berth capacity, or
other vessels — that is environment.py's responsibility.

State machine (linear cycle):
    QUEUING → LOADING → WAITING_OUTBOUND → TRANSITING_OUT → ON_VOYAGE
            → DISCHARGING → RETURNING → WAITING_INBOUND → TRANSITING_IN
            → REPOSITIONING → QUEUING …

Timer-based transitions (driven by step()):
    LOADING        → WAITING_OUTBOUND  (loading complete)
    TRANSITING_OUT → ON_VOYAGE         (strait cleared outbound)
    ON_VOYAGE      → DISCHARGING       (outbound voyage complete; timer = discharge_hours)
    DISCHARGING    → RETURNING         (discharge complete; cargo emptied; timer = round_trip_hours // 2)
    RETURNING      → WAITING_INBOUND   (return voyage complete)
    TRANSITING_IN  → REPOSITIONING     (strait cleared inbound)
    REPOSITIONING  → QUEUING

Environment-driven transitions (no timer):
    QUEUING          → LOADING          via start_loading()
    WAITING_OUTBOUND → TRANSITING_OUT   via start_transit_out()
    WAITING_INBOUND  → TRANSITING_IN    via start_transit_in()
"""

from __future__ import annotations

import random
from enum import Enum, auto
from typing import Optional

import config


# ---------------------------------------------------------------------------
# Status enum — 8 states (6 from CLAUDE.md + WAITING_OUTBOUND, WAITING_INBOUND)
# ---------------------------------------------------------------------------

class TankerStatus(Enum):
    QUEUING           = auto()   # waiting at terminal for a berth
    LOADING           = auto()   # occupying a berth; countdown_timer > 0
    WAITING_OUTBOUND  = auto()   # queued at strait entrance, waiting to transit out
    TRANSITING_OUT    = auto()   # moving through strait outbound (loaded)
    ON_VOYAGE         = auto()   # long-haul to destination; off-map
    DISCHARGING       = auto()   # at destination port, unloading cargo
    RETURNING         = auto()   # return voyage leg, empty tanker sailing back to Hormuz
    WAITING_INBOUND   = auto()   # queued at strait entrance, waiting to transit in
    TRANSITING_IN     = auto()   # returning through strait empty
    REPOSITIONING     = auto()   # steaming from strait exit back to terminal


# ---------------------------------------------------------------------------
# Tanker class
# ---------------------------------------------------------------------------

class Tanker:
    """A single crude-oil tanker agent.

    Parameters
    ----------
    tanker_id : str
        Unique identifier (e.g. 'VLCC-001').
    tanker_type : str
        One of 'VLCC', 'Suezmax', 'Aframax'.
    destination : str
        Key into config.VOYAGE_HOURS (e.g. 'china_japan').
    rng : random.Random, optional
        Seeded RNG for reproducibility. Uses module-level random if omitted.
    """

    def __init__(
        self,
        tanker_id: str,
        tanker_type: str,
        destination: str,
        rng: Optional[random.Random] = None,
    ) -> None:
        if tanker_type not in config.LOADING_HOURS:
            raise ValueError(f"Unknown tanker_type {tanker_type!r}. "
                             f"Must be one of {list(config.LOADING_HOURS)}")
        if destination not in config.VOYAGE_HOURS:
            raise ValueError(f"Unknown destination {destination!r}. "
                             f"Must be one of {list(config.VOYAGE_HOURS)}")

        self._rng = rng or random

        # --- Identity ---
        self.id: str = tanker_id
        self.tanker_type: str = tanker_type
        self.destination: str = destination

        # --- State ---
        self.status: TankerStatus = TankerStatus.QUEUING
        self.cargo: str = "empty"          # "empty" | "loaded"
        self.countdown_timer: int = 0      # ticks remaining in current state

        # --- Pre-computed durations drawn from config ---
        # Loading hours: a random integer within the type's (min, max) range.
        lo, hi = config.LOADING_HOURS[tanker_type]
        self.loading_hours: int = self._rng.randint(lo, hi)

        # Round-trip voyage hours: mean from config ±VOYAGE_NOISE.
        mean_hours = config.VOYAGE_HOURS[destination]
        noise = self._rng.uniform(-config.VOYAGE_NOISE, config.VOYAGE_NOISE)
        self.round_trip_hours: int = round(mean_hours * (1 + noise))

        # Discharge hours: fixed at 36 h for all tanker types (simplification).
        self.discharge_hours: int = 36

    # ------------------------------------------------------------------
    # Core simulation method
    # ------------------------------------------------------------------

    def step(self) -> None:
        """Advance this tanker by one simulation tick (TICK_HOURS hours).

        Timer-based transitions:
          LOADING        →  WAITING_OUTBOUND  when timer reaches 0
          TRANSITING_OUT →  ON_VOYAGE         when timer reaches 0
          ON_VOYAGE      →  DISCHARGING       when timer reaches 0 (timer = discharge_hours)
          DISCHARGING    →  RETURNING         when timer reaches 0 (timer = round_trip_hours // 2)
          RETURNING      →  WAITING_INBOUND   when timer reaches 0
          TRANSITING_IN  →  REPOSITIONING     when timer reaches 0
          REPOSITIONING  →  QUEUING           when timer reaches 0

        Environment-driven (no timer, step() does nothing):
          QUEUING          — environment calls start_loading()
          WAITING_OUTBOUND — environment calls start_transit_out()
          WAITING_INBOUND  — environment calls start_transit_in()
        """
        if self.status in (
            TankerStatus.QUEUING,
            TankerStatus.WAITING_OUTBOUND,
            TankerStatus.WAITING_INBOUND,
        ):
            # Environment drives these transitions; nothing to do here.
            return

        # Decrement the timer; if still counting down, nothing else to do.
        if self.countdown_timer > 0:
            self.countdown_timer -= config.TICK_HOURS
            return

        # Timer has expired — execute the state transition.
        if self.status == TankerStatus.LOADING:
            # Berth work is done; tanker is loaded and joins the outbound strait queue.
            self.cargo = "loaded"
            self._enter(TankerStatus.WAITING_OUTBOUND)

        elif self.status == TankerStatus.TRANSITING_OUT:
            # Cleared the strait outbound; now on the open ocean.
            self._enter(TankerStatus.ON_VOYAGE)
            # Use half the round-trip hours for the outbound leg.
            self.countdown_timer = self.round_trip_hours // 2

        elif self.status == TankerStatus.ON_VOYAGE:
            # Arrived at destination; begin discharging cargo.
            self._enter(TankerStatus.DISCHARGING)
            self.countdown_timer = self.discharge_hours

        elif self.status == TankerStatus.DISCHARGING:
            # Discharge complete; cargo emptied; begin return voyage.
            self.cargo = "empty"
            self._enter(TankerStatus.RETURNING)
            self.countdown_timer = self.round_trip_hours // 2

        elif self.status == TankerStatus.RETURNING:
            # Return voyage complete; join the inbound strait queue.
            self._enter(TankerStatus.WAITING_INBOUND)

        elif self.status == TankerStatus.TRANSITING_IN:
            # Cleared the strait inbound; repositioning to the loading terminal.
            self._enter(TankerStatus.REPOSITIONING)
            # ~24 h sailing time from Hormuz strait exit to Ras Tanura / Kharg Island.
            self.countdown_timer = 24

        elif self.status == TankerStatus.REPOSITIONING:
            # Back at the terminal approach; join the loading queue.
            self._enter(TankerStatus.QUEUING)

    # ------------------------------------------------------------------
    # Environment-facing helpers
    # Called by environment.py to drive transitions it controls.
    # ------------------------------------------------------------------

    def start_loading(self) -> None:
        """Environment calls this when a berth opens for this tanker.

        Transitions QUEUING → LOADING and arms the countdown timer with
        the pre-computed loading_hours for this vessel type.
        """
        assert self.status == TankerStatus.QUEUING, (
            f"{self.id}: start_loading() called but status is {self.status.name}"
        )
        self._enter(TankerStatus.LOADING)
        self.countdown_timer = self.loading_hours

    def start_transit_out(self, transit_hours: int) -> None:
        """Environment calls this when the strait admits the tanker outbound.

        Transitions WAITING_OUTBOUND → TRANSITING_OUT and arms the timer.
        """
        assert self.status == TankerStatus.WAITING_OUTBOUND, (
            f"{self.id}: start_transit_out() called but status is {self.status.name}"
        )
        self._enter(TankerStatus.TRANSITING_OUT)
        self.countdown_timer = transit_hours

    def start_transit_in(self, transit_hours: int) -> None:
        """Environment calls this when the strait admits the tanker inbound.

        Transitions WAITING_INBOUND → TRANSITING_IN and arms the timer.
        """
        assert self.status == TankerStatus.WAITING_INBOUND, (
            f"{self.id}: start_transit_in() called but status is {self.status.name}"
        )
        self._enter(TankerStatus.TRANSITING_IN)
        self.countdown_timer = transit_hours

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _enter(self, new_status: TankerStatus) -> None:
        """Transition to a new status and reset the timer to 0."""
        self.status = new_status
        self.countdown_timer = 0

    # ------------------------------------------------------------------
    # Debug
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"Tanker(id={self.id!r}, type={self.tanker_type}, "
            f"status={self.status.name}, cargo={self.cargo}, "
            f"timer={self.countdown_timer}h, dest={self.destination!r})"
        )
