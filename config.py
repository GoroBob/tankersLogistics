# config.py — all tunable parameters for tankersLogistics.
# This is the single source of truth. Never hardcode numbers in simulation files.

# ---------------------------------------------------------------------------
# Simulation clock
# ---------------------------------------------------------------------------
TICK_HOURS = 1          # hours per simulation tick
SIM_DAYS = 300          # total simulation duration in days

# ---------------------------------------------------------------------------
# Strait throughput
# ---------------------------------------------------------------------------
MAX_SHIPS_PER_DAY = 50  # real pre-disruption baseline Oct–Nov 2025 (IMF PortWatch)

# ---------------------------------------------------------------------------
# Loading terminals
# ---------------------------------------------------------------------------
# Combined Gulf terminal capacity — Ras Tanura (16 berths) + Kharg Island + smaller terminals
# Calibrated to produce ~50 tanker transits/day through the strait, matching IMF PortWatch baseline
MAX_SIMULTANEOUS_LOADING = 20

# ---------------------------------------------------------------------------
# Fleet
# ---------------------------------------------------------------------------
FLEET_SIZE = 300        # synthetic — real active Gulf tanker fleet ~200–300 ships

# Fleet composition (must sum to 1.0)
FLEET_COMPOSITION = {
    "VLCC":    0.40,    # 40 % of fleet
    "Suezmax": 0.35,    # 35 %
    "Aframax": 0.25,    # 25 %
}

# Loading duration in hours (min, max) per tanker type
LOADING_HOURS = {
    "VLCC":    (24, 36),
    "Suezmax": (16, 24),
    "Aframax": (10, 14),
}

# ---------------------------------------------------------------------------
# Voyage times — round-trip hours (mean); ±10 % noise applied in agent
# ---------------------------------------------------------------------------
VOYAGE_HOURS = {
    "china_japan": 960,
    "europe_cape": 1200,
    "india_regional": 300,
}
VOYAGE_NOISE = 0.10     # fractional ±noise on voyage times

# Destination probability weights (must sum to 1.0)
DESTINATION_WEIGHTS = {
    "china_japan":    0.50,
    "india_regional": 0.30,
    "europe_cape":    0.20,
}

# ---------------------------------------------------------------------------
# Strait transit
# ---------------------------------------------------------------------------
STRAIT_TRANSIT_HOURS = 8    # hours to transit the Strait of Hormuz end-to-end

# ---------------------------------------------------------------------------
# Disruption window
# Calibrated from IMF PortWatch data (portwatch.imf.org)
# Source: arrivals-of-ships_1_.csv
#   Pre-disruption baseline Oct–Nov 2025: ~50 tankers/day through Hormuz
#   Disruption onset: late November 2025 (7-day MA dropped below 50% of baseline)
#   Current level March 2026: 2–3 tankers/day (~5% of normal)
# ---------------------------------------------------------------------------
DISRUPTION_START_DAY = 120   # day the strait closes
DISRUPTION_END_DAY   = 160   # day the strait reopens

# Partial closure — ships still transiting during disruption
# Real data: ~2–3 tankers/day = ~5% of 50/day pre-disruption baseline
DISRUPTION_TRANSIT_RATE = 0.05  # fraction of MAX_SHIPS_PER_DAY still allowed during closure

# Real disruption anchor date for reference (not used in simulation clock, documentation only)
# Source: PortWatch 7-day MA fell below 50% of baseline around this date
DISRUPTION_REAL_START = "2025-11-25"  # approximate onset from PortWatch 7-day MA
