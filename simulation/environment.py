"""simulation/environment.py — bottleneck enforcement and state-transition orchestration.

The Environment owns two queues (per CLAUDE.md spec):
  loading_queue  — QUEUING tankers waiting for a free loading berth
  transit_queue  — WAITING_OUTBOUND tankers waiting to enter the strait outbound

A third internal queue (_transit_in_queue) handles the inbound leg when the
strait is closed; it is an implementation detail, not a named spec queue.

Design contract with agent.py
------------------------------
- The agent's step() is a pure timer machine: it decrements countdown_timer
  each tick and fires the transition when it hits zero.
- The environment's job is to SET those timers at the right moment:
    QUEUING           → start_loading()      sets loading timer
    WAITING_OUTBOUND  → (environment only)   transitions to TRANSITING_OUT, sets timer
    WAITING_INBOUND   → (environment only)   transitions to TRANSITING_IN, sets timer
- All other transitions (LOADING→TRANSITING_OUT, ON_VOYAGE→TRANSITING_IN,
  TRANSITING_IN→REPOSITIONING, REPOSITIONING→QUEUING) are fired inside
  agent.step() when the timer expires.

Waiting states replace the old park-timer sentinel
----------------------------------------------------
When a tanker cannot enter the strait (closed or daily cap hit), it is placed
in WAITING_OUTBOUND or WAITING_INBOUND rather than the transit state with a
large sentinel timer. agent.step() has no transition logic for these states,
so they sit inert until the environment admits them.
"""

from __future__ import annotations

from collections import deque
from typing import Deque, Dict, List

import config
from simulation.agent import Tanker, TankerStatus



class Environment:
    """Manages the fleet, enforces the two physical bottlenecks, and drives
    all environment-controlled state transitions.

    Attributes set externally by runner.py
    ---------------------------------------
    strait_open : bool
        Set to False on DISRUPTION_START_DAY, True on DISRUPTION_END_DAY.
    """

    def __init__(self) -> None:
        self.tankers: List[Tanker] = []

        # ------------------------------------------------------------------
        # The two spec-defined queues
        # ------------------------------------------------------------------
        self.loading_queue: Deque[Tanker] = deque()   # QUEUING, waiting for berth
        self.transit_queue: Deque[Tanker] = deque()   # WAITING_OUTBOUND, waiting for strait

        # Internal inbound holding queue (used when strait is closed)
        self._transit_in_queue: Deque[Tanker] = deque()

        # ------------------------------------------------------------------
        # Counters
        # ------------------------------------------------------------------
        self._loading_count: int = 0    # tankers currently occupying a berth
        self._transits_today: int = 0   # outbound transits admitted in current day
        self._daily_cap: int = config.MAX_SHIPS_PER_DAY  # effective cap for current day
        self._tick: int = 0             # total ticks elapsed

        # ------------------------------------------------------------------
        # External control (set by runner.py)
        # ------------------------------------------------------------------
        self.strait_open: bool = True

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def add_tanker(self, tanker: Tanker) -> None:
        """Register a tanker. Tankers starting in QUEUING are placed in the
        loading_queue immediately so they are eligible for berth admission."""
        self.tankers.append(tanker)
        if tanker.status == TankerStatus.QUEUING:
            self.loading_queue.append(tanker)

    # ------------------------------------------------------------------
    # Main simulation tick
    # ------------------------------------------------------------------

    def step(self) -> None:
        """Advance the environment by one simulation tick.

        Two-phase design
        ----------------
        Phase A  Resolve queues — call agent helpers that SET timers.
                 Runs BEFORE agent.step() so that any tanker admitted this
                 tick has a timer > 0 when step() executes, preventing
                 spurious auto-transitions.

        Phase B  Advance tankers — call tanker.step() for every vessel.
                 Watch prev→next status pairs to detect new arrivals in
                 each queue and enqueue or admit them immediately.
        """

        # --- Reset daily strait counter at the start of each new 24-tick day ---
        if self._tick % 24 == 0:
            self._transits_today = 0
            self._daily_cap = (config.MAX_SHIPS_PER_DAY if self.strait_open
                               else int(config.MAX_SHIPS_PER_DAY * config.DISRUPTION_TRANSIT_RATE))

        # ==================================================================
        # PHASE A — admit from queues, setting timers before step() runs
        # ==================================================================

        # Bottleneck 1: loading berths
        # Admit as many QUEUING tankers as free berths allow.
        while (self._loading_count < config.MAX_SIMULTANEOUS_LOADING
               and self.loading_queue):
            tanker = self.loading_queue.popleft()
            tanker.start_loading()          # QUEUING → LOADING, timer = loading_hours
            self._loading_count += 1

        # Bottleneck 2: strait outbound throughput
        # Admit queued WAITING_OUTBOUND tankers up to today's remaining allowance.
        # During disruption, _daily_cap = int(MAX_SHIPS_PER_DAY * DISRUPTION_TRANSIT_RATE)
        # so a trickle of ~2–3 ships/day still passes even when the strait is "closed".
        while (self._transits_today < self._daily_cap
               and self.transit_queue):
            tanker = self.transit_queue.popleft()
            tanker.start_transit_out(config.STRAIT_TRANSIT_HOURS)
            self._transits_today += 1

        # Strait inbound: admit held WAITING_INBOUND tankers, shared daily cap with outbound.
        while (self._transits_today < self._daily_cap
               and self._transit_in_queue):
            tanker = self._transit_in_queue.popleft()
            tanker.start_transit_in(config.STRAIT_TRANSIT_HOURS)
            self._transits_today += 1

        # ==================================================================
        # PHASE B — advance every tanker, detect and handle transitions
        # ==================================================================

        for tanker in self.tankers:
            prev = tanker.status
            # Waiting tankers have no active timer — skip step() entirely.
            if prev in (TankerStatus.WAITING_OUTBOUND, TankerStatus.WAITING_INBOUND):
                continue
            tanker.step()
            nxt = tanker.status

            if prev == nxt:
                continue    # no state change this tick; nothing to orchestrate

            # --------------------------------------------------------------
            # LOADING → TRANSITING_OUT
            # Loading is complete. Free the berth and try to send the tanker
            # through the strait. If at capacity or closed, park in queue.
            # --------------------------------------------------------------
            if prev == TankerStatus.LOADING and nxt == TankerStatus.WAITING_OUTBOUND:
                self._loading_count -= 1
                self._admit_or_queue_outbound(tanker)

            # --------------------------------------------------------------
            # RETURNING → WAITING_INBOUND
            # Return voyage complete. Admit inbound if the daily cap allows;
            # otherwise hold in the inbound queue.
            # --------------------------------------------------------------
            elif prev == TankerStatus.RETURNING and nxt == TankerStatus.WAITING_INBOUND:
                if self._transits_today < self._daily_cap:
                    tanker.start_transit_in(config.STRAIT_TRANSIT_HOURS)
                    self._transits_today += 1
                else:
                    self._transit_in_queue.append(tanker)

            # --------------------------------------------------------------
            # REPOSITIONING → QUEUING
            # Tanker has returned to the terminal approach. Join the loading
            # queue for the next voyage.
            # --------------------------------------------------------------
            elif prev == TankerStatus.REPOSITIONING and nxt == TankerStatus.QUEUING:
                self.loading_queue.append(tanker)

            # TRANSITING_OUT → ON_VOYAGE and TRANSITING_IN → REPOSITIONING
            # are fully agent-driven (timer expiry); no environment action needed.

        self._tick += 1

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _admit_or_queue_outbound(self, tanker: Tanker) -> None:
        """Try to admit a freshly TRANSITING_OUT tanker to the strait.

        If the strait is open and today's cap has not been reached, call
        start_transit_out() immediately. Otherwise, set status to
        WAITING_OUTBOUND and enqueue; agent.step() has no transition logic
        for that state, so the tanker sits inert until admitted.
        """
        if self._transits_today < self._daily_cap:
            tanker.start_transit_out(config.STRAIT_TRANSIT_HOURS)
            self._transits_today += 1
        else:
            tanker.status = TankerStatus.WAITING_OUTBOUND
            self.transit_queue.append(tanker)

    # ------------------------------------------------------------------
    # Observability
    # ------------------------------------------------------------------

    def get_stats(self) -> Dict:
        """Return a snapshot of the current simulation state.

        Called by runner.py every tick to build the history record.

        Returns
        -------
        dict with keys:
            tick, strait_open, loading_queue, transit_queue, transits_today,
            QUEUING, LOADING, WAITING_OUTBOUND, TRANSITING_OUT, ON_VOYAGE,
            TRANSITING_IN, WAITING_INBOUND, REPOSITIONING
        """
        from collections import Counter
        counts: Counter = Counter(t.status for t in self.tankers)
        return {
            "tick": self._tick,
            "strait_open": self.strait_open,
            "loading_queue": len(self.loading_queue),
            "transit_queue": len(self.transit_queue),
            "transits_today": self._transits_today,
            # One entry per state — exactly the names from TankerStatus
            **{s.name: counts.get(s, 0) for s in TankerStatus},
        }
