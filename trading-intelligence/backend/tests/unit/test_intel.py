from datetime import date

import numpy as np
import pandas as pd

from app.intel.decisions import Holding, PortfolioContext, decide
from app.intel.features import fundamentals_at
from app.intel.scoring import MarketView, pct

BULL = MarketView(70, "bullish", True, 70, 40, [])
BEAR = MarketView(20, "bearish", False, 20, 90, [])


def row(**kw) -> pd.Series:
    base = dict(score=75.0, price=100.0, sma50=97.0, sma200=90.0, atr14=2.0, ext_atr=1.5, vol60=0.25,
                s_technical=75.0, s_risk=60.0, s_participation=60.0, s_fundamentals=70.0, s_market=60.0,
                s_catalysts=50.0, invalidation=92.0, coverage=1.0, sector="Technology", event_risk=False,
                f_quality=70.0, f_value=50.0, c_reaction=None, name="Test", price_date=date(2026, 11, 30))
    base.update(kw)
    return pd.Series(base, name=kw.pop("name_", "TEST"))


def empty_pf():
    return PortfolioContext(1000.0, 1000.0, {})


def test_strong_opportunity_in_good_market_is_strong_buy():
    d = decide(row(), BULL, empty_pf())
    assert d.decision == "STRONG_BUY" and d.buy_now and d.entry_low <= 100 <= d.entry_high
    assert 0 < d.target_weight <= 0.30 and d.invalidation == 92.0


def test_never_buy_a_broken_trend_even_if_cheap():
    d = decide(row(price=80, sma50=85, sma200=90, s_technical=20, score=50), BULL, empty_pf())
    assert d.decision == "AVOID"


def test_extended_price_means_wait_for_entry():
    # price 100, 50-day average 88, ATR 2: stretched by 6 ATR
    d = decide(row(sma50=88.0, sma200=80.0, ext_atr=6.0, invalidation=85.0), BULL, empty_pf())
    assert d.decision == "WATCH" and not d.buy_now and d.entry_high < 100


def test_bearish_market_turns_buy_into_watch():
    assert decide(row(score=68, s_technical=60), BEAR, empty_pf()).decision == "WATCH"


def test_cheap_for_a_reason_is_flagged():
    d = decide(row(f_quality=20, f_value=80, score=60), BULL, empty_pf())
    assert any("cheap for a good reason" in r for r in d.risks)


def test_holding_in_normal_correction_is_hold_not_sell():
    pf = PortfolioContext(1000, 500, {"TEST": Holding("TEST", 5, 95, 470, 0.3, "Technology", 60)})
    d = decide(row(price=94, sma50=97, sma200=90, score=58, s_technical=55), BULL, pf)
    assert d.decision == "HOLD" and "normal dip" in d.state_note


def test_holding_with_broken_thesis_is_sell():
    pf = PortfolioContext(1000, 500, {"TEST": Holding("TEST", 5, 95, 400, 0.3, "Technology", 40)})
    d = decide(row(price=80, sma50=85, sma200=90, score=35, s_technical=20), BULL, pf)
    assert d.decision == "SELL" and "reasons for owning it are gone" in d.state_note


def test_concentrated_holding_is_reduced():
    pf = PortfolioContext(1000, 0, {"TEST": Holding("TEST", 6, 90, 600, 0.6, "Technology", 70)})
    assert decide(row(), BULL, pf).decision == "REDUCE"


def test_full_portfolio_requires_a_clearly_better_idea():
    hs = {f"H{i}": Holding(f"H{i}", 1, 10, 150, 0.15, f"S{i}", 70) for i in range(5)}
    d = decide(row(score=74, sector="Other"), BULL, PortfolioContext(1000, 100, hs))
    assert d.decision == "WATCH" and any("isn't clearly better" in r for r in d.risks)


def test_sector_concentration_blocks_new_buy():
    hs = {"A": Holding("A", 1, 10, 300, 0.3, "Technology", 70), "B": Holding("B", 1, 10, 250, 0.25, "Technology", 70)}
    assert decide(row(), BULL, PortfolioContext(1000, 450, hs)).decision == "WATCH"


def test_loss_if_invalidated_is_capped():
    d = decide(row(invalidation=70.0), BULL, empty_pf())  # 30% downside
    assert d.target_weight * 0.30 <= 0.03 + 1e-9


def test_percentile_rank_direction():
    s = pd.Series([1.0, 2.0, 3.0, np.nan])
    assert list(pct(s).round(1)[:3]) == [33.3, 66.7, 100.0]
    assert pct(s, higher_is_better=False).iloc[0] > pct(s, higher_is_better=False).iloc[2]


def _facts(rows):
    return pd.DataFrame(rows, columns=["metric", "period_start", "period_end", "value", "filed"])


def test_fundamentals_are_point_in_time_and_period_matched():
    D = date
    facts = _facts([
        ("revenue", D(2024, 1, 1), D(2024, 12, 31), 100.0, D(2025, 2, 10)),
        ("net_income", D(2024, 1, 1), D(2024, 12, 31), 20.0, D(2025, 2, 10)),
        ("revenue", D(2025, 1, 1), D(2025, 12, 31), 120.0, D(2026, 2, 10)),
        ("net_income", D(2025, 1, 1), D(2025, 12, 31), 30.0, D(2026, 2, 10)),
        ("revenue", D(2023, 1, 1), D(2023, 12, 31), 80.0, D(2024, 2, 10)),
    ])
    early = fundamentals_at(facts, D(2025, 6, 1), 10.0)  # 2025 figures not yet published
    assert early["net_margin"] == 0.2 and round(early["rev_growth"], 3) == 0.25
    late = fundamentals_at(facts, D(2026, 6, 1), 10.0)
    assert late["net_margin"] == 0.25
    # a missing profit figure must not be paired with another year's revenue
    partial = fundamentals_at(facts[~((facts["metric"] == "net_income") & (facts["period_end"] == D(2025, 12, 31)))],
                              D(2026, 6, 1), 10.0)
    assert partial["net_margin"] == 0.2  # 2024/2024, not 2024 profit over 2025 revenue


def test_messages_use_plain_language():
    from app.intel.explain import decision_text

    jargon = ["thesis", "volatil", "regime", "ATR", "200-day", "percentile", "correlation", "exposure", "confidence"]
    pf = PortfolioContext(1000, 500, {"TEST": Holding("TEST", 5, 95, 400, 0.3, "Technology", 40)})
    for r, pfx in ((row(), empty_pf()), (row(ext_atr=6.0, sma50=88.0, sma200=80.0, invalidation=85.0), empty_pf()),
                   (row(price=80, sma50=85, sma200=90, score=35, s_technical=20, vol60=0.7), pf)):
        d = decide(r, BEAR if r["price"] == 80 else BULL, pfx)
        text = decision_text(d, r, BULL, "US", "USD", None, 1000.0, 4.14).lower()
        for word in jargon:
            assert word.lower() not in text, (word, d.decision)


def test_unaffordable_stock_is_not_a_buy_for_a_small_account():
    d = decide(row(price=430.0, sma50=420.0, sma200=380.0, atr14=8.0, invalidation=400.0), BULL,
               PortfolioContext(881.0, 306.0, {}))
    assert d.decision == "WATCH" and any("costs more than" in r for r in d.risks)


def test_names_are_shown_not_just_codes():
    from datetime import date as D

    from app.intel.explain import brief_text, display_name

    assert display_name("2222", "Saudi Arabian Oil Company").startswith("Saudi Aramco")
    assert display_name("4030", None).startswith("Bahri")
    assert display_name("AAPL", "Apple Inc.") == "Apple (AAPL)"
    rows = [(s, None, "WATCH", 70.0, "more people have been buying it", "the overall market is weak right now")
            for s in ("2222", "4030", "4190")]
    text = brief_text("SA", D(2026, 12, 1), MarketView(25, "falling", False, 30, 90, ["x"]), rows, [], [])
    assert "Saudi Aramco" in text and "Bahri" in text
    assert text.count("the overall market is weak") == 1  # said once, not per stock
