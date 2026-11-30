"""Tracker id helper. Identical copy lives in os-roles and os-core."""
import re
import unicodedata

PROGRAMMES = {"summer-2027", "placement-2027-28"}


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def make_id(firm: str, role: str, programme: str, year: int | str) -> str:
    """slug of firm-role-programme-year, e.g. morgan-stanley-st-placement-2027."""
    parts = [slug(firm), slug(role), slug(programme), slug(str(year))]
    return "-".join(p for p in parts if p)


ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def is_valid_id(value: str) -> bool:
    return bool(ID_RE.match(value))
