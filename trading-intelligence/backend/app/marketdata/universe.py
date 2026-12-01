"""Default watch universe. Every symbol was checked against the data source on 2026-11-29.

This is a starting list of liquid, well-known names, not a recommendation. It is a *current*
list, so backtests on it carry survivorship bias (companies that were delisted or fell out of
favour are missing). BACKTESTING_REPORTS must state this.
"""

# ~320 of the largest US-listed companies (SEC company list order, verified at the price source on
# 2026-12-01). This is the universe the investment engine was validated on (docs/BACKTESTING_REPORTS.md).
US_EQUITIES = (
    "A AAPL ABBV ABNB ABT ACN ADBE ADI ADP ADSK AEM AEP AFL AJG ALL AMAT AMD AME AMGN AMT AMX AMZN "
    "ANET AON APD APH APO APP ARGX ARM ASML ASX AVGO AXP AZN AZO B BA BABA BAC BAM BBVA BCS BDX BE "
    "BHP BKNG BLK BMO BMY BN BNS BNY BP BSX BTI BUD BX C CAH CAT CB CCEP CDNS CEG CI CL CM CMCSA "
    "CME CMI CNI CNQ COF COP COR COST CP CRH CRM CRWD CSCO CSX CTAS CVE CVNA CVS CVX D DAL DASH DB "
    "DDOG DE DELL DEO DHR DIS DLR DUK DVN E EBAY ECL ELV EMR ENB EOG EPD EQIX EQNR ETN ETR EW EXC "
    "F FANG FAST FCX FDX FERG FNV FTNT GD GE GEV GILD GLW GM GOOGL GRMN GS GSK GWW HCA HD HDB HLT "
    "HON HONA HOOD HPE HSBC HUM HWM IBKR IBM IBN ICE IDXX INFY ING INTC INTU ISRG ITUB ITW JCI JNJ "
    "JPM KDP KKR KLAC KMB KMI KO LHX LIN LLY LMT LNG LOW LRCX LYG MA MAR MCD MCK MCO MDLN MDLZ MDT "
    "MELI MET META MFC MFG MMM MNST MO MPC MPLX MPWR MRK MRNA MRSH MRVL MS MSFT MSI MU MUFG NDAQ "
    "NEE NEM NET NFLX NGG NKE NOC NOW NSC NTES NU NUE NVDA NVO NVS NWG NXPI O OKE ORCL ORLY OXY PANW "
    "PBR PCAR PDD PEP PFE PG PGR PH PLD PLTR PM PNC PSA PSX PWR PYPL QCOM RACE RCL REGN RELX RIO "
    "ROST RSG RTX RY SAN SAP SBUX SCCO SCHW SHEL SHOP SHW SKHY SLB SMFG SNDK SNOW SNPS SNY SO SONY "
    "SPG SPGI SPOT SRE STX SU SYK T TAK TD TDG TEL TFC TGT TJX TM TMO TMUS TRGP TRI TRV TSLA TT TTE "
    "TXN UBER UBS UL UNH UNP UPS URI USB V VLO VMRK VRT VRTX VZ WAB WAT WDC WELL WFC WM WMB WMT WPM "
    "XEL XOM "
).split()

# Benchmarks for market-regime and relative-strength analysis.
US_ETFS = ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB", "EFA", "EEM", "TLT", "GLD"]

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
    out += [{"market": "US", "symbol": s, "type": "ETF", "benchmark": s == "SPY"} for s in US_ETFS]
    out += [{"market": "SA", "symbol": s, "type": "EQUITY", "benchmark": False} for s in SAUDI_EQUITIES]
    return out


def market_of(mic: str) -> str:
    for market, mics in MARKETS.items():
        if mic in mics:
            return market
    raise KeyError(mic)
