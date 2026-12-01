"""SEC EDGAR (official, free): company financial facts, filings and sector codes for US stocks.

SEC asks automated clients to identify themselves and stay under 10 requests per second.
Set SEC_USER_AGENT in .env (e.g. "MyName myemail@example.com"). A generic value is used otherwise.
"""

from __future__ import annotations

import logging
import time
from datetime import date

import httpx
from sqlalchemy import Engine, text

log = logging.getLogger("sec")

# Concepts used by the analysis, with fallbacks (companies tag the same thing differently).
CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "net_income": ["NetIncomeLoss"],
    "operating_income": ["OperatingIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "liabilities": ["Liabilities"],
    "assets": ["Assets"],
}
SHARES = "EntityCommonStockSharesOutstanding"

SIC_SECTORS = [  # broad sector from SEC SIC code ranges
    ((100, 999), "Agriculture"), ((1000, 1499), "Mining & Energy"), ((1500, 1799), "Construction"),
    ((2000, 2099), "Consumer Staples"), ((2100, 2199), "Consumer Staples"), ((2200, 2799), "Consumer & Materials"),
    ((2800, 2829), "Materials"), ((2830, 2836), "Health Care"), ((2837, 2899), "Materials"),
    ((2900, 2999), "Mining & Energy"), ((3000, 3569), "Industrials"), ((3570, 3579), "Technology"),
    ((3580, 3599), "Industrials"), ((3600, 3699), "Technology"), ((3700, 3799), "Industrials"),
    ((3800, 3849), "Health Care"), ((3850, 3999), "Industrials"), ((4000, 4799), "Transport"),
    ((4800, 4899), "Communication"), ((4900, 4999), "Utilities"), ((5000, 5999), "Consumer Discretionary"),
    ((6000, 6799), "Financials"), ((7000, 7369), "Consumer & Services"), ((7370, 7379), "Technology"),
    ((7380, 7999), "Consumer & Services"), ((8000, 8099), "Health Care"), ((8100, 8999), "Services"),
]


def sector_of(sic: str | None) -> str | None:
    try:
        n = int(sic)
    except (TypeError, ValueError):
        return None
    for (a, b), name in SIC_SECTORS:
        if a <= n <= b:
            return name
    return "Other"


class SecClient:
    def __init__(self, user_agent: str, client: httpx.Client | None = None, min_interval: float = 0.15):
        self.client = client or httpx.Client(headers={"User-Agent": user_agent}, timeout=60)
        self.min_interval = min_interval
        self._last = 0.0

    def get(self, url: str) -> dict:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        r = self.client.get(url)
        r.raise_for_status()
        return r.json()

    def ticker_map(self) -> dict[str, int]:
        d = self.get("https://www.sec.gov/files/company_tickers.json")
        return {v["ticker"].upper(): int(v["cik_str"]) for v in d.values()}

    def facts(self, cik: int) -> dict:
        return self.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")

    def submissions(self, cik: int) -> dict:
        return self.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")


def parse_facts(facts: dict) -> list[dict]:
    """Rows (metric, start, end, value, filed, form) from a companyfacts document. us-gaap only."""
    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
    out = []
    for metric, tags in CONCEPTS.items():
        best = None
        for tag in tags:  # choose the tag with the most recent data
            units = ((gaap.get(tag) or {}).get("units") or {}).get("USD")
            if units and (best is None or max(u["end"] for u in units) > max(u["end"] for u in best)):
                best = units
        for u in best or []:
            if u.get("form") not in ("10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F"):
                continue
            out.append({"metric": metric, "start": u.get("start"), "end": u["end"], "value": u["val"],
                        "filed": u["filed"], "form": u["form"]})
    dei = (facts.get("facts") or {}).get("dei") or {}
    for u in ((dei.get(SHARES) or {}).get("units") or {}).get("shares", []):
        out.append({"metric": "shares", "start": None, "end": u["end"], "value": u["val"], "filed": u["filed"],
                    "form": u.get("form")})
    return out


def parse_filings(sub: dict) -> list[dict]:
    r = (sub.get("filings") or {}).get("recent") or {}
    rows = []
    for acc, form, filed, items in zip(r.get("accessionNumber", []), r.get("form", []), r.get("filingDate", []),
                                       r.get("items", [""] * len(r.get("form", [])))):
        if form in ("8-K", "10-K", "10-Q", "6-K", "20-F", "8-K/A"):
            rows.append({"acc": acc, "form": form, "filed": filed, "items": items or None})
    return rows


def refresh(engine: Engine, sec: SecClient, symbols: list[str] | None = None) -> dict:
    """Download facts + filings for US securities (all active US stocks if `symbols` is None)."""
    tmap = sec.ticker_map()
    with engine.connect() as c:
        rows = c.execute(text(
            "SELECT id, symbol FROM securities WHERE exchange_mic IN ('XNAS','XNYS') AND instrument_type='EQUITY' AND active"
        )).all()
    done, missing = 0, []
    for sid, sym in rows:
        if symbols and sym not in symbols:
            continue
        cik = tmap.get(sym.replace(".", "-"))
        if not cik:
            missing.append(sym)
            continue
        try:
            facts = parse_facts(sec.facts(cik))
            sub = sec.submissions(cik)
        except Exception as exc:  # one company failing must not stop the rest
            log.warning("SEC fetch failed for %s: %s", sym, exc)
            missing.append(sym)
            continue
        with engine.begin() as c:
            c.execute(text("UPDATE securities SET cik=:c, sic=:s, sector=:sec WHERE id=:i"),
                      {"c": cik, "s": sub.get("sic"), "sec": sector_of(sub.get("sic")), "i": sid})
            if facts:
                c.execute(text(
                    """INSERT INTO fundamentals (security_id, metric, period_start, period_end, value, filed, form)
                       VALUES (:sid, :m, :s, :e, :v, :f, :form) ON CONFLICT DO NOTHING"""),
                    [{"sid": sid, "m": f["metric"], "s": f["start"], "e": f["end"], "v": f["value"], "f": f["filed"],
                      "form": f["form"]} for f in facts])
            fl = parse_filings(sub)
            if fl:
                c.execute(text(
                    "INSERT INTO filings (security_id, accession, form, filed, items) VALUES (:sid, :a, :f, :d, :i) "
                    "ON CONFLICT DO NOTHING"),
                    [{"sid": sid, "a": x["acc"], "f": x["form"], "d": x["filed"], "i": x["items"]} for x in fl])
        done += 1
    return {"updated": done, "missing": missing, "as_of": str(date.today())}
