"""Files under roles/, briefs/ and events/ in os-roles.

roles/found/<scout id>.json     written by Scout (Grok)
roles/screened/<id>.json        written by the verifier; synced to os-core
roles/dropped/<id>.json         written by the verifier or the deadline radar
roles/rejected/<event>.json     a role.found the verifier could not read (bad JSON or schema)
briefs/<firm slug>.md           one brief per firm, with linked sources
events/<name>.json              role.found from Scout; role.screened/dropped/updated from Gemini

Every write goes through a Pending batch that is flushed at the very end of a
run, so a failure part-way leaves the repo unchanged (hard rule 10).
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from scripts.oslib import events as ev
from scripts.oslib.ids import make_id, slug

ROOT = Path(__file__).resolve().parents[1]
_YEARS = re.compile(r"\b(20\d\d(\s*[-/]\s*(20)?\d\d)?|'\d\d)\b")


def canonical_id(firm: str, role: str, programme: str) -> str:
    """make_id(firm, role without years, programme, ''), e.g.
    rothschild-and-co-leveraged-finance-summer-analyst-summer-2027."""
    clean = _YEARS.sub(" ", role)
    return make_id(firm, clean, programme, "")


def firm_slug(firm: str) -> str:
    return slug(firm)


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def records(root: Path, kind: str) -> dict[str, dict]:
    """All records in roles/<kind>/, keyed by file stem."""
    d = Path(root) / "roles" / kind
    return {p.stem: load_json(p) for p in sorted(d.glob("*.json"))} if d.is_dir() else {}


def found_events(root: Path) -> list[tuple[str, dict]]:
    out = []
    d = Path(root) / "events"
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        if "-role.found-" not in p.name:
            continue
        try:
            out.append((p.name, load_json(p)))
        except json.JSONDecodeError:
            out.append((p.name, {}))
    return out


def processed_found_events(root: Path) -> set[str]:
    done = set()
    for kind in ("screened", "dropped", "rejected"):
        for rec in records(root, kind).values():
            done.update(rec.get("found_events", []))
    return done


@dataclass
class Pending:
    root: Path
    files: dict[str, str] = field(default_factory=dict)   # relative path -> text
    moves: list[tuple[str, str]] = field(default_factory=list)
    new_events: list[dict] = field(default_factory=list)

    def write_json(self, rel: str, obj: dict):
        self.files[rel] = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    def write_text(self, rel: str, text: str):
        self.files[rel] = text

    def remove(self, rel: str):
        self.moves.append((rel, ""))

    def event(self, event: dict):
        problems = ev.validate(event)
        if problems:
            raise ValueError(f"invalid {event.get('type')} for {event.get('app')}: {'; '.join(problems)}")
        self.new_events.append(event)

    def flush(self) -> list[Path]:
        written = []
        for rel, text in self.files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
            written.append(p)
        for rel, _ in self.moves:
            p = self.root / rel
            if p.exists():
                p.unlink()
        for e in self.new_events:
            written.append(ev.write_event(self.root / "events", e))
        return written
