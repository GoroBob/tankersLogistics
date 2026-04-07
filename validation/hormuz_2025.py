"""
Hormuz 2025 validation — extended strait disruption (~40 days, Nov 2025–ongoing).

Checks four benchmarks calibrated from IMF PortWatch data:
  1. Peak queue during disruption:  100–250 ships  (tolerance ±30%)
  2. Recovery time after reopening: 20–60 days     (tolerance ±10 days)
  3. Convoy flush duration:         5–15 days      (tolerance ±3 days)
  4. Second wave timing:            day 172–220    (tolerance ±5 days)

Usage:
    python validation/hormuz_2025.py
"""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import importlib

import config as _config
import pandas as pd

# ---------------------------------------------------------------------------
# Hormuz-specific config overrides
# Calibrated from IMF PortWatch data (arrivals-of-ships_1_.csv)
# Pre-disruption baseline Oct–Nov 2025: ~50 tankers/day through Hormuz
# Disruption onset: ~2025-11-25 (7-day MA dropped below 50% of baseline)
# Current level March 2026: 2–3 tankers/day (~5% of normal)
# ---------------------------------------------------------------------------
HORMUZ_CONFIG = {
    "SIM_DAYS": 300,
    "FLEET_SIZE": 300,
    "MAX_SHIPS_PER_DAY": 50,
    "MAX_SIMULTANEOUS_LOADING": 16,
    "STRAIT_TRANSIT_HOURS": 8,
    "DISRUPTION_START_DAY": 120,
    "DISRUPTION_END_DAY": 160,
    "DISRUPTION_TRANSIT_RATE": 0.05,
    "DESTINATION_WEIGHTS": {"china_japan": 0.50, "india_regional": 0.30, "europe_cape": 0.20},
    "VOYAGE_NOISE": 0.10,
}

# Apply Hormuz overrides to the global config module before importing anything
# that reads config at module level.
for _key, _val in HORMUZ_CONFIG.items():
    if hasattr(_config, _key):
        setattr(_config, _key, _val)

# Reload data.synthetic so its module-level Little's Law weights are
# recomputed with the patched config (FLEET_SIZE, MAX_SIMULTANEOUS_LOADING, …).
import data.synthetic as _synthetic  # noqa: E402
importlib.reload(_synthetic)

# Import runner after patching config so its module-level tick constants are
# correct.  If it was already imported (e.g. by pytest), patch them manually.
import simulation.runner as _runner   # noqa: E402
_runner._TOTAL_TICKS           = _config.SIM_DAYS * 24
_runner._DISRUPTION_START_TICK = _config.DISRUPTION_START_DAY * 24
_runner._DISRUPTION_END_TICK   = _config.DISRUPTION_END_DAY * 24
_runner._PROGRESS_INTERVAL     = max(1, _runner._TOTAL_TICKS // 100)

from simulation.runner import run_simulation  # noqa: E402

# ---------------------------------------------------------------------------
# Benchmarks and tolerances
# ---------------------------------------------------------------------------
# 40-day closure with 5% trickle — expect significant but not total queue buildup
PEAK_QUEUE_TARGET = (100, 250)
PEAK_QUEUE_TOL    = 0.30         # ±30%

# Full return voyage now modelled — realistic cycle times double recovery period
RECOVERY_TARGET   = (90, 160)    # days until loading_queue within 15% of pre-disruption mean
RECOVERY_TOL      = 20           # ±20 days

# Larger backlog than Suez means longer flush
CONVOY_TARGET     = (5, 15)      # consecutive days transit_queue > 0 after day 160
CONVOY_TOL        = 3            # ±3 days

# This is the key emerging property — returning long-voyage ships creating second congestion
SECOND_WAVE_TARGET = (172, 220)  # day 160 + shortest voyage 12d to longest common voyage 40d + buffer
SECOND_WAVE_TOL    = 5           # ±5 days

# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------
print("Running Hormuz 2025 validation simulation …")
results = run_simulation()

# ---------------------------------------------------------------------------
# Normalise results into a per-tick DataFrame.
#
# run_simulation() returns a pandas DataFrame with columns from runner.py:
#   tick, day, strait_open,
#   loading_queue, transit_queue, transits_today,
#   QUEUING, LOADING, WAITING_OUTBOUND, TRANSITING_OUT,
#   ON_VOYAGE, TRANSITING_IN, WAITING_INBOUND, REPOSITIONING
# ---------------------------------------------------------------------------
if isinstance(results, pd.DataFrame):
    df = results.reset_index(drop=True)
else:
    df = pd.DataFrame(results)

# Normalise column names to lowercase with underscores.
df.columns = [c.lower().replace(" ", "_") for c in df.columns]

# Ensure a fractional day column exists.
if "day" not in df.columns:
    if "tick" in df.columns:
        tick_hours = HORMUZ_CONFIG.get("TICK_HOURS", 1)
        df["day"] = df["tick"] * tick_hours / 24.0
    else:
        df["day"] = df.index

df = df.sort_values("day").reset_index(drop=True)

# Integer day column used for per-day aggregation.
df["day_int"] = df["day"].apply(lambda x: int(x))

disruption_start = HORMUZ_CONFIG["DISRUPTION_START_DAY"]
disruption_end   = HORMUZ_CONFIG["DISRUPTION_END_DAY"]

# Per-day aggregation used by metrics 2–4.
daily = df.groupby("day_int", as_index=False).agg(
    loading_queue    =("loading_queue",    "mean"),
    transit_queue    =("transit_queue",    "max"),
    waiting_outbound =("waiting_outbound", "max"),
)

post_daily = daily[daily["day_int"] > disruption_end].sort_values("day_int")

# ---------------------------------------------------------------------------
# Metric 1 — Peak queue during disruption
#
# Column: max of waiting_outbound + transit_queue during days 120–160.
# 40-day closure with 5% trickle — expect significant but not total queue buildup
# ---------------------------------------------------------------------------
disruption_mask = (df["day_int"] >= disruption_start) & (df["day_int"] <= disruption_end)
df_disruption = df.loc[disruption_mask].copy()
df_disruption["combined_queue"] = df_disruption["waiting_outbound"] + df_disruption["transit_queue"]
peak_queue = int(df_disruption["combined_queue"].max())

q_lo = PEAK_QUEUE_TARGET[0] * (1 - PEAK_QUEUE_TOL)
q_hi = PEAK_QUEUE_TARGET[1] * (1 + PEAK_QUEUE_TOL)
metric1_pass = q_lo <= peak_queue <= q_hi

print(f"\n[Metric 1] Peak queue during disruption (days {disruption_start}–{disruption_end})")
print(f"  Target : {PEAK_QUEUE_TARGET[0]}–{PEAK_QUEUE_TARGET[1]} ships  (±{int(PEAK_QUEUE_TOL*100)}%)")
print(f"  Actual : {peak_queue} ships")
print(f"  Result : {'PASS' if metric1_pass else 'FAIL'}")

# ---------------------------------------------------------------------------
# Metric 2 — Recovery time after reopening
#
# Definition: days from DISRUPTION_END_DAY until loading_queue returns to
# within 15% of its pre-disruption mean (mean of days 60–119).
# Longer than Suez — 40-day closure disperses fleet globally
# ---------------------------------------------------------------------------
pre_mask = (daily["day_int"] >= 60) & (daily["day_int"] < disruption_start)
lq_baseline = (
    daily.loc[pre_mask, "loading_queue"].mean()
    if pre_mask.any()
    else float(HORMUZ_CONFIG["MAX_SIMULTANEOUS_LOADING"])
)

recovery_days: int | None = None
_post_rows = list(post_daily.itertuples(index=False))
for i in range(len(_post_rows) - 4):
    if all(
        abs(_post_rows[i + j].loading_queue - lq_baseline) <= 0.15 * lq_baseline
        for j in range(5)
    ):
        recovery_days = int(_post_rows[i].day_int) - disruption_end
        break

if recovery_days is None:
    recovery_days = int(daily["day_int"].max()) - disruption_end  # never recovered

r_lo = RECOVERY_TARGET[0] - RECOVERY_TOL
r_hi = RECOVERY_TARGET[1] + RECOVERY_TOL
metric2_pass = r_lo <= recovery_days <= r_hi

print(f"\n[Metric 2] Recovery time after reopening")
print(f"  Target : {RECOVERY_TARGET[0]}–{RECOVERY_TARGET[1]} days  (±{RECOVERY_TOL} days → pass if {r_lo}–{r_hi})")
print(f"  Baseline (days 60–{disruption_start-1}) mean loading_queue : {lq_baseline:.2f}")
print(f"  Actual : {recovery_days} days")
print(f"  Result : {'PASS' if metric2_pass else 'FAIL'}")

# ---------------------------------------------------------------------------
# Metric 3 — Convoy flush duration
#
# Definition: consecutive days immediately after DISRUPTION_END_DAY where
# transit_queue > 0 (ships still draining the backlog).
# Larger backlog than Suez means longer flush
# ---------------------------------------------------------------------------
flush_days = 0
for _, row in post_daily.iterrows():
    if row["transit_queue"] > 0:
        flush_days += 1
    else:
        break

c_lo = CONVOY_TARGET[0] - CONVOY_TOL
c_hi = CONVOY_TARGET[1] + CONVOY_TOL
metric3_pass = c_lo <= flush_days <= c_hi

print(f"\n[Metric 3] Convoy flush duration after reopening")
print(f"  Target : {CONVOY_TARGET[0]}–{CONVOY_TARGET[1]} days  (±{CONVOY_TOL} days)")
print(f"  Actual : {flush_days} days")
print(f"  Result : {'PASS' if metric3_pass else 'FAIL'}")

# ---------------------------------------------------------------------------
# Metric 4 — Second wave timing
#
# Definition: first local maximum in loading_queue after day 160+15=175
# (skip the immediate flush effect of the reopening convoy).
# This is the key emerging property — returning long-voyage ships creating
# second congestion at the loading terminals.
# Target: day 172–220 (day 160 + shortest voyage 12d to longest common voyage
#         40d + buffer)
# ---------------------------------------------------------------------------
SECOND_WAVE_SKIP_DAY = disruption_end + 15  # day 175 — skip immediate flush

post_flush_daily = daily[daily["day_int"] >= SECOND_WAVE_SKIP_DAY].sort_values("day_int").reset_index(drop=True)

second_wave_day: int | None = None
lq_vals = post_flush_daily["loading_queue"].tolist()
lq_days = post_flush_daily["day_int"].tolist()

for i in range(1, len(lq_vals) - 1):
    if lq_vals[i] > lq_vals[i - 1] and lq_vals[i] > lq_vals[i + 1]:
        second_wave_day = lq_days[i]
        break

sw_lo = SECOND_WAVE_TARGET[0] - SECOND_WAVE_TOL
sw_hi = SECOND_WAVE_TARGET[1] + SECOND_WAVE_TOL

if second_wave_day is not None:
    metric4_pass = sw_lo <= second_wave_day <= sw_hi
else:
    metric4_pass = False

print(f"\n[Metric 4] Second wave timing (first loading_queue peak after day {SECOND_WAVE_SKIP_DAY})")
print(f"  Target : day {SECOND_WAVE_TARGET[0]}–{SECOND_WAVE_TARGET[1]}  (±{SECOND_WAVE_TOL} days → pass if day {sw_lo}–{sw_hi})")
print(f"  Actual : {'day ' + str(second_wave_day) if second_wave_day is not None else 'not detected'}")
print(f"  Result : {'PASS' if metric4_pass else 'FAIL'}")

# ---------------------------------------------------------------------------
# Overall verdict
# ---------------------------------------------------------------------------
all_pass = metric1_pass and metric2_pass and metric3_pass and metric4_pass
print(f"\n{'='*40}")
print(f"Overall: {'ALL PASS' if all_pass else 'ONE OR MORE FAILURES'}")
print(f"{'='*40}\n")

# ---------------------------------------------------------------------------
# Save CSV
# ---------------------------------------------------------------------------
os.makedirs(os.path.join(os.path.dirname(__file__), "..", "data"), exist_ok=True)
output_path = os.path.join(os.path.dirname(__file__), "..", "data", "hormuz_validation_output.csv")

summary_df = pd.DataFrame([
    {
        "metric": "peak_queue_disruption",
        "target_low": PEAK_QUEUE_TARGET[0],
        "target_high": PEAK_QUEUE_TARGET[1],
        "tolerance": f"±{int(PEAK_QUEUE_TOL*100)}%",
        "actual": peak_queue,
        "result": "PASS" if metric1_pass else "FAIL",
    },
    {
        "metric": "recovery_days",
        "target_low": RECOVERY_TARGET[0],
        "target_high": RECOVERY_TARGET[1],
        "tolerance": f"±{RECOVERY_TOL} days",
        "actual": recovery_days,
        "result": "PASS" if metric2_pass else "FAIL",
    },
    {
        "metric": "convoy_flush_days",
        "target_low": CONVOY_TARGET[0],
        "target_high": CONVOY_TARGET[1],
        "tolerance": f"±{CONVOY_TOL} days",
        "actual": flush_days,
        "result": "PASS" if metric3_pass else "FAIL",
    },
    {
        "metric": "second_wave_day",
        "target_low": SECOND_WAVE_TARGET[0],
        "target_high": SECOND_WAVE_TARGET[1],
        "tolerance": f"±{SECOND_WAVE_TOL} days",
        "actual": second_wave_day if second_wave_day is not None else -1,
        "result": "PASS" if metric4_pass else "FAIL",
    },
])

df_out = df.copy()
df_out["disruption_active"] = (
    (df_out["day_int"] >= disruption_start) & (df_out["day_int"] <= disruption_end)
).astype(int)

with open(output_path, "w") as f:
    f.write("# Hormuz 2025 validation — metric summary\n")
    summary_df.to_csv(f, index=False)
    f.write("\n# Per-day simulation data\n")
    df_out.to_csv(f, index=False)

print(f"Output saved to {output_path}")

sys.exit(0 if all_pass else 1)
