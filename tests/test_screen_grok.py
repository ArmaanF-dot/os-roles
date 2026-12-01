"""The free Grok screener: queue, answer, checks. No network: links use a fake session."""
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

from scripts import rolestore, scoring, verify_screen
from tests.test_verify_screen import FakeLinks, events_of, found

TODAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]
RID = "northbridge-capital-quant-trading-summer-analyst-summer-2027"


def answer(**over):
    a = {"id": RID, "trackr_query": 'site:the-trackr.com "Northbridge Capital" summer internship 2027',
         "trackr_results": [], "on_trackr": False, "trackr_url": None, "open": True,
         "programme_confirmed": True, "second_source": "https://careers.northbridge.example/summer-2027",
         "deadline": "2027-01-10", "opens": None, "family": "hedge-fund", "location": "london",
         "real_estate": False, "portal": "greenhouse", "niche": True, "fit": 9,
         "firm_summary": "A London hedge fund.", "division_notes": "Systematic futures.",
         "news": [{"date": "2026-10-14", "title": "Raises $2bn", "url": "https://news.example/a"},
                  {"date": "2026-10-01", "title": "Dead", "url": "https://news.example/gone"}],
         "why_fit": "Front-office trading."}
    a.update(over)
    return a


def write_answer(root, a):
    p = Path(root) / "screens" / f"{a['id']}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(a))


def run(root, links=None, now=NOW, today=TODAY):
    return verify_screen.run(root, today=today, link_session=links or FakeLinks(), now=now, screener="grok")


def setup(tmp_path):
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst 2027", "https://careers.northbridge.example/apply")


def test_default_screener_is_grok(monkeypatch):
    monkeypatch.delenv("SCREENER", raising=False)
    assert verify_screen.screener_name(None, None) == "grok"
    monkeypatch.setenv("SCREENER", "gemini")
    assert verify_screen.screener_name(None, None) == "gemini"


def test_queue_then_answer_then_screened(tmp_path):
    setup(tmp_path)
    s = run(tmp_path)
    assert s["waiting"] == [RID] and not s["problems"] and not s["screened"]
    q = json.loads((tmp_path / "screens/queue" / f"{RID}.json").read_text())
    assert q["firm"] == "Northbridge Capital" and q["programme_words"] == "summer internship 2027"

    write_answer(tmp_path, answer())
    s = run(tmp_path, FakeLinks({"https://news.example/gone": 404}))
    assert s["screened"] == [RID] and not s["problems"]
    assert not (tmp_path / "screens/queue" / f"{RID}.json").exists()
    assert not (tmp_path / "screens" / f"{RID}.json").exists()
    assert (tmp_path / "screens/done" / f"{RID}.json").exists()
    rec = rolestore.records(tmp_path, "screened")[RID]
    assert rec["confirmed"] and rec["niche"] and rec["tier"] == 1
    brief = (tmp_path / "briefs/northbridge-capital.md").read_text()
    assert "Grok with web search" in brief and "news.example/a" in brief and "news.example/gone" not in brief
    assert events_of(tmp_path, "role.screened")[0]["from"] == "gemini"  # schema's name for the verifier

    s = run(tmp_path)  # nothing left to do
    assert not s["screened"] and not s["waiting"] and not s["written"]


def test_answer_without_trackr_query_is_thrown_back(tmp_path):
    setup(tmp_path)
    run(tmp_path)
    write_answer(tmp_path, answer(trackr_query="Northbridge Capital careers"))
    s = run(tmp_path)
    assert RID in s["problems"] and not s["screened"]
    assert not (tmp_path / "screens" / f"{RID}.json").exists()
    assert (tmp_path / "screens/queue" / f"{RID}.json").exists()


def test_trackr_page_in_results_drops_the_role(tmp_path):
    setup(tmp_path)
    run(tmp_path)
    write_answer(tmp_path, answer(trackr_results=["https://app.the-trackr.com/uk-finance/northbridge"]))
    s = run(tmp_path)
    assert dict(s["dropped"]) == {RID: "on_trackr"}


def test_dead_second_source_means_unconfirmed(tmp_path):
    setup(tmp_path)
    run(tmp_path)
    write_answer(tmp_path, answer())
    run(tmp_path, FakeLinks({"https://careers.northbridge.example/summer-2027": 404}))
    rec = rolestore.records(tmp_path, "screened")[RID]
    assert rec["confirmed"] is False and rec["second_source"] == ""


def test_closed_role_dropped(tmp_path):
    setup(tmp_path)
    run(tmp_path)
    write_answer(tmp_path, answer(open=False))
    assert dict(run(tmp_path)["dropped"]) == {RID: "closed"}


def test_no_answer_for_days_alerts(tmp_path):
    setup(tmp_path)
    run(tmp_path)
    s = run(tmp_path, now=datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc), today=date(2026, 12, 4))
    assert "no answer" in s["problems"][RID]


def test_queue_tidied_when_role_dropped_elsewhere(tmp_path):
    setup(tmp_path)
    run(tmp_path)
    # Link now dead: dropped before the search step, so the queue entry goes too.
    later = datetime(2026, 12, 2, 7, 0, tzinfo=timezone.utc)
    s = run(tmp_path, FakeLinks({"https://careers.northbridge.example/apply": 404}), now=later)
    assert dict(s["dropped"]) == {RID: "dead_link"}
    assert not (tmp_path / "screens/queue" / f"{RID}.json").exists()


def test_screen_prompt_lists_match_scoring():
    text = (ROOT / "agents/screen.md").read_text()
    fam_line = next(line for line in text.splitlines() if "`family`: one of" in line)
    port_line = next(line for line in text.splitlines() if "`portal`: one of" in line)
    assert set(re.findall(r"`([a-z-]+)`", fam_line)) - {"family"} == set(scoring.FAMILIES)
    assert {p for p in re.findall(r"`([a-z-]+)`", port_line)} - {"portal"} == set(scoring.PORTALS)


def test_radar_skips_gemini_with_grok_screener(tmp_path, monkeypatch):
    from scripts import deadline_radar
    monkeypatch.delenv("SCREENER", raising=False)
    rec = {"id": RID, "firm": "Northbridge Capital", "role": "Quant Trading", "programme": "summer-2027",
           "link": "https://careers.northbridge.example/apply", "deadline": "2027-01-10", "family": "hedge-fund",
           "location": "london", "fit": 9, "score": 80, "tier": 1}
    d = tmp_path / "roles/screened"
    d.mkdir(parents=True)
    (d / f"{RID}.json").write_text(json.dumps(rec))
    s = deadline_radar.run(tmp_path, today=TODAY, link_session=FakeLinks(), now=NOW)
    assert not s["problems"] and not s["dropped"]
