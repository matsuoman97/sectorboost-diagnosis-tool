import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from ma import indicators as ind
from ma import quality, records, sources


def bars(n=300, start="2026-12-01 00:00", freq="1min", drift=0.0, seed=0, interval="1m"):
    rng = np.random.default_rng(seed)
    close = 100 + np.cumsum(rng.normal(drift, 0.1, n))
    idx = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    df = pd.DataFrame({"open": np.r_[close[0], close[:-1]], "close": close}, index=idx)
    df["high"] = df[["open", "close"]].max(axis=1) + 0.05
    df["low"] = df[["open", "close"]].min(axis=1) - 0.05
    df["volume"] = 1.0
    now = idx[-1].to_pydatetime() + dt.timedelta(seconds=30)
    return sources._finish(df, source="test", symbol="T", interval=interval, source_tz="UTC", now=now), now


def test_last_bar_marked_incomplete():
    df, _ = bars()
    assert not df["complete"].iloc[-1] and df["complete"].iloc[-2]


def test_quality_detects_gap_and_stale():
    df, now = bars()
    df = df.drop(df.index[100:110])
    q = quality.check(df, max_lag_min=5, now=now)
    assert q["gaps"] == 1 and not q["stale"]
    q2 = quality.check(df, max_lag_min=5, now=now + dt.timedelta(minutes=30))
    assert q2["stale"]


def test_rsi_bounds_and_trend():
    up, _ = bars(drift=0.05)
    r = ind.rsi(up["close"]).dropna()
    assert r.between(0, 100).all() and r.iloc[-50:].mean() > 50


def zigzag(slope):
    t = np.arange(200)
    close = 100 + slope * t + 2 * np.sin(t / 5)
    idx = pd.date_range("2026-12-01", periods=200, freq="1h", tz="UTC")
    return pd.DataFrame({"open": close, "high": close + 0.1, "low": close - 0.1, "close": close}, index=idx)


def test_structure_on_clean_swings():
    assert ind.structure(zigzag(0.1)) == "uptrend (HH+HL)"
    assert ind.structure(zigzag(-0.1)) == "downtrend (LH+LL)"
    assert ind.structure(zigzag(0.0)) in {"mixed/range", "uptrend (HH+HL)", "downtrend (LH+LL)"}


def test_resample_4h():
    df, _ = bars(n=24 * 60, freq="1min")
    h = sources.resample(sources.resample(df, "1h"), "4h")
    assert len(h) == 6
    assert h["high"].iloc[0] == df["high"].iloc[:240].max()


def test_hash_chain_detects_edit(tmp_path):
    p = dict(instrument="USDJPY", price_source="yahoo JPY=X", price_at_prediction=160.8,
             horizon_end_jst="2026-12-04T09:00:00+09:00", direction="down",
             basis="test", invalidation="1h close above 161.5", timeframe="1h")
    records.add_prediction(p, tmp_path)
    records.add_prediction({**p, "direction": "up"}, tmp_path)
    assert records.verify_chain("predictions", tmp_path) == (True, "ok")
    f = tmp_path / "predictions.jsonl"
    lines = f.read_text().splitlines()
    rec = json.loads(lines[0]); rec["direction"] = "up"
    f.write_text(json.dumps(rec) + "\n" + lines[1] + "\n")
    ok, why = records.verify_chain("predictions", tmp_path)
    assert not ok and "changed" in why


def test_probability_requires_method(tmp_path):
    p = dict(instrument="X", price_source="s", price_at_prediction=1, horizon_end_jst="2026-12-04T00:00:00+09:00",
             direction="up", basis="b", invalidation="i", timeframe="1h", probability=0.55)
    with pytest.raises(ValueError):
        records.add_prediction(p, tmp_path)


def test_evaluate_short():
    idx = pd.date_range("2026-12-03 01:00", periods=5, freq="1h", tz="UTC")
    b = pd.DataFrame({"high": [101, 100.5, 100, 99.5, 99], "low": [99.5, 99, 98.5, 98, 97.5],
                      "close": [100, 99.5, 99, 98.5, 98]}, index=idx)
    pred = {"id": "x", "recorded_at_jst": "2026-12-03T09:30:00+09:00", "horizon_end_jst": "2026-12-03T15:00:00+09:00",
            "price_at_prediction": 100, "direction": "down", "invalidation_price": 101.5, "target1": 98,
            "expected_range": [97, 99]}
    r = records.evaluate(pred, b)
    assert r["direction_hit"] and r["target1_touched"] and not r["invalidation_touched"]
    assert r["mae"] == 1.0 and r["in_expected_range"]
