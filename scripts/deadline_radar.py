"""Deadline radar (Gemini). Mondays 08:00 London.

Rechecks every role in roles/screened/:
  - deadline already passed           -> role.dropped closed (no API call)
  - link now dead or on Trackr         -> role.dropped dead_link / on_trackr
  - Gemini with Google Search: listed on the-trackr.com now -> role.dropped on_trackr;
    applications closed -> role.dropped closed; deadline, opens or link changed ->
    role.updated (with the new score when urgency moves it).
Dropped roles move from roles/screened/ to roles/dropped/.

The Gemini step runs only when SCREENER=gemini (it needs a paid key since Dec 2026).
With the default free Grok screener, the radar does the deadline and link checks only.

Usage: python scripts/deadline_radar.py [--force]   (--force skips the Monday 08:00 check)
"""
import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import gemini, link_check, rolestore, scoring  # noqa: E402
from scripts.oslib import ntfy  # noqa: E402
from scripts.oslib.fail import run_agent  # noqa: E402
from scripts.oslib.timeutil import iso_z, london  # noqa: E402
from scripts.verify_screen import BATCH, event, programme_words, screener_name, trackr_query_ran  # noqa: E402

PROMPT = """You are rechecking open UK finance internship roles. Use Google Search.
For EACH role below:
 1. Search exactly: site:the-trackr.com "{{firm}}" {{programme words}}
    If a the-trackr.com page lists this firm's programme, set on_trackr true and give trackr_url.
 2. Check the firm's own careers site: is the programme still open, what is the current
    deadline and opening date, and is there a newer application link?
Never invent URLs or dates; use null when unsure. Output ONLY one JSON object:
{{"roles": [{{"id": str, "on_trackr": bool, "trackr_url": str|null, "open": bool|null,
  "deadline": "YYYY-MM-DD"|"rolling"|null, "opens": "YYYY-MM-DD"|null, "link": str|null}}]}}

Roles:
{roles}
"""


def build_prompt(roles: list[dict]) -> str:
    return PROMPT.format(roles="\n".join(
        f'- id={r["id"]}; firm="{r["firm"]}"; role="{r["role"]}"; programme={r["programme"]} '
        f'({programme_words(r["programme"])}); link={r["link"]}; current deadline={r["deadline"]}'
        for r in roles))


def recheck(group: list[dict], post) -> tuple[dict, dict]:
    results, problems = {}, {}
    for attempt in (group, None):
        todo = group if attempt is not None else [r for r in group if r["id"] not in results and r["id"] not in problems]
        if not todo:
            break
        batches = [todo] if attempt is not None else [[r] for r in todo]
        for b in batches:
            try:
                g = gemini.ask(build_prompt(b), post=post)
                by_id = {x.get("id"): x for x in g.json().get("roles", []) if isinstance(x, dict)}
            except (RuntimeError, ValueError) as exc:
                if attempt is None:
                    problems[b[0]["id"]] = f"{type(exc).__name__}: {exc}"
                continue
            for r in b:
                res = by_id.get(r["id"])
                if res is None or not trackr_query_ran(r["firm"], g.queries):
                    if attempt is None:
                        problems[r["id"]] = "no the-trackr.com search ran, or no result for this role"
                    continue
                if g.mentions("the-trackr.com") and not res.get("on_trackr"):
                    if len(b) > 1:
                        continue  # retried alone below
                    res = dict(res, on_trackr=True)
                results[r["id"]] = res
    return results, problems


def run(root: Path = rolestore.ROOT, today: date | None = None, post=None, link_session=None,
        now: datetime | None = None) -> dict:
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    today = today or london(now).date()
    at = iso_z(now)
    pending = rolestore.Pending(root)
    summary = {"updated": [], "dropped": [], "problems": {}}
    live = []

    def drop(rec, reason, detail):
        out = dict(rec, reason=reason, detail=detail, dropped_at=at)
        pending.remove(f"roles/screened/{rec['id']}.json")
        pending.write_json(f"roles/dropped/{rec['id']}.json", out)
        pending.event(event("role.dropped", rec["id"], {"reason": reason, "detail": detail[:300]}, at))
        summary["dropped"].append((rec["id"], reason))

    for rid, rec in rolestore.records(root, "screened").items():
        if scoring.is_past(rec["deadline"], today):
            drop(rec, "closed", f"deadline {rec['deadline']} has passed")
            continue
        lr = link_check.check(rec["link"], session=link_session)
        if lr.verdict in ("on_trackr", "dead_link"):
            drop(rec, lr.verdict, lr.detail)
            continue
        live.append(rec)

    if screener_name(None, post) != "gemini":
        live = []
    for i in range(0, len(live), BATCH):
        group = live[i:i + BATCH]
        results, problems = recheck(group, post)
        summary["problems"].update(problems)
        for rec in group:
            res = results.get(rec["id"])
            if res is None:
                continue
            if res.get("on_trackr"):
                drop(rec, "on_trackr", res.get("trackr_url") or "listed on the-trackr.com")
                continue
            if res.get("open") is False:
                drop(rec, "closed", "careers site says applications are closed")
                continue
            changed = {}
            new_deadline = res.get("deadline")
            if isinstance(new_deadline, str) and new_deadline != rec["deadline"] and (
                    new_deadline == "rolling" or scoring.days_left(new_deadline, today) is not None):
                if scoring.is_past(new_deadline, today):
                    drop(rec, "closed", f"deadline moved to {new_deadline}, now passed")
                    continue
                changed["deadline"] = new_deadline
            if isinstance(res.get("opens"), str) and scoring.days_left(res["opens"], today) is not None \
                    and res["opens"] != rec.get("opens"):
                changed["opens"] = res["opens"]
            new_link = res.get("link")
            if isinstance(new_link, str) and new_link != rec["link"] and new_link.startswith("https://") \
                    and not link_check.is_trackr(new_link) and link_check.check(new_link, session=link_session).ok:
                changed["link"] = new_link
            _, new_score = scoring.score(rec["family"], rec["location"], _fit_back(rec),
                                         changed.get("deadline", rec["deadline"]), today,
                                         niche=rec.get("niche", False), confirmed=rec.get("confirmed", True))
            if new_score != rec["score"]:
                changed["score"] = str(new_score)
            if changed:
                out = dict(rec, **{k: (int(v) if k == "score" else v) for k, v in changed.items()}, updated_at=at)
                pending.write_json(f"roles/screened/{rec['id']}.json", out)
                pending.event(event("role.updated", rec["id"], {"changed": changed}, at))
                summary["updated"].append((rec["id"], sorted(changed)))

    pending.flush()
    return summary


def _fit_back(rec: dict) -> float:
    return float(rec.get("fit", 5))


def due(now: datetime | None = None) -> bool:
    t = london(now)
    return t.weekday() == 0 and t.hour == 8


@run_agent("deadline-radar")
def main(argv=None):
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--force", action="store_true")
    a = args.parse_args(argv)
    if not a.force and not due():
        print("not Monday 08:00 London; nothing to do")
        return
    s = run()
    print(f"updated {len(s['updated'])}, dropped {len(s['dropped'])}")
    if s["problems"]:
        for k, v in s["problems"].items():
            print(f"  problem {k}: {v}")
        ntfy.send("deadline radar problem", f"deadline-radar: {len(s['problems'])} role(s) not rechecked")
        sys.exit(1)


if __name__ == "__main__":
    main()
