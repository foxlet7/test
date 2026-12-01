"""Raw evidence for the investment model, computed point in time (only data known at date t).

Everything here is deterministic arithmetic on stored prices, SEC financial facts and filings.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import Engine, text

from app.analytics.indicators import atr, sma

US_MICS = ("XNAS", "XNYS", "ARCX")
SA_MICS = ("XSAU",)


@dataclass
class Universe:
    market: str
    prices: dict[str, pd.DataFrame]  # symbol -> indicator frame indexed by session date
    meta: pd.DataFrame  # symbol -> id, mic, name, currency, sector, type, benchmark
    index: pd.DataFrame  # market proxy: close + indicators
    fundamentals: dict[int, pd.DataFrame] = field(default_factory=dict)  # security_id -> facts
    filings: dict[int, pd.DataFrame] = field(default_factory=dict)


def _enrich(df: pd.DataFrame) -> pd.DataFrame:
    p = df.copy()
    c, v = p["close"], p["volume"]
    p["sma50"], p["sma200"] = sma(c, 50), sma(c, 200)
    p["sma200_slope"] = p["sma200"] / p["sma200"].shift(21) - 1
    p["atr14"] = atr(p, 14)
    p["ret21"] = c / c.shift(21) - 1
    p["ret63"] = c / c.shift(63) - 1
    p["ret126"] = c / c.shift(126) - 1
    p["mom_12_1"] = c.shift(21) / c.shift(252) - 1  # 12-month momentum skipping the last month
    p["high252"] = c.rolling(252, min_periods=200).max()
    p["low60"] = p["low"].rolling(60, min_periods=40).min()
    daily = c.pct_change()
    p["vol60"] = daily.rolling(60, min_periods=40).std() * np.sqrt(252)
    roll_max = c.rolling(252, min_periods=200).max()
    p["dd252"] = (c / roll_max - 1).rolling(252, min_periods=200).min()
    p["dollar_vol20"] = (c * v).rolling(20, min_periods=15).mean()
    up = (daily > 0).astype(float)
    p["updown_vol50"] = (v * up).rolling(50, min_periods=40).sum() / (v * (1 - up)).rolling(50, min_periods=40).sum()
    rng = (p["high"] - p["low"]).replace(0, np.nan)
    mfm = ((c - p["low"]) - (p["high"] - c)) / rng
    p["cmf20"] = (mfm * v).rolling(20, min_periods=15).sum() / v.rolling(20, min_periods=15).sum()
    obv = (np.sign(daily.fillna(0)) * v).cumsum()
    p["obv_slope50"] = (obv - obv.shift(50)) / v.rolling(50, min_periods=40).mean() / 50
    p["rvol20"] = v / v.shift(1).rolling(20, min_periods=15).mean()
    p["ext_atr"] = (c - p["sma50"]) / p["atr14"]
    return p


def load_universe(engine: Engine, market: str, include_etfs: bool = False, since: date | None = None) -> Universe:
    """All active stocks of a market. `since` limits price history (live use needs ~2 years only)."""
    mics = US_MICS if market == "US" else SA_MICS
    with engine.connect() as c:
        meta = pd.DataFrame(c.execute(text(
            """SELECT id, symbol, exchange_mic AS mic, name_en AS name, currency, sector, instrument_type AS type,
                      is_benchmark AS benchmark, added_by FROM securities WHERE active AND exchange_mic = ANY(:m)"""),
            {"m": list(mics)}).mappings().all())
        rows = c.execute(text(
            """SELECT s.symbol, (c.ts AT TIME ZONE e.tz)::date d, c.open::float8, c.high::float8, c.low::float8,
                      c.close::float8, c.volume::float8
               FROM candles c JOIN securities s ON s.id = c.security_id JOIN exchanges e ON e.mic = s.exchange_mic
               WHERE c.interval='1d' AND c.quality <> 'SUSPECT' AND s.active AND s.exchange_mic = ANY(:m)
                 AND c.ts >= :since
               ORDER BY s.symbol, c.ts"""), {"m": list(mics), "since": since or date(1990, 1, 1)}).all()
        fund = pd.DataFrame(c.execute(text(
            """SELECT f.security_id, f.metric, f.period_start, f.period_end, f.value::float8 AS value, f.filed
               FROM fundamentals f JOIN securities s ON s.id = f.security_id WHERE s.exchange_mic = ANY(:m)"""),
            {"m": list(mics)}).mappings().all())
        fil = pd.DataFrame(c.execute(text(
            """SELECT f.security_id, f.form, f.filed, f.items FROM filings f JOIN securities s ON s.id = f.security_id
               WHERE s.exchange_mic = ANY(:m)"""), {"m": list(mics)}).mappings().all())
    meta = meta.set_index("symbol")
    df = pd.DataFrame(rows, columns=["symbol", "d", "open", "high", "low", "close", "volume"])
    raw = {s: g.set_index("d")[["open", "high", "low", "close", "volume"]] for s, g in df.groupby("symbol")}
    prices = {s: _enrich(g) for s, g in raw.items() if len(g) >= 60}
    if market == "US" and "SPY" in raw:
        index = _enrich(raw["SPY"])
    else:  # Saudi: equal-weight index of the stocks (TASI itself is not collected)
        closes = pd.DataFrame({s: g["close"] for s, g in raw.items() if not meta.loc[s, "benchmark"]})
        rets = closes.pct_change().mean(axis=1).fillna(0)
        lvl = (1 + rets).cumprod() * 100
        index = _enrich(pd.DataFrame({"open": lvl, "high": lvl, "low": lvl, "close": lvl, "volume": 1.0}))
    stocks = meta[(meta["type"] == "EQUITY") | include_etfs]
    prices = {s: p for s, p in prices.items() if s in stocks.index}
    u = Universe(market, prices, stocks, index)
    if not fund.empty:
        u.fundamentals = {k: g for k, g in fund.groupby("security_id")}
    if not fil.empty:
        u.filings = {k: g for k, g in fil.groupby("security_id")}
    return u


# ---------------------------------------------------------------- fundamentals (point in time)
def _latest_unused(facts: pd.DataFrame, metric: str, t: date, kind: str, before_end: date | None = None):
    f = facts[(facts["metric"] == metric) & (facts["filed"] <= t)]
    if f.empty:
        return None
    if kind != "instant":
        dur = (pd.to_datetime(f["period_end"]) - pd.to_datetime(f["period_start"])).dt.days
        f = f[dur.between(330, 400)] if kind == "annual" else f[dur.between(80, 100)]
    if before_end is not None:
        f = f[f["period_end"] <= before_end]
    if f.empty:
        return None
    f = f.sort_values(["period_end", "filed"])
    row = f.iloc[-1]
    return row["period_end"], float(row["value"])


def _series(facts: pd.DataFrame, metric: str, t: date, kind: str) -> dict:
    """{period_end: value} using, for each period, the latest version filed on or before t."""
    f = facts[(facts["metric"] == metric) & (facts["filed"] <= t)]
    if f.empty:
        return {}
    if kind != "instant":
        dur = (pd.to_datetime(f["period_end"]) - pd.to_datetime(f["period_start"])).dt.days
        f = f[dur.between(330, 400)] if kind == "annual" else f[dur.between(80, 100)]
    f = f.sort_values(["period_end", "filed"])
    return {e: float(v) for e, v in zip(f["period_end"], f["value"])}


def _pair(a: dict, b: dict):
    """Latest period present in both series (ratios must use the same fiscal period)."""
    common = sorted(set(a) & set(b))
    return (common[-1], a[common[-1]], b[common[-1]]) if common else None


def _prior(series: dict, end: date):
    """Value for the period about one year before `end`."""
    cands = [e for e in series if 330 <= (end - e).days <= 400]
    return series[max(cands)] if cands else None


def fundamentals_at(facts: pd.DataFrame | None, t: date, price: float) -> dict:
    """Financial ratios using only facts filed on or before t, each from one consistent fiscal period."""
    out: dict = {}
    if facts is None or facts.empty or not price:
        return out
    rev, ni = _series(facts, "revenue", t, "annual"), _series(facts, "net_income", t, "annual")
    ocf, cap = _series(facts, "operating_cash_flow", t, "annual"), _series(facts, "capex", t, "annual")
    eq, liab = _series(facts, "equity", t, "instant"), _series(facts, "liabilities", t, "instant")
    assets, shares = _series(facts, "assets", t, "instant"), _series(facts, "shares", t, "instant")
    stale = lambda e: (t - e).days > 550  # noqa: E731  (older than ~18 months: not current enough)

    p = _pair(ni, rev)
    if p and p[2] > 0 and not stale(p[0]):
        out["net_margin"] = p[1] / p[2]
        out["fy_end"] = p[0]
    p = _pair(ocf, rev)
    if p and p[2] > 0 and not stale(p[0]):
        out["ocf_margin"] = p[1] / p[2]
        if p[0] in cap:
            out["fcf_margin"] = (p[1] - cap[p[0]]) / p[2]
    p = _pair(ni, eq)
    if p and p[2] > 0 and not stale(p[0]):
        out["roe"] = p[1] / p[2]
    p = _pair(liab, assets)
    if p and p[2] > 0 and not stale(p[0]):
        out["liab_to_assets"] = p[1] / p[2]
    elif (p := _pair(eq, assets)) and p[2] > 0 and not stale(p[0]):
        out["liab_to_assets"] = 1 - p[1] / p[2]
    # growth: latest quarter vs the same quarter a year earlier, else latest year vs prior year
    q = _series(facts, "revenue", t, "quarter")
    if q:
        e = max(q)
        prev = _prior(q, e)
        if prev and prev > 0 and not stale(e):
            out["rev_growth"] = q[e] / prev - 1
    if "rev_growth" not in out and rev:
        e = max(rev)
        prev = _prior(rev, e)
        if prev and prev > 0 and not stale(e):
            out["rev_growth"] = rev[e] / prev - 1
    if ni:
        e = max(ni)
        prev = _prior(ni, e)
        if prev and prev > 0 and not stale(e):
            out["ni_growth"] = ni[e] / prev - 1
    if shares:
        se = max(shares)
        if shares[se] > 0 and not stale(se):
            mcap = price * shares[se]
            out["market_cap"] = mcap
            if ni and not stale(max(ni)):
                out["earnings_yield"] = ni[max(ni)] / mcap
            p = _pair(ocf, cap)
            if p and not stale(p[0]):
                out["fcf_yield"] = (p[1] - p[2]) / mcap
            if rev and not stale(max(rev)):
                out["sales_yield"] = rev[max(rev)] / mcap
    return out


# ---------------------------------------------------------------- catalysts (point in time)
def catalysts_at(filings: pd.DataFrame | None, prices: pd.DataFrame, index: pd.DataFrame, t: date) -> dict:
    """Recent company events from SEC filings, the market's reaction, and the next expected report."""
    out: dict = {"events": []}
    if filings is None or filings.empty:
        return out
    f = filings[filings["filed"] <= t]
    recent = f[f["filed"] >= t - timedelta(days=45)]
    labels = {"2.02": "results announced", "1.01": "material agreement", "2.01": "acquisition/disposal",
              "5.02": "management change", "7.01": "investor disclosure", "8.01": "other material event"}
    for _, r in recent.sort_values("filed").iterrows():
        items = r["items"].split(",") if isinstance(r["items"], str) else []
        names = [labels[i] for i in items if i in labels and i not in ("7.01",)]
        if r["form"] in ("10-Q", "10-K"):
            names.append(f"{r['form']} filed")
        for n in names:
            out["events"].append((r["filed"], n))
    earn = f[f["items"].fillna("").str.contains("2.02")]
    if not earn.empty:
        d0 = earn["filed"].max()
        if (t - d0).days <= 45:
            before = prices.loc[prices.index < d0, "close"]
            after = prices.loc[prices.index <= t, "close"]
            ib = index.loc[index.index < d0, "close"]
            ia = index.loc[index.index <= t, "close"]
            if len(before) and len(after) and len(ib) and len(ia):
                out["earnings_reaction"] = (after.iloc[-1] / before.iloc[-1] - 1) - (ia.iloc[-1] / ib.iloc[-1] - 1)
                out["earnings_date"] = d0
    periodic = f[f["form"].isin(["10-Q", "10-K"])]
    if not periodic.empty:
        nxt = periodic["filed"].max() + timedelta(days=91)
        if nxt >= t:
            out["next_report_est"] = nxt
    return out
