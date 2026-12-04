"""Live investment engine: once per session per market, analyse, decide, journal, and notify changes.

Flow after each close (+60 min, once fresh prices are stored):
  market view -> six-dimension scores -> decisions for holdings and opportunities -> ranking
  -> decision journal (append-only) -> Telegram: separate messages only for actionable changes,
  plus one short daily brief.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, text

from app.intel import explain
from app.intel.decisions import Holding, PortfolioContext, decide
from app.intel.features import load_universe
from app.intel.scoring import ENGINE_VERSION, snapshot
from app.marketdata import calendars
from app.notify import queue
from app.portfolio import ledger

log = logging.getLogger("intel")
CALIB_PATH = Path(__file__).with_name("calibration.json")
MARKETS = {
    "US": {"cal": "XNYS", "currency": "USD", "fundamentals": True, "fee_round_trip": lambda v: 4.14},
    "SA": {"cal": "XSAU", "currency": "SAR", "fundamentals": False, "fee_round_trip": lambda v: v * 0.00155 * 1.15 * 2},
}
ACTION = {"STRONG_BUY", "BUY"}
MAX_NEW_IDEAS_PER_DAY = 3


def calibration(market: str) -> dict | None:
    try:
        return json.loads(CALIB_PATH.read_text()).get(market)
    except (OSError, ValueError):
        return None


class IntelEngine:
    def __init__(self, engine: Engine, now, loader=None):
        self.engine = engine
        self.now = now
        self.loader = loader or (lambda market, since: load_universe(engine, market, since=since))

    # ---------------- portfolio ----------------
    def portfolio(self, market: str, df: pd.DataFrame) -> PortfolioContext:
        cur = MARKETS[market]["currency"]
        with self.engine.connect() as c:
            pos = [p for p in ledger.positions(c) if p.currency == cur]
            cash = c.execute(text("SELECT amount FROM cash_balances WHERE currency = :c"), {"c": cur}).scalar()
        values = {}
        for p in pos:
            px = float(df.loc[p.symbol, "price"]) if p.symbol in df.index else float(p.avg_cost)
            values[p.symbol] = float(p.qty) * px
        total = sum(values.values()) + (float(cash) if cash is not None else 0.0)
        hs = {p.symbol: Holding(p.symbol, float(p.qty), float(p.avg_cost), values[p.symbol],
                                values[p.symbol] / total if total else 0.0,
                                df.loc[p.symbol, "sector"] if p.symbol in df.index else None,
                                float(df.loc[p.symbol, "score"]) if p.symbol in df.index else None) for p in pos}
        return PortfolioContext(total, float(cash) if cash is not None else None, hs)

    # ---------------- daily run ----------------
    def analyse(self, market: str, day=None):
        """Scores, market view and decisions for one market at the latest stored session (or `day`)."""
        cfg = MARKETS[market]
        u = self.loader(market, (day or self.now().date()) - timedelta(days=700))
        if day is None:
            day = max(u.index.index)
        df, mv = snapshot(u, day, with_fundamentals=cfg["fundamentals"])
        if df.empty:
            return df, mv, None, {}
        pf = self.portfolio(market, df)
        closes = pd.DataFrame({s: p["close"] for s, p in u.prices.items()}).iloc[-127:]
        pf.returns = closes.pct_change()
        cal = calibration(market)
        decisions = {s: decide(r, mv, pf, cal) for s, r in df.iterrows()}
        return df, mv, pf, decisions

    def run(self, market: str) -> str:
        cfg = MARKETS[market]
        now = self.now()
        session = calendars.last_completed_session(cfg["cal"], now, settle=timedelta(minutes=60))
        if session is None or now - session.close > timedelta(days=3):
            return "no recent session"
        with self.engine.connect() as c:
            if c.execute(text("SELECT 1 FROM decisions WHERE session=:d AND market=:m AND engine_version=:v LIMIT 1"),
                         {"d": session.day, "m": market, "v": ENGINE_VERSION}).first():
                return "already analysed"
        df, mv, pf, decs = self.analyse(market, session.day)
        if df.empty:
            return "no data"
        fresh = (df["price_date"] == session.day).mean()
        if fresh < 0.5:
            if now - session.close < timedelta(hours=4):
                return "waiting for data"
            self._enqueue(f"intel:stale:{market}:{session.day}",
                          f"⚠️ {'US' if market == 'US' else 'Saudi'} summary for {session.day:%a %d %b} skipped: the latest prices didn't arrive, and I don't give advice on old prices.")
            return "stale"
        df = df[df["price_date"] == session.day]
        cal = calibration(market)
        prev = self._previous(market, session.day)
        held = set(pf.holdings)

        # journal every decision (append-only)
        with self.engine.begin() as c:
            for s, d in decs.items():
                if s not in df.index:
                    continue
                r = df.loc[s]
                comps = {k: (None if pd.isna(r[k]) else round(float(r[k]), 1)) for k in r.index if k.startswith("s_")}
                c.execute(text(
                    """INSERT INTO decisions (session, market, security_id, engine_version, decision, held, score, components,
                         confidence, price, entry_low, entry_high, invalidation, horizon, expected, thesis)
                       VALUES (:d, :m, :sid, :v, :dec, :h, :sc, CAST(:comp AS jsonb), :conf, :px, :el, :eh, :inv, :hz,
                               CAST(:exp AS jsonb), CAST(:th AS jsonb)) ON CONFLICT DO NOTHING"""),
                    {"d": session.day, "m": market, "sid": int(r["id"]), "v": ENGINE_VERSION, "dec": d.decision,
                     "h": d.held, "sc": d.score, "comp": json.dumps(comps), "conf": d.confidence, "px": float(r["price"]),
                     "el": d.entry_low, "eh": d.entry_high, "inv": d.invalidation, "hz": d.horizon,
                     "exp": json.dumps({"text": explain.expected_text(d.score, cal), "target_weight": d.target_weight,
                                        "coverage": float(r["coverage"])}),
                     "th": json.dumps({"reasons": d.reasons, "risks": d.risks, "note": d.state_note,
                                       "market": {"score": mv.score, "regime": mv.regime}})})

        # Simple mode: no separate messages. Everything that needs action goes into the one daily summary.
        name = lambda s: df.loc[s, "name"] if s in df.index else None  # noqa: E731
        todo = []
        for s in sorted(held):
            d = decs.get(s)
            if d and s in df.index and d.decision in ("SELL", "REDUCE"):
                h = pf.holdings[s]
                n = h.qty if d.decision == "SELL" else max(1, int(h.qty // 2))
                todo.append(f"Sell {n:g} share{'s' if n != 1 else ''} of {explain.display_name(s, name(s))}: {d.state_note}")
        new_ideas = sorted([d for s, d in decs.items() if s in df.index and not d.held and d.decision in ACTION
                            and prev.get(s) not in ACTION], key=lambda d: (d.decision != "STRONG_BUY", -d.score))
        for d in new_ideas[:2]:
            px = float(df.loc[d.symbol, "price"])
            todo.append(f"New buy idea: {explain.display_name(d.symbol, name(d.symbol))} at about {px:,.2f} "
                        f"(details: /analyze {d.symbol})")
        changes = len(todo)

        # daily brief
        order = {"STRONG_BUY": 0, "BUY": 1, "WATCH": 2}
        ranked = sorted([d for s, d in decs.items() if s in df.index and not d.held and d.decision in order],
                        key=lambda d: (order[d.decision], -d.score))
        def best_reason(d):
            # the most telling reason first: results, company, buyers; the generic trend last
            for key in ("results", "company", "buying", "rates better"):
                for r in d.reasons:
                    if key in r:
                        return r
            return (d.reasons[:1] or [""])[0]

        ranked_rows = [(d.symbol, name(d.symbol), d.decision, d.score, best_reason(d),
                        d.risks[-1] if d.decision == "WATCH" and d.risks else None) for d in ranked]
        hold_rows = []
        for s in sorted(held):
            if s in decs and s in df.index:
                h = pf.holdings[s]
                gain = float(df.loc[s, "price"]) / h.avg_cost - 1 if h.avg_cost else 0.0
                hold_rows.append((s, name(s), decs[s].decision, decs[s].score, decs[s].state_note, gain))
        brief = explain.brief_text(market, session.day, mv, ranked_rows, hold_rows, todo)
        self._enqueue(f"intel:brief:{market}:{session.day}", brief)
        log.info("intel %s %s: %d analysed, %d actionable", market, session.day, len(df), changes)
        return f"{len(df)} analysed, {changes} actionable"

    def _detail(self, d, df, mv, market, pf, cal) -> str:
        r = df.loc[d.symbol]
        value = pf.total_value or None
        fee = MARKETS[market]["fee_round_trip"](d.target_weight * value) if value else None
        return explain.decision_text(d, r, mv, market, MARKETS[market]["currency"], cal, value, fee,
                                     holding=pf.holdings.get(d.symbol))

    def _previous(self, market: str, before) -> dict[str, str]:
        with self.engine.connect() as c:
            rows = c.execute(text(
                """SELECT DISTINCT ON (d.security_id) s.symbol, d.decision FROM decisions d
                   JOIN securities s ON s.id = d.security_id
                   WHERE d.market = :m AND d.session < :b AND d.engine_version = :v
                   ORDER BY d.security_id, d.session DESC"""), {"m": market, "b": before, "v": ENGINE_VERSION}).all()
        return dict(rows)

    def _enqueue(self, key: str, body: str) -> None:
        with self.engine.begin() as c:
            queue.enqueue(c, key, body)

    def preview(self, market: str) -> list[str]:
        """The messages a run would send, without journaling or sending anything (for checks/demos)."""
        df, mv, pf, decs = self.analyse(market)
        cal = calibration(market)
        out = []
        order = {"STRONG_BUY": 0, "BUY": 1, "WATCH": 2}
        ideas = sorted([d for d in decs.values() if not d.held and d.decision in ("STRONG_BUY", "BUY")],
                       key=lambda d: (order[d.decision], -d.score))[:MAX_NEW_IDEAS_PER_DAY]
        for d in ideas + [decs[s] for s in pf.holdings if s in decs]:
            out.append(self._detail(d, df, mv, market, pf, cal))
        return out

    # ---------------- on demand ----------------
    def find(self, query: str) -> tuple[str | None, list[str]]:
        """Code or company name (English or Arabic) -> (code, other matches)."""
        q = query.strip().removesuffix(".SR").removesuffix(".sr")
        with self.engine.connect() as c:
            rows = c.execute(text("SELECT symbol, coalesce(name_en, '') FROM securities WHERE active")).all()
        codes = {sym for sym, _ in rows}
        if q.upper() in codes:
            return q.upper(), []
        ql = q.lower()
        hits = [sym for sym, name in rows
                if ql in name.lower() or ql in explain.SAUDI_NAMES.get(sym, "").lower()]
        return (hits[0] if len(hits) == 1 else None), hits

    def analyze_symbol(self, symbol: str) -> str:
        code, hits = self.find(symbol)
        if code is None and hits:
            return ("Several companies match. Which one?\n"
                    + "\n".join(f"/analyze {h}" for h in hits[:8]))
        symbol = code or symbol.upper().removesuffix(".SR")
        market = "SA" if symbol.isdigit() else "US"
        df, mv, pf, decs = self.analyse(market)
        if symbol not in decs:
            return (f"No analysis for {symbol}: it is not in the analysed universe or has less than ~10 months of price "
                    "history. Record a purchase with /bought to add a stock.")
        d = decs[symbol]
        return self._detail(d, df, mv, market, pf, calibration(market))

    def performance_text(self) -> str:
        """How past decisions did: average 3-month return after each decision type, versus the market."""
        with self.engine.connect() as c:
            rows = c.execute(text(
                """SELECT d.market, d.decision, d.session, d.price::float8 AS p0, s.id AS sid,
                     (SELECT c.close::float8 FROM candles c WHERE c.security_id = s.id AND c.interval='1d'
                        AND (c.ts AT TIME ZONE e.tz)::date >= d.session + 91 ORDER BY c.ts LIMIT 1) AS p1
                   FROM decisions d JOIN securities s ON s.id = d.security_id JOIN exchanges e ON e.mic = s.exchange_mic
                   WHERE d.session <= current_date - 91"""), {}).all()
        if not rows:
            return ("<b>Decision record</b>\nNo decision is 3 months old yet, so there is nothing to evaluate. "
                    "Every decision is stored and will be scored automatically.")
        df = pd.DataFrame(rows, columns=["market", "decision", "session", "p0", "sid", "p1"]).dropna()
        df["ret"] = df["p1"] / df["p0"] - 1
        lines = ["<b>Decision record (3 months later)</b>"]
        for (m, dec), g in df.groupby(["market", "decision"]):
            lines.append(f"{m} {explain.LABEL.get(dec, dec)}: {len(g)} decisions, average {g['ret'].mean():+.1%}, "
                         f"up {(g['ret'] > 0).mean():.0%} of the time")
        return "\n".join(lines)


def set_cash(engine: Engine, currency: str, amount: float) -> None:
    with engine.begin() as c:
        c.execute(text("INSERT INTO cash_balances (currency, amount, updated_at) VALUES (:c, :a, now()) "
                       "ON CONFLICT (currency) DO UPDATE SET amount = EXCLUDED.amount, updated_at = now()"),
                  {"c": currency, "a": amount})
        c.execute(text("INSERT INTO audit_log (actor, action, entity, after) VALUES ('investor', 'CASH_SET', 'cash_balances', "
                       "jsonb_build_object('currency', CAST(:c AS text), 'amount', CAST(:a AS numeric)))"),
                  {"c": currency, "a": amount})

