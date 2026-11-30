"""Event files: one JSON per event, validated against schemas/events/<type>.json."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from jsonschema import Draft202012Validator

from .ids import is_valid_id

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas" / "events"

# Types that exist in the contract. Each has a schema file named <type>.json.
EVENT_TYPES = [
    "role.found", "role.screened", "role.dropped", "role.updated", "role.imported",
    "draft.ready", "form.filled", "email.urgent", "stage.changed",
    "interview.invited", "prep.news", "brief.markets", "health.failed",
]

# Who may post which type (the "from" field).
ALLOWED_SENDERS = {
    "role.found": {"scout", "manual"},
    "role.screened": {"gemini"},
    "role.dropped": {"gemini"},
    "role.updated": {"gemini"},
    "role.imported": {"vault-import"},
    "draft.ready": {"claude"},
    "form.filled": {"claude-in-chrome"},
    "email.urgent": {"gemini-triage"},
    "stage.changed": {"claude-inbox", "armaan"},
    "interview.invited": {"claude-inbox"},
    "prep.news": {"grok"},
    "brief.markets": {"grok"},
    "health.failed": {"health"},
}

# Event types that carry no single application.
APPLESS_TYPES = {"brief.markets", "health.failed"}

_validators: dict = {}


def _validator(event_type: str) -> Draft202012Validator:
    if event_type not in _validators:
        schema = json.loads((SCHEMA_DIR / f"{event_type}.json").read_text())
        _validators[event_type] = Draft202012Validator(schema)
    return _validators[event_type]


def validate(event: dict) -> list[str]:
    """Return a list of problems; empty means valid."""
    problems = []
    if not isinstance(event, dict):
        return ["event is not a JSON object"]
    etype = event.get("type")
    if etype not in EVENT_TYPES:
        return [f"unknown event type: {etype!r}"]
    for err in sorted(_validator(etype).iter_errors(event), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "(root)"
        problems.append(f"{loc}: {err.message}")
    if problems:
        return problems
    if event["from"] not in ALLOWED_SENDERS[etype]:
        problems.append(f"sender {event['from']!r} may not post {etype}")
    if etype not in APPLESS_TYPES and not is_valid_id(event["app"]):
        problems.append(f"app is not a valid tracker id: {event['app']!r}")
    return problems


def event_filename(event: dict) -> str:
    at = event["at"].replace(":", "-")
    return f"{at}-{event['from']}-{event['type']}-{event['app'] or 'none'}.json"


def write_event(directory, event: dict) -> Path:
    """Validate and write an event file; raise ValueError if invalid."""
    problems = validate(event)
    if problems:
        raise ValueError("; ".join(problems))
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    text = json.dumps(event, indent=2, sort_keys=True) + "\n"
    path = directory / event_filename(event)
    # Two events of the same type for the same app in the same second would share a name,
    # and the second would silently replace the first. Move the later one on by a second.
    while path.exists() and path.read_text() != text:
        at = datetime.strptime(event["at"], "%Y-%m-%dT%H:%M:%SZ") + timedelta(seconds=1)
        event["at"] = at.strftime("%Y-%m-%dT%H:%M:%SZ")
        text = json.dumps(event, indent=2, sort_keys=True) + "\n"
        path = directory / event_filename(event)
    path.write_text(text)
    return path


def load_event(path) -> dict:
    return json.loads(Path(path).read_text())


FILENAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z-[a-z-]+-[a-z]+\.[a-z]+-.+\.json$")


def filename_ok(name: str) -> bool:
    return bool(FILENAME_RE.match(name))
