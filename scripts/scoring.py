"""Tier and score from criteria.public.md: tier weight 50, fit 30, deadline urgency 20.

Gemini supplies facts (family, location, a 0-10 fit judgement, deadline); the
numbers are computed here so the same role always gets the same score.
"""
import re
from datetime import date

FAMILY_TIER = {
    "ib": 1, "sales-trading": 1, "derivatives-trading": 1, "market-maker": 1,
    "ecm-gp-solutions": 1, "private-equity": 1, "private-credit": 1, "hedge-fund": 1,
    "asset-management": 2, "insurance": 2, "commodities": 2,
    "consulting": 3, "pensions-consulting": 3,
}
FAMILIES = list(FAMILY_TIER) + ["other"]
TIER_POINTS = {1: 50, 2: 30, 3: 10}
LOCATION_POINTS = {"london": 10, "uk": 6, "abroad": 0}
LOCATIONS = tuple(LOCATION_POINTS)
PORTALS = ("workday", "oracle", "greenhouse", "firm-site", "other")
NICHE_BONUS = 5  # boutiques, prop shops and specialist firms get far fewer applicants
ROLLING_URGENCY = 12  # rolling roles fill early, so treat them as fairly urgent

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def tier_for(family: str) -> int | None:
    """None means out of scope (family 'other' or unknown)."""
    return FAMILY_TIER.get(family)


def scope_problem(family: str, location: str, real_estate: bool = False) -> str | None:
    """Return a role.dropped reason if the role is out of scope, else None."""
    if real_estate:
        return "real_estate"
    tier = tier_for(family)
    if tier is None:
        return "out_of_scope"
    if location not in LOCATIONS:
        return "out_of_scope"
    if location == "abroad" and tier != 1:
        return "out_of_scope"
    return None


def days_left(deadline: str, today: date) -> int | None:
    if not deadline or deadline == "rolling" or not _DATE.match(deadline):
        return None
    return (date.fromisoformat(deadline) - today).days


def is_past(deadline: str, today: date) -> bool:
    d = days_left(deadline, today)
    return d is not None and d < 0


def urgency(deadline: str, today: date) -> int:
    d = days_left(deadline, today)
    if d is None:
        return ROLLING_URGENCY
    if d < 0:
        return 0
    if d <= 7:
        return 20
    if d <= 14:
        return 17
    if d <= 30:
        return 13
    if d <= 60:
        return 9
    return 5


def fit_points(fit10: float, location: str) -> int:
    fit10 = max(0.0, min(10.0, float(fit10)))
    return min(30, round(fit10 * 2) + LOCATION_POINTS.get(location, 0))


def score(family: str, location: str, fit10: float, deadline: str, today: date,
          niche: bool = False, confirmed: bool = True) -> tuple[int, int]:
    """Return (tier, score 0-100). Call scope_problem first.

    A niche role gets NICHE_BONUS on top of tier, fit and urgency, but only once a second
    source confirms the programme exists; the tier itself never changes."""
    tier = tier_for(family)
    if tier is None:
        raise ValueError(f"family {family!r} has no tier")
    total = TIER_POINTS[tier] + fit_points(fit10, location) + urgency(deadline, today)
    if niche and confirmed:
        total += NICHE_BONUS
    return tier, max(0, min(100, total))
