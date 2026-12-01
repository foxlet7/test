from app.signals import risk


def pct_fee(qty, price):
    return 0.00178 * qty * price


def us_fee(qty, price):
    return 2.07 if qty > 0 else 0.0


def size(**kw):
    base = dict(equity=5000.0, cash=5000.0, open_positions=0, entry_high=27.0, stop=25.0, fee=pct_fee,
                risk_pct=0.005, edge_r=0.153)
    base.update(kw)
    return risk.size_position(**base)


def test_loss_at_stop_including_fees_never_exceeds_budget():
    d = size()
    assert d.approved and d.max_loss <= 5000 * 0.005 + 1e-9
    assert d.qty == 11  # 12 x 2.00 = 24 + both fees 1.11 = 25.11 > 25, so 11


def test_max_positions_enforced():
    d = size(open_positions=2)
    assert not d.approved and "maximum 2" in d.reason


def test_risk_ceiling_cannot_be_exceeded():
    assert not size(risk_pct=0.02).approved


def test_us_minimum_fee_kills_small_trades():
    # 881 USD account, 0.5% risk = 4.41 USD, round trip fees 4.14: expected gain cannot cover it
    d = size(equity=881.51, cash=306.78, entry_high=50.0, stop=47.0, fee=us_fee)
    assert not d.approved


def test_not_enough_cash():
    d = size(cash=20.0)
    assert not d.approved


def test_stop_must_be_below_entry():
    assert not size(stop=27.0).approved
