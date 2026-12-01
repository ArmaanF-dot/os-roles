"""The niche target list (targets/niche-firms.yaml) and firm matching."""
from functools import lru_cache
from pathlib import Path

import yaml

from scripts.oslib.ids import slug

PATH = Path(__file__).resolve().parents[1] / "targets" / "niche-firms.yaml"
KINDS = {
    "advisory-boutique", "market-maker", "quant-prop", "hedge-fund", "private-credit", "mid-market-pe",
    "family-office-wealth", "specialist-asset-manager", "commodities-trader", "specialist-insurer",
}


@lru_cache(maxsize=1)
def load(path: Path = PATH) -> list[dict]:
    return yaml.safe_load(Path(path).read_text())["firms"]


def lookup(firm: str, firms: list[dict] | None = None) -> dict | None:
    """Match a firm name from a role against the list: same slug, or the target's slug
    followed by more words ('Optiver Europe' matches 'Optiver'; 'British Airways' does not match 'Brit')."""
    s = slug(firm)
    for t in firms if firms is not None else load():
        ts = slug(t["name"])
        if s == ts or s.startswith(ts + "-"):
            return t
    return None
