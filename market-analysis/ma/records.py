"""Append-only prediction log with a hash chain.

Each line in logs/*.jsonl carries `prev_hash` and `hash`. Editing or deleting
any past line breaks the chain, which `verify_chain` detects. This is what
makes "never rewrite past predictions" checkable rather than a promise.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LOGS = ROOT / "logs"
JST = dt.timezone(dt.timedelta(hours=9))

PREDICTION_REQUIRED = [
    "instrument", "price_source", "price_at_prediction", "horizon_end_jst", "direction",
    "basis", "invalidation", "timeframe",
]
DIRECTIONS = {"up", "down", "neutral"}


def _hash(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def append(name: str, rec: dict, logs: Path = LOGS) -> dict:
    path = logs / f"{name}.jsonl"
    logs.mkdir(parents=True, exist_ok=True)
    rows = _read(path)
    rec = dict(rec)
    rec.setdefault("id", uuid.uuid4().hex[:12])
    rec.setdefault("recorded_at_jst", dt.datetime.now(JST).isoformat(timespec="seconds"))
    rec["prev_hash"] = rows[-1]["hash"] if rows else None
    rec["hash"] = _hash(rec)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def verify_chain(name: str, logs: Path = LOGS) -> tuple[bool, str]:
    prev = None
    for i, r in enumerate(_read(logs / f"{name}.jsonl")):
        if r.get("prev_hash") != prev:
            return False, f"line {i + 1}: prev_hash mismatch"
        if _hash(r) != r.get("hash"):
            return False, f"line {i + 1}: content changed after recording"
        prev = r["hash"]
    return True, "ok"


def add_prediction(pred: dict, logs: Path = LOGS) -> dict:
    missing = [k for k in PREDICTION_REQUIRED if pred.get(k) in (None, "")]
    if missing:
        raise ValueError(f"missing fields: {missing}")
    if pred["direction"] not in DIRECTIONS:
        raise ValueError("direction must be up/down/neutral")
    if "probability" in pred and not pred.get("probability_method"):
        raise ValueError("a probability needs probability_method (sample size, data, calculation)")
    return append("predictions", pred, logs)


def add_update(prediction_id: str, decision: str, reason: str, new_info: str,
               invalidation_hit: bool, logs: Path = LOGS, **extra) -> dict:
    if decision not in {"keep", "revise", "withdraw"}:
        raise ValueError("decision must be keep/revise/withdraw")
    return append("prediction_updates", {"prediction_id": prediction_id, "decision": decision,
                                         "reason": reason, "new_info": new_info,
                                         "invalidation_hit": invalidation_hit, **extra}, logs)


def evaluate(pred: dict, bars: pd.DataFrame) -> dict:
    """Score one prediction with bars covering [recorded_at, horizon_end].
    Uses only bars inside the window (no look-ahead beyond horizon)."""
    start = pd.Timestamp(pred["recorded_at_jst"])
    end = pd.Timestamp(pred["horizon_end_jst"])
    w = bars[(bars.index > start) & (bars.index < end)]
    if w.empty:
        return {"id": pred["id"], "status": "no_data"}
    p0 = float(pred["price_at_prediction"])
    hi, lo, last = float(w["high"].max()), float(w["low"].min()), float(w["close"].iloc[-1])
    d = pred["direction"]
    sign = 1 if d == "up" else -1 if d == "down" else 0
    move = last - p0
    res = {"id": pred["id"], "status": "scored", "price_end": last, "high": hi, "low": lo,
           "move": round(move, 6)}
    if sign:
        res["direction_hit"] = (move * sign) > 0
        res["mfe"] = round((hi - p0) if sign > 0 else (p0 - lo), 6)
        res["mae"] = round((p0 - lo) if sign > 0 else (hi - p0), 6)
    else:
        band = pred.get("neutral_band")
        res["direction_hit"] = bool(band) and abs(move) <= float(band)
    rng = pred.get("expected_range")
    if rng:
        res["in_expected_range"] = rng[0] <= last <= rng[1]
    inv = pred.get("invalidation_price")
    if inv is not None and sign:
        res["invalidation_touched"] = (hi >= inv) if sign < 0 else (lo <= inv)
    for key in ("target1", "target2"):
        t = pred.get(key)
        if t is not None and sign:
            res[f"{key}_touched"] = (lo <= t) if sign < 0 else (hi >= t)
    return res
