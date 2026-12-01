import re
from datetime import date

import pytest

from scripts import scoring, targets
from scripts.oslib.ids import slug

FIRMS = targets.load()


def test_list_is_well_formed():
    assert 80 <= len(FIRMS) <= 200
    assert len({slug(f["name"]) for f in FIRMS}) == len(FIRMS), "duplicate firm"
    for f in FIRMS:
        assert set(f) == {"name", "kind", "family", "site"}, f
        assert f["kind"] in targets.KINDS, f
        assert f["family"] in scoring.FAMILY_TIER, f      # real families only, never 'other'
        assert re.match(r"^https://www\.[a-z0-9.-]+\.[a-z]+$", f["site"]), f


def test_list_obeys_hard_rules():
    text = " ".join(f"{f['name']} {f['site']}" for f in FIRMS).lower()
    assert "trackr" not in text
    assert not any(w in text for w in ("real estate", "realty", "property"))


def test_every_kind_is_used_and_covers_tier_1():
    assert {f["kind"] for f in FIRMS} == targets.KINDS
    assert {scoring.tier_for(f["family"]) for f in FIRMS} >= {1, 2}


def test_lookup_matches_on_word_boundaries():
    assert targets.lookup("Optiver")["name"] == "Optiver"
    assert targets.lookup("Optiver Europe B.V.")["name"] == "Optiver"
    assert targets.lookup("Jane Street Capital")["name"] == "Jane Street"
    assert targets.lookup("British Airways") is None          # not 'Brit'
    assert targets.lookup("Hgfinance") is None                 # not 'Hg'
    assert targets.lookup("Goldman Sachs") is None


def test_niche_bonus_needs_confirmation_and_never_changes_tier():
    today = date(2026, 12, 1)
    base = scoring.score("market-maker", "london", 8, "2027-01-10", today)
    niche = scoring.score("market-maker", "london", 8, "2027-01-10", today, niche=True)
    unconfirmed = scoring.score("market-maker", "london", 8, "2027-01-10", today, niche=True, confirmed=False)
    assert niche == (1, base[1] + scoring.NICHE_BONUS)
    assert unconfirmed == base
    assert scoring.score("ib", "london", 10, "2026-12-05", today, niche=True)[1] == 100   # capped
    # A niche Tier 3 role never outranks an equivalent Tier 1 role.
    t3 = scoring.score("consulting", "london", 10, "2026-12-05", today, niche=True)
    t1 = scoring.score("ib", "london", 6, "2027-03-01", today)
    assert t3[1] < t1[1]


def test_scout_prompt_covers_the_plan():
    from pathlib import Path
    text = (Path(__file__).parents[1] / "agents" / "scout.md").read_text()
    for needle in ("targets/niche-firms.yaml", "last-checked.json", "15 firms", "LinkedIn", "efinancialcareers",
                   "firm's own", "needs-fix.md", "found_via"):
        assert needle.lower() in text.lower(), needle
