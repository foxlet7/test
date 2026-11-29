"""Default watch universe. Every symbol was checked against the data source on 2026-11-29.

This is a starting list of liquid, well-known names, not a recommendation. It is a *current*
list, so backtests on it carry survivorship bias (companies that were delisted or fell out of
favour are missing). BACKTESTING_REPORTS must state this.
"""

US_EQUITIES = (
    "AAPL MSFT NVDA AMZN GOOGL META TSLA AMD AVGO NFLX JPM BAC V MA XOM CVX UNH LLY JNJ PFE "
    "KO PEP WMT COST HD DIS INTC CSCO ORCL CRM ADBE QCOM T VZ NKE MCD BA CAT GE F"
).split()

# Benchmarks for market-regime and relative-strength analysis.
US_ETFS = ["SPY", "QQQ"]

SAUDI_EQUITIES = (
    "2222 1120 1180 2010 7010 1150 1060 1010 2280 4190 1211 2082 4013 7203 2020 1140 5110 4280 2380 4030"
).split()

# Yahoo `fullExchangeName` -> exchange code (MIC). Used to verify each symbol's listing.
EXCHANGE_NAME_TO_MIC = {
    "NasdaqGS": "XNAS",
    "NasdaqGM": "XNAS",
    "NasdaqCM": "XNAS",
    "NYSE": "XNYS",
    "NYSEArca": "ARCX",
    "Saudi": "XSAU",
}

# Market groups share one calendar.
MARKETS = {"US": ("XNAS", "XNYS", "ARCX"), "SA": ("XSAU",)}
MARKET_CALENDAR_MIC = {"US": "XNYS", "SA": "XSAU"}


def seed_entries() -> list[dict]:
    """(market, symbol, type, benchmark). The exact MIC is taken from the source when verified."""
    out = [{"market": "US", "symbol": s, "type": "EQUITY", "benchmark": False} for s in US_EQUITIES]
    out += [{"market": "US", "symbol": s, "type": "ETF", "benchmark": True} for s in US_ETFS]
    out += [{"market": "SA", "symbol": s, "type": "EQUITY", "benchmark": False} for s in SAUDI_EQUITIES]
    return out


def market_of(mic: str) -> str:
    for market, mics in MARKETS.items():
        if mic in mics:
            return market
    raise KeyError(mic)
