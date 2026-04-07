"""analysis/barrels_delivered.py — Convert tanker flow to barrels delivered at destination ports.

Four functions in sequence:
  1. tankers_to_barrels(df)               → daily barrels leaving Hormuz
  2. apply_voyage_lag(series)             → barrels arriving at destination ports (lagged by route)
  3. apply_absorption_cap(series,baseline)→ barrels capped at 1.2× pre-disruption baseline
  4. calculate_Z(series, baseline)        → first day delivered >= 80% of baseline for 5 consecutive days
"""

from __future__ import annotations

import pandas as pd

from analysis.config_barrels import (
    DESTINATION_WEIGHTS,
    REAL_HORMUZ_BARRELS_PER_DAY,
    RECOVERY_CONSECUTIVE_DAYS,
    RECOVERY_THRESHOLD,
    VOYAGE_LAG_DAYS,
)

import config as _cfg


# Shape from simulation (transit ratios), scale from real EIA data (17 Mb/day)
# This separates the simulation's job (reproducing dynamics) from the real-world anchor (absolute scale)
def tankers_to_barrels(df: pd.DataFrame) -> pd.Series:
    """Convert simulation output to daily barrels leaving Hormuz.

    Uses transit *ratios* (relative to pre-disruption mean) scaled by the
    EIA real-world anchor (REAL_HORMUZ_BARRELS_PER_DAY = 17 Mb/d).  This
    separates the simulation's responsibility — reproducing queue dynamics
    and disruption shape — from absolute scale, which is pinned to real data.

    Parameters
    ----------
    df : DataFrame
        Simulation output with at least columns ``day`` (fractional) and
        ``transits_today`` (integer count of outbound transits per tick).

    Returns
    -------
    pd.Series
        Daily total barrels, indexed by integer day number.
    """
    work = df.copy()
    work["day_int"] = work["day"].apply(int)
    # transits_today is a running counter that resets each day; take the max
    # per day to get the actual number of transits that occurred that day.
    daily_count = work.groupby("day_int")["transits_today"].max()

    # Pre-disruption mean transit rate (days 60 to DISRUPTION_START_DAY-1)
    pre_mask = (daily_count.index >= 60) & (daily_count.index < _cfg.DISRUPTION_START_DAY)
    pre_disruption_mean_transits = float(daily_count.loc[pre_mask].mean())

    # Ratio: how each day compares to the pre-disruption steady state
    ratio = daily_count / pre_disruption_mean_transits

    # Scale by real-world EIA anchor — baseline days will average exactly 17 Mb/d
    daily = ratio * REAL_HORMUZ_BARRELS_PER_DAY
    return daily


def apply_voyage_lag(barrels_series: pd.Series) -> pd.Series:
    """Apply per-destination voyage lags via a delta-from-baseline approach.

    Rather than shifting the raw series (which creates a ramp from 0 at the
    start and bleeds the disruption signal into the pre-disruption period),
    this function:
      1. Computes the pre-disruption baseline mean from ``barrels_series``.
      2. Computes the delta: how much each day deviates from that baseline.
      3. Shifts the *delta* by the per-destination lag and recombines.
      4. Adds the baseline back.

    Result: the pre-disruption period is flat at the baseline mean (delta ≈ 0
    there), and the voyage lag only affects the disruption-onset and recovery
    transitions.

    Parameters
    ----------
    barrels_series : pd.Series
        Daily barrels leaving Hormuz, indexed by integer day.

    Returns
    -------
    pd.Series
        Daily barrels arriving at destinations, same index range.
    """
    # Pre-disruption baseline (days 60 to DISRUPTION_START_DAY-1)
    pre_mask = (
        (barrels_series.index >= 60)
        & (barrels_series.index < _cfg.DISRUPTION_START_DAY)
    )
    pre_baseline = float(barrels_series.loc[pre_mask].mean())

    all_days = barrels_series.index
    delta = barrels_series - pre_baseline

    combined_delta = pd.Series(0.0, index=all_days)
    for dest, weight in DESTINATION_WEIGHTS.items():
        lag = VOYAGE_LAG_DAYS[dest]
        shifted = delta * weight
        shifted.index = shifted.index + lag
        combined_delta = combined_delta.add(shifted, fill_value=0.0)

    result = pre_baseline + combined_delta
    result = result.reindex(all_days, fill_value=pre_baseline)
    # The warmup period (days 0–59) has high variance and may produce large
    # deltas that contaminate the pre-disruption window after shifting.
    # Pre-disruption delivery is definitionally flat at baseline: the lag
    # model only governs the disruption-onset and recovery transitions.
    result.loc[result.index < _cfg.DISRUPTION_START_DAY] = pre_baseline
    return result


def apply_absorption_cap(lagged_series: pd.Series, baseline: float) -> pd.Series:
    """Cap daily deliveries at 120% of the pre-disruption baseline.

    Using the sum of PORT_ABSORPTION_BARRELS_PER_DAY constants (= 5.5 Mb/d)
    as the cap is wrong: it exactly equals the pre-disruption baseline, so
    any convoy-flush spike above baseline is immediately capped and
    indistinguishable from normal recovery. The cap should only block
    physically unrealistic spikes, not normal post-disruption recovery.

    Parameters
    ----------
    lagged_series : pd.Series
        Daily barrels arriving at destinations.
    baseline : float
        Pre-disruption daily barrels (barrels/day), computed from
        ``daily_barrels`` before voyage lag is applied.

    Returns
    -------
    pd.Series
        Same series with each day capped at 1.2 × baseline.
    """
    return lagged_series.clip(upper=1.2 * baseline)


def calculate_Z(delivered_series: pd.Series, baseline: float) -> int | None:
    """Find the first day where delivered barrels recover to >= 80% of baseline
    for RECOVERY_CONSECUTIVE_DAYS consecutive days.

    Parameters
    ----------
    delivered_series : pd.Series
        Capped daily barrels arriving at destinations, indexed by integer day.
    baseline : float
        Pre-disruption daily barrels (barrels/day).

    Returns
    -------
    int or None
        Day number of the first qualifying day, or None if not found.
    """
    threshold = RECOVERY_THRESHOLD * baseline
    days = delivered_series.sort_index()
    idx = days.index.tolist()
    vals = days.tolist()

    consecutive = 0
    for i, (day, val) in enumerate(zip(idx, vals)):
        if val >= threshold:
            consecutive += 1
            if consecutive >= RECOVERY_CONSECUTIVE_DAYS:
                z_day = idx[i - RECOVERY_CONSECUTIVE_DAYS + 1]
                print(f"Z = {z_day} days after reopening")
                return z_day
        else:
            consecutive = 0

    print("Z not reached in simulation window")
    return None


# ---------------------------------------------------------------------------
# Dashboard helper
# ---------------------------------------------------------------------------

def run_analysis() -> dict:
    """Run the full barrels-delivered pipeline and return chart-ready data.

    Loads data/simulation_output.csv, applies all four pipeline steps, and
    returns a dict suitable for the Dash dashboard (no matplotlib dependency).

    Returns
    -------
    dict with keys:
        days                  list[int]         simulation day index
        delivered_mb          list[float]       chart_delivered (Mb/d)
        delivered_smooth      list[float|None]  7-day centred rolling mean (Mb/d)
        cumulative_deficit_mb list[float]       cumulative shortage (Mb, ≥ 0)
        baseline_mb           float             pre-disruption baseline (Mb/d)
        z_day                 int | None        absolute day of 80% recovery
        z_relative            int | None        days after reopening
        peak_day              int               day of maximum cumulative deficit
        peak_deficit_mb       float             peak cumulative deficit (Mb)
        reopening_day         int               config.DISRUPTION_END_DAY
        repaid_day            int | None        day deficit ≤ 1 % of peak
    """
    import math
    import os as _os

    data_path = _os.path.join(
        _os.path.dirname(_os.path.abspath(__file__)), "..", "data", "simulation_output.csv"
    )
    _df = pd.read_csv(data_path, comment="#")
    _df.columns = [c.lower().replace(" ", "_") for c in _df.columns]
    if "day" not in _df.columns:
        _df["day"] = _df["tick"] / 24.0

    M = 1_000_000

    daily_barrels = tankers_to_barrels(_df)

    pre_mask = (daily_barrels.index >= 60) & (daily_barrels.index < _cfg.DISRUPTION_START_DAY)
    baseline = float(daily_barrels.loc[pre_mask].mean())
    baseline_mb = baseline / M

    lagged = apply_voyage_lag(daily_barrels)
    delivered = apply_absorption_cap(lagged, baseline)

    reopening_day = _cfg.DISRUPTION_END_DAY
    all_days = daily_barrels.index
    delivered_aligned = delivered.reindex(all_days, fill_value=0.0)

    # Chart series: min(raw, lagged) then force pre-disruption flat at baseline
    chart_delivered = pd.concat([
        (daily_barrels / M).rename("raw"),
        (delivered_aligned / M).rename("lagged"),
    ], axis=1).min(axis=1)
    chart_delivered.loc[chart_delivered.index < _cfg.DISRUPTION_START_DAY] = baseline_mb

    delivered_smooth = chart_delivered.rolling(7, center=True).mean()

    # Cumulative deficit (only accumulates from DISRUPTION_START_DAY onward)
    shortage_daily = (baseline - delivered_aligned).clip(lower=0)
    cumulative_deficit = shortage_daily.cumsum() / M
    cumulative_deficit.loc[cumulative_deficit.index < _cfg.DISRUPTION_START_DAY] = 0.0

    peak_day = int(cumulative_deficit.idxmax())
    peak_deficit_mb = float(cumulative_deficit.loc[peak_day])

    # Y — first day after peak where cumulative deficit ≤ 1 % of peak
    repaid_day = None
    for d, v in cumulative_deficit.loc[cumulative_deficit.index > peak_day].items():
        if v <= 0.01 * peak_deficit_mb:
            repaid_day = int(d)
            break

    # Z — first post-reopening day where delivered ≥ 80 % baseline for 5 consecutive days
    delivered_post = delivered_aligned.loc[delivered_aligned.index > reopening_day]
    z_day = calculate_Z(delivered_post, baseline)
    z_relative = (z_day - reopening_day) if z_day is not None else None

    # Replace NaN (rolling-window edges) with None for JSON-safe serialisation
    smooth_list = [None if math.isnan(v) else v for v in delivered_smooth.tolist()]

    return {
        "days": all_days.tolist(),
        "delivered_mb": chart_delivered.tolist(),
        "delivered_smooth": smooth_list,
        "cumulative_deficit_mb": cumulative_deficit.tolist(),
        "baseline_mb": baseline_mb,
        "z_day": z_day,
        "z_relative": z_relative,
        "peak_day": peak_day,
        "peak_deficit_mb": peak_deficit_mb,
        "reopening_day": reopening_day,
        "repaid_day": repaid_day,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import os

    data_path = os.path.join(os.path.dirname(__file__), "..", "data", "simulation_output.csv")
    df = pd.read_csv(data_path, comment="#")
    df.columns = [c.lower().replace(" ", "_") for c in df.columns]

    if "day" not in df.columns:
        df["day"] = df["tick"] / 24.0

    # Step 1 — barrels leaving Hormuz each day
    daily_barrels = tankers_to_barrels(df)

    # Baseline: pre-disruption mean of raw throughput (days 60 to DISRUPTION_START_DAY-1).
    # Must be computed before apply_voyage_lag so it can be passed to apply_absorption_cap.
    pre_start, pre_end = 60, _cfg.DISRUPTION_START_DAY - 1
    baseline = float(daily_barrels.loc[
        (daily_barrels.index >= pre_start) & (daily_barrels.index <= pre_end)
    ].mean())

    # Step 2 — apply voyage lags per destination (delta approach; pre-disruption stays flat)
    lagged = apply_voyage_lag(daily_barrels)

    # Step 3 — cap at 1.2× baseline (prevents unrealistic spikes, not normal recovery)
    delivered = apply_absorption_cap(lagged, baseline)

    print(f"Pre-disruption baseline: {baseline:,.0f} barrels/day")
    print(f"Recovery threshold ({int(RECOVERY_THRESHOLD*100)}%): {baseline * RECOVERY_THRESHOLD:,.0f} barrels/day")

    # Step 4 — find Z; restrict to post-reopening slice to avoid pre-disruption
    # steady state trivially satisfying the threshold from day 6 onward.
    reopening_day = _cfg.DISRUPTION_END_DAY
    delivered_post = delivered.loc[delivered.index > reopening_day]
    z = calculate_Z(delivered_post, baseline)
    if z is not None:
        print(f"Z = {z - reopening_day} days after reopening  (absolute day {z})")
    else:
        print("Z not reached in simulation window")
