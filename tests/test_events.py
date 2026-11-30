import json
from pathlib import Path

import pytest

from scripts.oslib import events

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "events"


@pytest.mark.parametrize("etype", events.EVENT_TYPES)
def test_valid_fixture_passes(etype):
    ev = json.loads((FIX / "valid" / f"{etype}.json").read_text())
    assert events.validate(ev) == []


@pytest.mark.parametrize("etype", events.EVENT_TYPES)
def test_invalid_fixture_fails(etype):
    ev = json.loads((FIX / "invalid" / f"{etype}.json").read_text())
    assert events.validate(ev) != []


def test_unknown_type():
    assert "unknown event type" in events.validate({"type": "nope"})[0]


def test_wrong_sender_rejected():
    ev = json.loads((FIX / "valid" / "role.screened.json").read_text())
    ev["from"] = "scout"
    assert events.validate(ev)


def test_on_trackr_true_never_valid_for_screened():
    ev = json.loads((FIX / "valid" / "role.screened.json").read_text())
    ev["data"]["on_trackr"] = True
    assert events.validate(ev)


def test_write_event_roundtrip(tmp_path):
    ev = json.loads((FIX / "valid" / "role.found.json").read_text())
    path = events.write_event(tmp_path, ev)
    assert events.filename_ok(path.name)
    assert events.load_event(path) == ev


def test_write_event_rejects_invalid(tmp_path):
    ev = json.loads((FIX / "invalid" / "role.found.json").read_text())
    with pytest.raises(ValueError):
        events.write_event(tmp_path, ev)
    assert list(tmp_path.iterdir()) == []
