# Hormuz crude oil flow — real world anchor
# Source: US EIA, 'The Strait of Hormuz is the world's most important oil chokepoint'
# Published figure: ~17 million barrels/day of crude and petroleum products
# This is the correct baseline, NOT tanker_count x capacity
# (many tankers are product carriers, partially loaded, or returning empty)
REAL_HORMUZ_BARRELS_PER_DAY = 17_000_000  # Mb/d — EIA published figure

# Effective barrels per tanker transit (derived)
# 17 Mb/d ÷ 51.5 tankers/day = ~330,000 barrels effective average per transit
# Much lower than nameplate capacity because of product tankers, partial loads, empties
EFFECTIVE_BARRELS_PER_TRANSIT = 330_000

# Fleet composition kept for reference but not used in baseline calculation
BARRELS_PER_TANKER_NAMEPLATE = {
    "VLCC":    2_000_000,
    "Suezmax": 1_000_000,
    "Aframax":   600_000,
}

# Fleet composition (must match config.py)
FLEET_COMPOSITION = {
    "VLCC":    0.40,
    "Suezmax": 0.35,
    "Aframax": 0.25,
}

# Voyage lag in days per destination (one way, used to delay delivery curve)
VOYAGE_LAG_DAYS = {
    "china_japan":    20,
    "india_regional":  6,
    "europe_cape":    25,
}

# Destination weights (must match config.py)
DESTINATION_WEIGHTS = {
    "china_japan":    0.50,
    "india_regional": 0.30,
    "europe_cape":    0.20,
}

# Maximum barrels per day each destination can absorb (port + refinery capacity)
# Source: IEA import data estimates
PORT_ABSORPTION_BARRELS_PER_DAY = {
    "china_japan":    3_000_000,
    "india_regional": 1_000_000,
    "europe_cape":    1_500_000,
}

# Recovery threshold and consecutive days required
RECOVERY_THRESHOLD = 0.80   # 80% of pre-disruption baseline
RECOVERY_CONSECUTIVE_DAYS = 15  # 15 consecutive days filters out short convoy flush spikes from nearby destinations
