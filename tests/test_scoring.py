from datetime import date

from scripts import scoring

TODAY = date(2026, 12, 1)


def test_tiers_follow_criteria():
    assert scoring.tier_for("ib") == 1
    assert scoring.tier_for("market-maker") == 1
    assert scoring.tier_for("insurance") == 2
    assert scoring.tier_for("pensions-consulting") == 3
    assert scoring.tier_for("other") is None


def test_scope_rules():
    assert scoring.scope_problem("ib", "abroad") is None              # abroad only for Tier 1
    assert scoring.scope_problem("asset-management", "abroad") == "out_of_scope"
    assert scoring.scope_problem("consulting", "uk") is None
    assert scoring.scope_problem("other", "london") == "out_of_scope"
    assert scoring.scope_problem("ib", "london", real_estate=True) == "real_estate"


def test_weights_50_30_20():
    tier, s = scoring.score("ib", "london", 10, "2026-12-05", TODAY)
    assert (tier, s) == (1, 100)
    tier, s = scoring.score("consulting", "uk", 0, "2027-06-01", TODAY)
    assert (tier, s) == (3, 10 + 6 + 5)


def test_urgency():
    assert scoring.urgency("2026-12-08", TODAY) == 20
    assert scoring.urgency("2026-12-15", TODAY) == 17
    assert scoring.urgency("rolling", TODAY) == scoring.ROLLING_URGENCY
    assert scoring.is_past("2026-11-30", TODAY)
    assert not scoring.is_past("rolling", TODAY)
