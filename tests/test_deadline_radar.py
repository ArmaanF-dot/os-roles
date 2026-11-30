import json
from datetime import date, datetime, timezone
from pathlib import Path

from scripts import deadline_radar, rolestore
from scripts.oslib import events as ev
from tests.test_verify_screen import FakeGemini, FakeLinks, events_of

NORTH = "northbridge-capital-quant-trading-summer-analyst-summer-2027"


def screened(root, rid, deadline, firm="Northbridge Capital", link="https://careers.northbridge.example/apply"):
    rec = {"id": rid, "firm": firm, "role": "Quant Trading Summer Analyst", "division": "", "programme": "summer-2027",
           "link": link, "source_url": link, "opens": "", "deadline": deadline, "family": "hedge-fund",
           "location": "london", "portal": "greenhouse", "tier": 1, "score": 91, "fit": 9,
           "brief": "briefs/northbridge-capital.md", "on_trackr": False, "found_events": ["x.json"],
           "screened_at": "2026-12-01T07:00:00Z"}
    p = Path(root) / "roles" / "screened" / f"{rid}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec))


def test_radar(tmp_path):
    screened(tmp_path, NORTH, "2027-01-10")
    screened(tmp_path, "old-firm-analyst-summer-2027", "2026-12-01", firm="Old Firm", link="https://old.example/a")
    now = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)
    s = deadline_radar.run(tmp_path, today=date(2026, 12, 7), post=FakeGemini("radar_deadline_moved.json"),
                           link_session=FakeLinks(), now=now)
    assert s["dropped"] == [("old-firm-analyst-summer-2027", "closed")]
    assert s["updated"] == [(NORTH, ["deadline", "score"])]
    upd = events_of(tmp_path, "role.updated")
    assert upd[0]["data"]["changed"]["deadline"] == "2026-12-18" and ev.validate(upd[0]) == []
    assert not (tmp_path / "roles" / "screened" / "old-firm-analyst-summer-2027.json").exists()
    assert (tmp_path / "roles" / "dropped" / "old-firm-analyst-summer-2027.json").exists()
    assert rolestore.records(tmp_path, "screened")[NORTH]["deadline"] == "2026-12-18"


def test_due_only_monday_8_london():
    assert deadline_radar.due(datetime(2026, 12, 7, 8, 10, tzinfo=timezone.utc))       # GMT
    assert deadline_radar.due(datetime(2027, 6, 7, 7, 10, tzinfo=timezone.utc))        # BST
    assert not deadline_radar.due(datetime(2026, 12, 8, 8, 10, tzinfo=timezone.utc))   # Tuesday
