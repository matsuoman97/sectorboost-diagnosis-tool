"""Market data fetchers.

Every fetcher returns a DataFrame indexed by bar-open time (UTC, tz-aware) with
columns open/high/low/close/volume plus metadata in df.attrs:
  source, symbol, interval, fetched_at_utc, source_tz, complete_col
The last bar may still be forming; column `complete` marks that.
No fetcher ever fills in missing data or returns a cached price as current.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import requests

UA = {"User-Agent": "Mozilla/5.0 (market-analysis research script)"}
UTC = dt.timezone.utc
JST = dt.timezone(dt.timedelta(hours=9))

# Yahoo interval -> (bar length, max range we request)
YAHOO_INTERVALS = {
    "1m": ("1min", "5d"), "5m": ("5min", "30d"), "15m": ("15min", "30d"),
    "30m": ("30min", "30d"), "1h": ("60min", "180d"), "1d": ("1D", "2y"),
    "1wk": ("7D", "5y"),
}
BINANCE_INTERVALS = {"1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w"}
BAR_LEN = {"1m": "1min", "5m": "5min", "15m": "15min", "30m": "30min", "1h": "60min",
           "4h": "240min", "1d": "1D", "1w": "7D", "1wk": "7D"}


class FetchError(RuntimeError):
    pass


def _finish(df: pd.DataFrame, *, source, symbol, interval, source_tz, now=None) -> pd.DataFrame:
    now = now or dt.datetime.now(UTC)
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]
    bar = pd.Timedelta(BAR_LEN[interval])
    df["complete"] = (df.index + bar) <= pd.Timestamp(now)
    df.attrs.update(source=source, symbol=symbol, interval=interval,
                    fetched_at_utc=now.isoformat(), source_tz=source_tz)
    return df


def yahoo_candles(symbol: str, interval: str = "1m", rng: str | None = None) -> pd.DataFrame:
    if interval == "4h":  # Yahoo has no 4h: build it from 1h
        h = yahoo_candles(symbol, "1h", rng)
        return resample(h, "4h")
    if interval not in YAHOO_INTERVALS:
        raise ValueError(interval)
    yi = {"1h": "60m"}.get(interval, interval)
    rng = rng or YAHOO_INTERVALS[interval][1]
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                     params={"interval": yi, "range": rng}, headers=UA, timeout=20)
    if r.status_code != 200:
        raise FetchError(f"yahoo {symbol} {interval}: HTTP {r.status_code}")
    res = (r.json().get("chart") or {}).get("result")
    if not res:
        raise FetchError(f"yahoo {symbol}: no result ({r.json().get('chart', {}).get('error')})")
    res = res[0]
    ts = res.get("timestamp") or []
    if not ts:
        raise FetchError(f"yahoo {symbol} {interval}: no bars")
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({k: q.get(k) for k in ("open", "high", "low", "close", "volume")},
                      index=pd.to_datetime(ts, unit="s", utc=True))
    df = df.dropna(subset=["open", "high", "low", "close"], how="any")
    df = _finish(df, source="yahoo", symbol=symbol, interval=interval,
                 source_tz=res["meta"].get("exchangeTimezoneName"))
    df.attrs["exchange"] = res["meta"].get("exchangeName")
    df.attrs["meta_price"] = res["meta"].get("regularMarketPrice")
    return df


def binance_klines(symbol: str, interval: str = "1m", limit: int = 1000) -> pd.DataFrame:
    if interval not in BINANCE_INTERVALS:
        raise ValueError(interval)
    r = requests.get("https://data-api.binance.vision/api/v3/klines",
                     params={"symbol": symbol, "interval": interval, "limit": limit},
                     headers=UA, timeout=20)
    if r.status_code != 200:
        raise FetchError(f"binance {symbol} {interval}: HTTP {r.status_code} {r.text[:200]}")
    rows = r.json()
    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume", "ct", "qv",
                                     "n", "tb", "tq", "ig"])
    df.index = pd.to_datetime(df["t"], unit="ms", utc=True)
    df = df[["open", "high", "low", "close", "volume"]].astype(float)
    return _finish(df, source="binance", symbol=symbol, interval=interval, source_tz="UTC")


def binance_book(symbol: str) -> dict:
    r = requests.get("https://data-api.binance.vision/api/v3/ticker/bookTicker",
                     params={"symbol": symbol}, headers=UA, timeout=20)
    if r.status_code != 200:
        raise FetchError(f"binance book {symbol}: HTTP {r.status_code}")
    j = r.json()
    bid, ask = float(j["bidPrice"]), float(j["askPrice"])
    return {"source": "binance", "symbol": symbol, "bid": bid, "ask": ask, "spread": ask - bid,
            "fetched_at_utc": dt.datetime.now(UTC).isoformat()}


def coinbase_ticker(product: str = "BTC-USD") -> dict:
    r = requests.get(f"https://api.exchange.coinbase.com/products/{product}/ticker",
                     headers=UA, timeout=20)
    if r.status_code != 200:
        raise FetchError(f"coinbase {product}: HTTP {r.status_code}")
    j = r.json()
    bid, ask = float(j["bid"]), float(j["ask"])
    return {"source": "coinbase", "symbol": product, "bid": bid, "ask": ask, "spread": ask - bid,
            "last": float(j["price"]), "trade_time_utc": j.get("time"),
            "fetched_at_utc": dt.datetime.now(UTC).isoformat()}


def ff_calendar() -> list[dict]:
    """Weekly economic calendar (ForexFactory export). Times kept as published
    (US Eastern with offset) and converted to JST. Has forecast/previous only;
    no actual results."""
    r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", headers=UA, timeout=20)
    if r.status_code != 200:
        raise FetchError(f"ff calendar: HTTP {r.status_code}")
    out, seen = [], set()
    for e in r.json():
        key = (e["title"], e["country"], e["date"])
        if key in seen:
            continue
        seen.add(key)
        t = dt.datetime.fromisoformat(e["date"])
        out.append({**e, "date_source": e["date"], "date_jst": t.astimezone(JST).isoformat()})
    return out


def fred_series(series_id: str) -> pd.Series:
    """Daily macro series from FRED (e.g. DGS2, DGS10, DFII10 = 10y real yield)."""
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                     params={"id": series_id}, timeout=30)  # FRED rejects browser-like UAs
    if r.status_code != 200:
        raise FetchError(f"fred {series_id}: HTTP {r.status_code}")
    from io import StringIO
    df = pd.read_csv(StringIO(r.text))
    df.columns = ["date", series_id]
    s = pd.to_numeric(df[series_id], errors="coerce")
    s.index = pd.to_datetime(df["date"])
    return s.dropna()


def resample(df: pd.DataFrame, interval: str) -> pd.DataFrame:
    rule = BAR_LEN[interval]
    agg = df[["open", "high", "low", "close", "volume"]].resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["close"])
    attrs = dict(df.attrs)
    attrs["derived_from"] = attrs.get("interval")
    out = _finish(agg, source=attrs.get("source"), symbol=attrs.get("symbol"),
                  interval=interval, source_tz=attrs.get("source_tz"))
    out.attrs.update({k: v for k, v in attrs.items() if k not in ("interval",)})
    out.attrs["interval"] = interval
    return out
