"""Fetch all core instruments on all timeframes, run quality checks and
indicators, and write a JSON snapshot + a short Japanese text summary.

usage: python -m ma.snapshot [--save]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

from . import indicators as ind
from . import quality, sources

ROOT = Path(__file__).resolve().parent.parent
TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1wk"]

CORE = [
    ("NIKKEI225", "yahoo", "NIY=F", 15),
    ("XAUUSD", "binance", "PAXGUSDT", 5),
    ("XAUUSD", "yahoo", "GC=F", 15),
    ("USDJPY", "yahoo", "JPY=X", 5),
    ("BTCUSD", "binance", "BTCUSDT", 5),
]
RELATED = ["NQ=F", "ES=F", "DX-Y.NYB", "^TNX", "^VIX", "CL=F", "^SOX", "^N225"]


def fetch(source: str, symbol: str, tf: str):
    if source == "binance":
        return sources.binance_klines(symbol, {"1wk": "1w"}.get(tf, tf), limit=500)
    return sources.yahoo_candles(symbol, tf)


def lag_limit(tf: str, base: float) -> float:
    # weekends/holidays will legitimately exceed this; the flag says "check", not "broken"
    return base


def run(save: bool = False) -> dict:
    now = dt.datetime.now(sources.UTC)
    out = {"generated_at_jst": now.astimezone(sources.JST).isoformat(timespec="seconds"),
           "instruments": {}, "related": {}, "quotes": {}, "errors": []}
    for name, src, sym, base_lag in CORE:
        key = f"{name}:{src}:{sym}"
        out["instruments"][key] = {}
        for tf in TIMEFRAMES:
            try:
                df = fetch(src, sym, tf)
                q = quality.check(df, lag_limit(tf, base_lag), now)
                done = df[df["complete"]]
                entry = {"quality": q}
                if len(done) >= 30:
                    entry["indicators"] = ind.summary(done)
                out["instruments"][key][tf] = entry
            except Exception as e:  # never hide a failure
                out["errors"].append({"what": f"{key} {tf}", "error": str(e)})
    for sym in RELATED:
        try:
            df = sources.yahoo_candles(sym, "1d", "6mo")
            last, prev = df["close"].iloc[-1], df["close"].iloc[-2]
            out["related"][sym] = {"last": round(float(last), 4), "prev_close": round(float(prev), 4),
                                   "chg_pct": round(float((last / prev - 1) * 100), 3),
                                   "last_bar_jst": df.index[-1].tz_convert(sources.JST).isoformat()}
        except Exception as e:
            out["errors"].append({"what": f"related {sym}", "error": str(e)})
    out["macro"] = {}
    for sid in ("DGS2", "DGS10", "DFII10"):
        try:
            ser = sources.fred_series(sid)
            out["macro"][sid] = {"date": str(ser.index[-1].date()), "value": float(ser.iloc[-1]),
                                 "prev": float(ser.iloc[-2])}
        except Exception as e:
            out["errors"].append({"what": f"fred {sid}", "error": str(e)})
    try:
        out["calendar_high_usd_jpy"] = [
            {k: e[k] for k in ("date_jst", "country", "title", "forecast", "previous")}
            for e in sources.ff_calendar() if e["impact"] == "High" and e["country"] in ("USD", "JPY")]
    except Exception as e:
        out["errors"].append({"what": "calendar", "error": str(e)})
    for fn, arg in ((sources.binance_book, "BTCUSDT"), (sources.binance_book, "PAXGUSDT"),
                    (sources.coinbase_ticker, "BTC-USD")):
        try:
            out["quotes"][f"{fn.__name__}:{arg}"] = fn(arg)
        except Exception as e:
            out["errors"].append({"what": f"quote {arg}", "error": str(e)})
    if save:
        d = ROOT / "data" / "snapshots"
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{now.astimezone(sources.JST):%Y%m%d_%H%M%S}.json"
        p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        out["saved_to"] = str(p.relative_to(ROOT))
    return out


def text_summary(snap: dict) -> str:
    lines = [f"取得時刻(JST): {snap['generated_at_jst']}"]
    for key, tfs in snap["instruments"].items():
        lines.append(f"\n■ {key}")
        for tf, e in tfs.items():
            q = e["quality"]
            i = e.get("indicators", {})
            flag = "古い" if q["stale"] else "OK"
            lines.append(f"  {tf:>4} 終値{i.get('close', '-')} 最新足開始から{q['lag_min']}分[{flag}] "
                         f"構造:{i.get('structure', '-')} RSI{i.get('rsi14', '-')} ADX{i.get('adx14', '-')} "
                         f"欠損{q['gaps']}")
    lines.append("\n■ 関連市場(日足)")
    for s, r in snap["related"].items():
        lines.append(f"  {s:9} {r['last']} ({r['chg_pct']:+}%) 最終足{r['last_bar_jst'][:16]}")
    lines.append("\n■ 米金利(FRED日次・1日遅れ)")
    for k, v in snap.get("macro", {}).items():
        lines.append(f"  {k:7} {v['value']} (前日{v['prev']}) {v['date']}")
    lines.append("\n■ 今週の重要指標(USD/JPY, 結果値はこの配信元に無し)")
    for e in snap.get("calendar_high_usd_jpy", []):
        lines.append(f"  {e['date_jst'][:16]} {e['country']} {e['title']} 予想{e['forecast'] or '-'} 前回{e['previous'] or '-'}")
    if snap["errors"]:
        lines.append("\n■ 取得エラー")
        lines += [f"  {e['what']}: {e['error']}" for e in snap["errors"]]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    s = run(save=a.save)
    print(json.dumps(s, ensure_ascii=False, indent=1) if a.json else text_summary(s))
