"""Verifier tests run on recorded Gemini responses; they never call Gemini or the web."""
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from scripts import gemini, link_check, rolestore, verify_screen
from scripts.oslib import events as ev

FIX = Path(__file__).parent / "fixtures" / "gemini"
TODAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc)


class FakeResp:
    def __init__(self, status, url):
        self.status_code, self.url = status, url


class FakeLinks:
    """Every link answers 200 unless listed."""
    def __init__(self, statuses=None, redirects=None):
        self.statuses, self.redirects, self.calls = statuses or {}, redirects or {}, []

    def get(self, url, **kw):
        self.calls.append(url)
        return FakeResp(self.statuses.get(url, 200), self.redirects.get(url, url))


class FakeGemini:
    def __init__(self, *names):
        self.queue = [json.loads((FIX / n).read_text()) for n in names]
        self.prompts = []

    def __call__(self, url, body, key):
        assert body["tools"] == [{"google_search": {}}]
        self.prompts.append(body["contents"][0]["parts"][0]["text"])
        if not self.queue:
            raise AssertionError("unexpected extra Gemini call")
        return self.queue.pop(0)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(gemini, "MIN_GAP_SECONDS", 0)


def found(root, firm, role, link, deadline="2027-01-10", source_url=None, at="2026-12-01T06:12:00Z",
          programme="summer-2027"):
    e = {"from": "scout", "type": "role.found", "app": rolestore.slug(f"{firm} {role}"), "at": at,
         "data": {"firm": firm, "role": role, "division": "", "programme": programme, "link": link,
                  "source_url": source_url or link, "deadline": deadline}}
    return ev.write_event(Path(root) / "events", e).name


def events_of(root, etype):
    return [ev.load_event(p) for p in sorted((Path(root) / "events").glob(f"*-{etype}-*.json"))]


def test_full_run(tmp_path):
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst 2027", "https://careers.northbridge.example/apply")
    found(tmp_path, "Kestrel Bank", "Investment Banking Summer Analyst", "https://kestrel.example/apply")
    found(tmp_path, "Osprey Partners", "Summer Analyst", "https://the-trackr.com/osprey")
    found(tmp_path, "Heron Securities", "Sales and Trading Summer Analyst", "https://heron.example/gone")
    found(tmp_path, "Lark Real Estate", "Real Estate Investment Summer Analyst", "https://lark.example/apply")
    fake = FakeGemini("verify_batch.json")
    links = FakeLinks({"https://heron.example/gone": 404})

    s = verify_screen.run(tmp_path, today=TODAY, post=fake, link_session=links, now=NOW)

    north = "northbridge-capital-quant-trading-summer-analyst-summer-2027"
    assert s["screened"] == [north]
    assert dict(s["dropped"]) == {
        "kestrel-bank-investment-banking-summer-analyst-summer-2027": "on_trackr",
        "osprey-partners-summer-analyst-summer-2027": "on_trackr",
        "heron-securities-sales-and-trading-summer-analyst-summer-2027": "dead_link",
        "lark-real-estate-real-estate-investment-summer-analyst-summer-2027": "real_estate",
    }
    assert not s["problems"]
    assert len(fake.prompts) == 1                                  # one batched call
    assert "the-trackr.com/osprey" not in links.calls               # Trackr link never fetched

    rec = json.loads((tmp_path / "roles" / "screened" / f"{north}.json").read_text())
    assert rec["tier"] == 1 and rec["family"] == "hedge-fund" and rec["on_trackr"] is False
    assert rec["score"] == 50 + 28 + 9                              # tier, fit 9*2+London 10, 40 days out
    scr = events_of(tmp_path, "role.screened")
    assert [e["app"] for e in scr] == [north] and all(ev.validate(e) == [] for e in scr)
    assert {e["app"] for e in events_of(tmp_path, "role.dropped")} == set(dict(s["dropped"]))

    brief = (tmp_path / "briefs" / "northbridge-capital.md").read_text()
    assert "https://news.example/northbridge-macro" in brief
    assert "not a url" not in brief                                 # unlinked claims are left out
    assert not (tmp_path / "briefs" / "kestrel-bank.md").exists()

    # Second run: nothing pending, no calls, nothing new.
    before = sorted(p.name for p in (tmp_path / "events").iterdir())
    s2 = verify_screen.run(tmp_path, today=TODAY, post=FakeGemini(), link_session=links, now=NOW)
    assert s2["screened"] == [] and s2["dropped"] == []
    assert sorted(p.name for p in (tmp_path / "events").iterdir()) == before


def test_trackr_search_is_enforced(tmp_path):
    """Gemini skipped the Trackr search for one role: retry it alone; a Trackr page in
    the results drops it even though the model said on_trackr false."""
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst 2027", "https://careers.northbridge.example/apply")
    found(tmp_path, "Kestrel Bank", "Investment Banking Summer Analyst", "https://kestrel.example/apply")
    fake = FakeGemini("verify_no_trackr_query.json", "verify_single_trackr_hit.json")
    s = verify_screen.run(tmp_path, today=TODAY, post=fake, link_session=FakeLinks(), now=NOW)
    assert len(fake.prompts) == 2
    assert dict(s["dropped"]) == {"kestrel-bank-investment-banking-summer-analyst-summer-2027": "on_trackr"}


def test_role_stays_pending_when_trackr_search_never_runs(tmp_path):
    found(tmp_path, "Kestrel Bank", "Investment Banking Summer Analyst", "https://kestrel.example/apply")
    fake = FakeGemini("verify_no_trackr_query.json")
    s = verify_screen.run(tmp_path, today=TODAY, post=fake, link_session=FakeLinks(), now=NOW)
    assert s["screened"] == [] and s["dropped"] == []
    assert "kestrel-bank-investment-banking-summer-analyst-summer-2027" in s["problems"]
    assert events_of(tmp_path, "role.screened") == [] and events_of(tmp_path, "role.dropped") == []


def test_gemini_error_leaves_state_unchanged(tmp_path):
    found(tmp_path, "Kestrel Bank", "Investment Banking Summer Analyst", "https://kestrel.example/apply")
    before = sorted(p.name for p in tmp_path.rglob("*"))

    def boom(url, body, key):
        raise RuntimeError("Gemini HTTP 400: Search Grounding is not supported for this model.")
    with pytest.raises(RuntimeError):
        verify_screen.run(tmp_path, today=TODAY, post=boom, link_session=FakeLinks(), now=NOW)
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def test_out_of_scope_abroad_tier2(tmp_path):
    found(tmp_path, "Fjord Asset Management", "Graduate Intern", "https://fjord.example/apply")
    s = verify_screen.run(tmp_path, today=TODAY, post=FakeGemini("verify_abroad_tier2.json"),
                          link_session=FakeLinks(), now=NOW)
    assert s["dropped"] == [("fjord-asset-management-graduate-intern-summer-2027", "out_of_scope")]


def test_duplicate_found_twice_is_screened_once(tmp_path):
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst 2027", "https://careers.northbridge.example/apply")
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst", "https://careers.northbridge.example/apply",
          at="2026-12-01T06:13:00Z")
    fake = FakeGemini("verify_north_only.json")
    s = verify_screen.run(tmp_path, today=TODAY, post=fake, link_session=FakeLinks(), now=NOW)
    assert len(s["screened"]) == 1 and len(events_of(tmp_path, "role.screened")) == 1
    rec = json.loads(next((tmp_path / "roles" / "screened").glob("*.json")).read_text())
    assert len(rec["found_events"]) == 2


def test_unreachable_waits_then_drops(tmp_path):
    found(tmp_path, "Heron Securities", "Summer Analyst", "https://heron.example/slow", at="2026-11-30T06:00:00Z")
    links = FakeLinks({"https://heron.example/slow": 503})
    s = verify_screen.run(tmp_path, today=TODAY, post=FakeGemini(), link_session=links, now=NOW)
    assert s["waiting"] and not s["dropped"]
    later = datetime(2026, 12, 4, 7, 0, tzinfo=timezone.utc)
    s = verify_screen.run(tmp_path, today=date(2026, 12, 4), post=FakeGemini(), link_session=links, now=later)
    assert s["dropped"] == [("heron-securities-summer-analyst-summer-2027", "dead_link")]


def test_bad_found_event_is_rejected_not_retried(tmp_path):
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "2026-12-01T06-12-00Z-scout-role.found-x.json").write_text("{not json")
    s = verify_screen.run(tmp_path, today=TODAY, post=FakeGemini(), link_session=FakeLinks(), now=NOW)
    assert s["problems"]
    s = verify_screen.run(tmp_path, today=TODAY, post=FakeGemini(), link_session=FakeLinks(), now=NOW)
    assert not s["problems"]


def test_canonical_id_strips_years():
    assert rolestore.canonical_id("Rothschild & Co", "Leveraged Finance Summer Analyst 2027", "summer-2027") == \
        "rothschild-and-co-leveraged-finance-summer-analyst-summer-2027"
    assert rolestore.canonical_id("Mako", "Trader Placement 2027-28", "placement-2027-28") == \
        "mako-trader-placement-placement-2027-28"


def test_gemini_parse_and_errors():
    raw = json.loads((FIX / "verify_batch.json").read_text())
    g = gemini.parse_response(raw)
    assert g.mentions("the-trackr.com") and len(g.json()["roles"]) == 2
    with pytest.raises(RuntimeError):
        gemini.parse_response(json.loads((FIX / "error_grounding.json").read_text()))
    no_search = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
    with pytest.raises(RuntimeError, match="did not run any Google Search"):
        gemini.ask("x", post=lambda u, b, k: no_search)


def test_default_model_is_free_grounding_model(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert gemini.model_name() == "gemini-3.8-flash"
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    assert gemini.model_name() == "gemini-3.8-flash"


def test_link_check():
    links = FakeLinks({"https://a.example/403": 403, "https://a.example/404": 404, "https://a.example/500": 500},
                      {"https://a.example/moved": "https://www.the-trackr.com/x"})
    assert link_check.check("https://a.example/ok", session=links).ok
    assert link_check.check("https://a.example/403", session=links).ok
    assert link_check.check("https://a.example/404", session=links).verdict == "dead_link"
    assert link_check.check("https://a.example/500", session=links).verdict == "unreachable"
    assert link_check.check("https://a.example/moved", session=links).verdict == "on_trackr"
    assert link_check.check("https://app.the-trackr.com/role", session=links).verdict == "on_trackr"
    assert "https://app.the-trackr.com/role" not in links.calls


def test_listed_firm_is_niche_and_gets_bonus(tmp_path):
    found(tmp_path, "Optiver Europe", "Trading Summer Internship", "https://optiver.example/apply")
    s = verify_screen.run(tmp_path, today=TODAY, post=FakeGemini("verify_niche_listed.json"),
                          link_session=FakeLinks(), now=NOW)
    rid = "optiver-europe-trading-summer-internship-summer-2027"
    assert s["screened"] == [rid]
    rec = json.loads((tmp_path / "roles" / "screened" / f"{rid}.json").read_text())
    assert rec["niche"] is True and rec["niche_kind"] == "market-maker"
    assert rec["tier"] == 1 and rec["score"] == 50 + 28 + 9 + 5


def test_niche_flag_from_gemini_needs_a_second_source(tmp_path):
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst 2027", "https://careers.northbridge.example/apply")
    verify_screen.run(tmp_path, today=TODAY, post=FakeGemini("verify_niche_unconfirmed.json"),
                      link_session=FakeLinks(), now=NOW)
    rec = next(iter(rolestore.records(tmp_path, "screened").values()))
    assert rec["niche"] is True and rec["niche_kind"] == "" and rec["confirmed"] is False
    assert rec["score"] == 50 + 28 + 9                  # no bonus without confirmation


def test_non_niche_control(tmp_path):
    found(tmp_path, "Northbridge Capital", "Quant Trading Summer Analyst 2027", "https://careers.northbridge.example/apply")
    verify_screen.run(tmp_path, today=TODAY, post=FakeGemini("verify_not_niche.json"),
                      link_session=FakeLinks(), now=NOW)
    rec = next(iter(rolestore.records(tmp_path, "screened").values()))
    assert rec["niche"] is False and rec["score"] == 87
