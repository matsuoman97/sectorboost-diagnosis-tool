"""Technical indicators computed from OHLCV (no external TA library)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def bollinger(s: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    m, sd = s.rolling(n).mean(), s.rolling(n).std(ddof=0)
    return pd.DataFrame({"bb_mid": m, "bb_up": m + k * sd, "bb_lo": m - k * sd})


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(dn != 0, 100.0)


def macd(s: pd.Series, f: int = 12, sl: int = 26, sig: int = 9) -> pd.DataFrame:
    m = ema(s, f) - ema(s, sl)
    sg = ema(m, sig)
    return pd.DataFrame({"macd": m, "macd_sig": sg, "macd_hist": m - sg})


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift()
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False).mean()


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    upm = df["high"].diff()
    dnm = -df["low"].diff()
    pdm = upm.where((upm > dnm) & (upm > 0), 0.0)
    ndm = dnm.where((dnm > upm) & (dnm > 0), 0.0)
    tr = true_range(df).ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / tr
    ndi = 100 * ndm.ewm(alpha=1 / n, adjust=False).mean() / tr
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def vwap_session(df: pd.DataFrame, tz: str = "Asia/Tokyo") -> pd.Series:
    """VWAP reset each local day. Meaningless when volume is 0 (e.g. Yahoo FX)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df.index.tz_convert(tz).date
    pv = (tp * df["volume"]).groupby(day).cumsum()
    v = df["volume"].groupby(day).cumsum()
    return pv / v.replace(0, np.nan)


def pivots(prev_high: float, prev_low: float, prev_close: float) -> dict:
    p = (prev_high + prev_low + prev_close) / 3
    return {"P": p, "R1": 2 * p - prev_low, "S1": 2 * p - prev_high,
            "R2": p + (prev_high - prev_low), "S2": p - (prev_high - prev_low)}


def swing_points(df: pd.DataFrame, k: int = 3) -> pd.DataFrame:
    """Fractal swing highs/lows: a bar higher/lower than k bars each side.
    Only bars with k confirmed bars after them can qualify (no look-ahead)."""
    h, l = df["high"], df["low"]
    sh = h == h.rolling(2 * k + 1, center=True).max()
    sl = l == l.rolling(2 * k + 1, center=True).min()
    return pd.DataFrame({"swing_high": h.where(sh), "swing_low": l.where(sl)})


def structure(df: pd.DataFrame, k: int = 3) -> str:
    """HH/HL vs LH/LL classification from the last two confirmed swings."""
    sp = swing_points(df, k)
    hs, ls = sp["swing_high"].dropna(), sp["swing_low"].dropna()
    if len(hs) < 2 or len(ls) < 2:
        return "insufficient"
    hh, hl = hs.iloc[-1] > hs.iloc[-2], ls.iloc[-1] > ls.iloc[-2]
    if hh and hl:
        return "uptrend (HH+HL)"
    if not hh and not hl:
        return "downtrend (LH+LL)"
    return "mixed/range"


def summary(df: pd.DataFrame) -> dict:
    c = df["close"]
    out = {
        "close": float(c.iloc[-1]),
        "ema20": float(ema(c, 20).iloc[-1]), "ema50": float(ema(c, 50).iloc[-1]),
        "sma200": float(sma(c, 200).iloc[-1]) if len(c) >= 200 else None,
        "rsi14": float(rsi(c).iloc[-1]), "atr14": float(atr(df).iloc[-1]),
        "adx14": float(adx(df).iloc[-1]),
        "structure": structure(df),
    }
    out.update({k: float(v.iloc[-1]) for k, v in bollinger(c).items()})
    out.update({k: float(v.iloc[-1]) for k, v in macd(c).items()})
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}
