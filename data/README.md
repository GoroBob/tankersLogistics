# Data sources

This folder contains data files used to calibrate and validate the simulation. No data files are committed to the repository — download them fresh using the instructions below. URLs may change as providers update their platforms.

---

## IMF PortWatch — Strait of Hormuz transit data

**What it is:** Daily vessel arrival counts through the Strait of Hormuz, broken down by vessel type (tanker, container, dry bulk, etc.). Built by the IMF and Oxford University using satellite AIS data.

**Used for:** Calibrating `MAX_SHIPS_PER_DAY` and `DISRUPTION_TRANSIT_RATE` in `config.py`.

**How to download:**

1. Go to: `https://portwatch.imf.org/pages/cb5856222a5b4105adc6ee7e880a1730`
2. You will see a chart of daily transit calls for the Strait of Hormuz
3. Look for a Download button (usually top right of the chart panel)
4. Download as CSV
5. Save as `data/arrivals-of-ships_1_.csv`

A second file with cargo volume (in tonnes) is available on the same page. Save it as `data/chart.csv` if you want the volume data alongside the ship counts.

**Warning:** This URL was valid as of April 2026. IMF PortWatch may reorganise their pages. If the link is broken, go to `https://portwatch.imf.org` and search for "Strait of Hormuz" or "Hormuz" in their disruption monitor.

**Fields used in this project:**

| Column | Used for |
|--------|---------|
| `DateTime` | Date index |
| `Tanker` | Daily tanker arrivals — primary calibration input |
| `7-day Moving Average` | Smoothed baseline for disruption onset detection |
| `Prior Year: 7-day Moving Average` | Comparison against pre-disruption normal |

---

## AIS vessel tracking data (optional — not required to run the simulation)

**What it is:** Per-vessel position data from the Automatic Identification System. Allows tracking individual tankers rather than aggregate counts.

**Used for:** Replacing the synthetic fleet in `data/synthetic.py` with real vessel positions. Not implemented in v1 — the interface is ready in `data/ais_loader.py`.

**Providers:**

- MarineTraffic: `https://www.marinetraffic.com/en/ais-api-services` — most
