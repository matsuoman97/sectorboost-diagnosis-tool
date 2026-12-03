"""Data quality checks. Results are plain dicts so they can be logged as-is."""
from __future__ import annotations

import datetime as dt

import pandas as pd

from .sources import BAR_LEN, JST


def check(df: pd.DataFrame, max_lag_min: float, now: dt.datetime | None = None) -> dict:
    now = pd.Timestamp(now or dt.datetime.now(dt.timezone.utc))
    bar = pd.Timedelta(BAR_LEN[df.attrs["interval"]])
    last_open = df.index[-1]
    # minutes since the newest bar opened. For 1m data this is ~the feed delay.
    lag_min = max(0.0, (now - last_open).total_seconds() / 60)
    # gaps: consecutive bars further apart than 1 bar (market closures show up here too)
    diffs = df.index.to_series().diff().dropna()
    gaps = diffs[diffs > bar * 1.5]
    # outliers: bar range > 8x median range
    rng = (df["high"] - df["low"])
    med = rng.median()
    outliers = rng[rng > 8 * med] if med and med > 0 else rng.iloc[0:0]
    bad_ohlc = df[(df["high"] < df[["open", "close"]].max(axis=1)) | (df["low"] > df[["open", "close"]].min(axis=1))]
    stale = lag_min > max_lag_min + bar.total_seconds() / 60
    return {
        "source": df.attrs.get("source"), "symbol": df.attrs.get("symbol"),
        "interval": df.attrs["interval"], "bars": len(df),
        "last_bar_open_jst": last_open.tz_convert(JST).isoformat(),
        "last_bar_complete": bool(df["complete"].iloc[-1]),
        "lag_min": round(lag_min, 1), "stale": bool(stale),
        "gaps": int(len(gaps)),
        "largest_gap_min": round(gaps.max().total_seconds() / 60, 1) if len(gaps) else 0,
        "outlier_bars": int(len(outliers)), "bad_ohlc_bars": int(len(bad_ohlc)),
    }


def cross_source_diff(a: float, b: float) -> dict:
    return {"a": a, "b": b, "diff": round(a - b, 6), "diff_pct": round((a - b) / b * 100, 4)}
