"""Add a security the investor names (e.g. a stock they bought) after verifying it at the source."""

from __future__ import annotations

from sqlalchemy import Engine, text

from app.marketdata import store
from app.marketdata.universe import EXCHANGE_NAME_TO_MIC
from app.marketdata.yahoo import ProviderError, YahooClient


class UnknownSymbol(ValueError):
    pass


def find_security(engine: Engine, symbol: str) -> dict | None:
    with engine.connect() as c:
        r = c.execute(
            text(
                "SELECT id, exchange_mic AS mic, symbol, name_en AS name, currency FROM securities "
                "WHERE symbol = :s ORDER BY active DESC, id LIMIT 1"
            ),
            {"s": symbol},
        ).mappings().first()
        return dict(r) if r else None


def ensure_security(engine: Engine, client: YahooClient, raw: str) -> dict:
    """Return the security, adding it (verified) if it is not known yet. Numbers = Saudi, letters = US."""
    symbol = raw.strip().upper().removesuffix(".SR")
    if not symbol or len(symbol) > 12 or not all(ch.isalnum() or ch in ".-" for ch in symbol):
        raise UnknownSymbol(f"'{raw}' does not look like a stock symbol.")
    known = find_security(engine, symbol)
    if known:
        return known
    probe = "XSAU" if symbol.isdigit() else "XNAS"
    try:
        meta = client.meta(probe, symbol)
    except ProviderError as exc:
        raise UnknownSymbol(f"Could not find {symbol} at the price source.") from exc
    mic = EXCHANGE_NAME_TO_MIC.get(meta.get("fullExchangeName", ""))
    currency = meta.get("currency")
    if mic is None or currency not in ("USD", "SAR"):
        raise UnknownSymbol(
            f"{symbol} is listed on {meta.get('fullExchangeName')} ({currency}). Only US and Saudi stocks are supported."
        )
    kind = "ETF" if meta.get("instrumentType") == "ETF" else "EQUITY"
    with engine.begin() as c:
        sid = store.upsert_security(c, mic, symbol, meta.get("longName") or meta.get("shortName"), currency, kind, False)
        c.execute(text("UPDATE securities SET added_by = 'investor' WHERE id = :i"), {"i": sid})
    return find_security(engine, symbol)
