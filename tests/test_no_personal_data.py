"""Hard rule 4: this repo is public and holds public firm and role data only.

Generic patterns catch emails, UK phone numbers and UK postcodes. Candidate-specific
strings (name, address) are never written here; set OS_FORBIDDEN (comma-separated) in
the CI secrets to have them checked too.
"""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", "tests"}
PATTERNS = [
    re.compile(r"[\w.+-]+@(hotmail|outlook|gmail|live|icloud|yahoo)\.[a-z.]+", re.I),
    re.compile(r"(\+44\s?|\b0)7\d{3}[\s-]?\d{3}[\s-]?\d{3}\b"),
    re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2}\b"),
]
for extra in filter(None, (s.strip() for s in os.environ.get("OS_FORBIDDEN", "").split(","))):
    PATTERNS.append(re.compile(re.escape(extra), re.I))


def test_no_personal_data():
    hits = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or set(p.relative_to(ROOT).parts) & SKIP:
            continue
        try:
            text = p.read_text()
        except UnicodeDecodeError:
            continue
        for pat in PATTERNS:
            if pat.search(text):
                hits.append(f"{p.relative_to(ROOT)}: {pat.pattern[:30]}")
    assert not hits, hits
