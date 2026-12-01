"""Verifier and screener. Runs on every push of a role.found event or a screen answer.

For each role.found that has not been handled yet:
  1. Trackr by URL: link or source_url on the-trackr.com -> role.dropped on_trackr.
  2. Link check (HTTP 200 or a bot wall; not the-trackr.com).
  3. The search step: site:the-trackr.com check, second-source confirmation of
     programme and deadline, family, location, fit, and the facts for briefs/<firm>.md.
     Two screeners (SCREENER, default grok):
       grok    free. The role is queued in screens/queue/<id>.json; the Grok "Screen"
               routine (agents/screen.md) searches and writes screens/<id>.json; its
               push runs this script again, which reads the answer.
       gemini  Gemini with Google Search grounding (needs a paid key since Dec 2026).
  4. Tier and score computed in scripts/scoring.py (weights 50/30/20).
  5. Post role.screened or role.dropped.

The Trackr check is enforced as far as each screener allows. Gemini's grounding
metadata shows the searches it ran, so a role whose the-trackr.com search never ran
stays pending and an alert is sent. Grok must report the exact query it ran; an
answer without one is thrown back to the queue and an alert is sent. Grok's
second source and news links are link-checked here and dropped if dead.

Usage: python scripts/verify_screen.py
"""
import argparse
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import gemini, link_check, rolestore, scoring, targets  # noqa: E402
from scripts.oslib import events as ev  # noqa: E402
from scripts.oslib import ntfy  # noqa: E402
from scripts.oslib.fail import run_agent  # noqa: E402
from scripts.oslib.timeutil import iso_z, london  # noqa: E402

BATCH = 4
RETRY_DAYS = 3
QUEUE_DIR = "screens/queue"
ANSWER_DIR = "screens"
DONE_DIR = "screens/done"
MAX_NEWS = 5
SCREENER_LABEL = {"gemini": "Gemini with Google Search", "grok": "Grok with web search"}
REAL_ESTATE_WORDS = ("real estate", "property investment", "reit", "proptech")

PROMPT = """You are the verifier for a UK finance internship search. Use Google Search.
For EACH role below:
 1. Search exactly: site:the-trackr.com "{{firm}}" {{programme words}}
    If any the-trackr.com page lists this firm's programme, set on_trackr true and give trackr_url.
 2. Find a second source (not the-trackr.com, ideally the firm's own careers site) that
    confirms the programme exists for this cycle and states its deadline.
 3. Classify: family (one of {families}); location of the role (london, uk for other UK
    cities, abroad); whether it is real estate; whether it is still open; the portal
    (one of {portals}); fit 0-10 for a penultimate-year economics student aiming at a
    high-earning banking route (10 = front-office banking, trading or investing).
 4. niche: true if the firm is a boutique, mid-market or specialist firm (advisory boutique, prop or
    market-making firm, small or mid-size fund, private credit manager, family office, specialist
    insurer or commodity trader) and NOT a bulge-bracket bank, Big Four firm or large household-name
    graduate scheme.
 5. For the firm brief: 2-3 sentences on what the firm does, 1-2 on the division,
    2-3 recent deals or news items from the last 6 months each with date, title and
    a real URL, and one sentence on why it fits a banking route.
Never invent URLs or dates; use null when unsure. Output ONLY one JSON object, no prose:
{{"roles": [{{"id": str, "on_trackr": bool, "trackr_url": str|null, "open": bool,
  "programme_confirmed": bool, "second_source": str|null, "deadline": "YYYY-MM-DD"|"rolling"|null,
  "opens": "YYYY-MM-DD"|null, "family": str, "location": str, "real_estate": bool,
  "portal": str, "niche": bool, "fit": number, "firm_summary": str, "division_notes": str,
  "news": [{{"date": "YYYY-MM-DD", "title": str, "url": str}}], "why_fit": str}}]}}

Roles:
{roles}
"""


def programme_words(programme: str) -> str:
    return "summer internship 2027" if programme == "summer-2027" else "placement 2027"


def role_lines(roles: list[dict]) -> str:
    return "\n".join(
        f'- id={r["id"]}; firm="{r["firm"]}"; role="{r["role"]}"; division="{r.get("division", "")}"; '
        f'programme={r["programme"]} ({programme_words(r["programme"])}); link={r["link"]}; '
        f'stated deadline={r["deadline"]}'
        for r in roles
    )


def build_prompt(roles: list[dict]) -> str:
    return PROMPT.format(families=", ".join(scoring.FAMILIES), portals=", ".join(scoring.PORTALS),
                         roles=role_lines(roles))


def firm_tokens(firm: str) -> list[str]:
    return [t for t in rolestore.firm_slug(firm).split("-") if len(t) > 2 and t not in {"and", "the"}] or \
        [rolestore.firm_slug(firm)]


def trackr_query_ran(firm: str, queries: list[str]) -> bool:
    toks = firm_tokens(firm)
    for q in queries:
        ql = q.lower()
        if "trackr" in ql and any(t in ql for t in toks):
            return True
    return False


def is_real_estate(role: dict) -> bool:
    text = " ".join(str(role.get(k, "")) for k in ("firm", "role", "division")).lower()
    return any(w in text for w in REAL_ESTATE_WORDS)


def _url(u) -> str | None:
    return u if isinstance(u, str) and u.startswith(("http://", "https://")) and not link_check.is_trackr(u) else None


# ---------------------------------------------------------------- Gemini step

def ask_batch(roles: list[dict], post) -> tuple[dict, dict]:
    """Return (results by id, problems by id). Retries singly where needed."""
    results, problems = {}, {}

    def one_call(group: list[dict], single: bool):
        g = gemini.ask(build_prompt(group), post=post)
        data = g.json()
        by_id = {x.get("id"): x for x in data.get("roles", []) if isinstance(x, dict)}
        retry = []
        # A the-trackr.com page in the results is explained when the model flagged a role
        # in this call; if it flagged none, we cannot tell whose page it was, so each role
        # is rechecked alone (and a lone role with a Trackr page is dropped).
        explained = any((by_id.get(r["id"]) or {}).get("on_trackr") for r in group)
        for r in group:
            res = by_id.get(r["id"])
            if res is None or not trackr_query_ran(r["firm"], g.queries):
                retry.append(r)
                continue
            if g.mentions("the-trackr.com") and not res.get("on_trackr") and not explained:
                if not single:
                    retry.append(r)
                    continue
                res = dict(res, on_trackr=True, trackr_url=res.get("trackr_url"),
                           trackr_note="a the-trackr.com page came up in the search")
            results[r["id"]] = res
        return retry

    retry = one_call(roles, single=len(roles) == 1) if roles else []
    for r in retry:
        if len(roles) == 1:
            problems[r["id"]] = "no the-trackr.com search ran, or no result for this role"
            continue
        try:
            again = one_call([r], single=True)
        except (RuntimeError, ValueError) as exc:
            problems[r["id"]] = f"{type(exc).__name__}: {exc}"
            continue
        if again:
            problems[r["id"]] = "no the-trackr.com search ran, or no result for this role"
    return results, problems


# ---------------------------------------------------------------- Grok step

def queue_record(role: dict, at: str) -> dict:
    return {"id": role["id"], "firm": role["firm"], "role": role["role"], "division": role.get("division", ""),
            "programme": role["programme"], "programme_words": programme_words(role["programme"]),
            "link": role["link"], "deadline": role["deadline"], "queued_at": at}


def _link_ok(url, session) -> bool:
    return bool(_url(url)) and link_check.check(url, session=session).ok


def check_grok_answer(role: dict, ans, session) -> tuple[dict | None, str | None]:
    """Return (result in the Gemini shape, None) or (None, problem)."""
    if not isinstance(ans, dict) or ans.get("id") != role["id"]:
        return None, "Grok answer is not a JSON object for this role id"
    query = ans.get("trackr_query")
    if not isinstance(query, str) or not trackr_query_ran(role["firm"], [query]):
        return None, "Grok answer has no the-trackr.com search for this firm"
    if not isinstance(ans.get("on_trackr"), bool):
        return None, "Grok answer has no true/false on_trackr"
    res = dict(ans)
    hits = [u for u in [ans.get("trackr_url"), *(ans.get("trackr_results") or [])]
            if isinstance(u, str) and link_check.is_trackr(u)]
    if hits and not res["on_trackr"]:
        # Grok saw a the-trackr.com page for this firm's programme but said no: trust the page.
        res.update(on_trackr=True, trackr_url=hits[0], trackr_note="a the-trackr.com page came up in the search")
    if res.get("programme_confirmed") and not _link_ok(res.get("second_source"), session):
        res.update(programme_confirmed=False, second_source=None)
    news = [n for n in res.get("news") or [] if isinstance(n, dict)][:MAX_NEWS]
    res["news"] = [n for n in news if _link_ok(n.get("url"), session)]
    return res, None


def grok_step(root: Path, roles: list[dict], pending, now: datetime, at: str, summary: dict,
              session) -> dict:
    """Read Grok's answers; queue roles that have none. Returns results by id."""
    results = {}
    for role in roles:
        rid = role["id"]
        qrel, arel = f"{QUEUE_DIR}/{rid}.json", f"{ANSWER_DIR}/{rid}.json"
        apath = root / arel
        if not apath.exists():
            qpath = root / qrel
            if qpath.exists():
                try:
                    queued = datetime.fromisoformat(rolestore.load_json(qpath)["queued_at"].replace("Z", "+00:00"))
                except (ValueError, KeyError, TypeError):
                    queued = now
                age = (now - queued).days
                if age >= RETRY_DAYS:
                    summary["problems"][rid] = f"queued for Grok for {age} days with no answer (is the Screen routine running?)"
            else:
                pending.write_json(qrel, queue_record(role, at))
            summary["waiting"].append(rid)
            continue
        try:
            ans = rolestore.load_json(apath)
        except (ValueError, OSError):
            ans = None
        res, problem = check_grok_answer(role, ans, session)
        if problem:
            # Throw it back: Grok redoes the role on its next run.
            pending.remove(arel)
            summary["problems"][rid] = problem
            summary["waiting"].append(rid)
            continue
        pending.remove(qrel)
        pending.remove(arel)
        pending.write_json(f"{DONE_DIR}/{rid}.json", ans)
        results[rid] = res
    return results


# ---------------------------------------------------------------- decisions

def decide(role: dict, res: dict, today: date) -> tuple[str, dict]:
    """Return ('screened', record) or ('dropped', {reason, detail})."""
    if res.get("on_trackr"):
        return "dropped", {"reason": "on_trackr",
                           "detail": res.get("trackr_url") or res.get("trackr_note") or "listed on the-trackr.com"}
    if res.get("real_estate"):
        return "dropped", {"reason": "real_estate", "detail": "the screener classed it as real estate"}
    if res.get("open") is False:
        return "dropped", {"reason": "closed", "detail": "second source says applications are closed"}
    family = res.get("family") if res.get("family") in scoring.FAMILIES else "other"
    location = res.get("location") if res.get("location") in scoring.LOCATIONS else ""
    problem = scoring.scope_problem(family, location)
    if problem:
        return "dropped", {"reason": problem, "detail": f"family={family}, location={location or 'unknown'}"}
    deadline = res.get("deadline") if isinstance(res.get("deadline"), str) and (
        res["deadline"] == "rolling" or scoring.days_left(res["deadline"], today) is not None) else role["deadline"]
    if scoring.is_past(deadline, today):
        return "dropped", {"reason": "closed", "detail": f"deadline {deadline} has passed"}
    try:
        fit = max(0.0, min(10.0, float(res.get("fit", 5))))
    except (TypeError, ValueError):
        fit = 5.0
    target = targets.lookup(role["firm"])
    niche = bool(res.get("niche")) or target is not None
    confirmed = bool(res.get("programme_confirmed"))
    tier, score = scoring.score(family, location, fit, deadline, today, niche=niche, confirmed=confirmed)
    portal = res.get("portal") if res.get("portal") in scoring.PORTALS else "other"
    opens = res.get("opens") if isinstance(res.get("opens"), str) else role.get("opens", "")
    rec = {
        "id": role["id"], "firm": role["firm"], "role": role["role"], "division": role.get("division", ""),
        "programme": role["programme"], "link": role["link"], "source_url": role["source_url"],
        "opens": opens or "", "deadline": deadline, "family": family, "location": location,
        "portal": portal, "tier": tier, "score": score,
        "fit": fit,
        "brief": f"briefs/{rolestore.firm_slug(role['firm'])}.md",
        "confirmed": confirmed, "niche": niche, "niche_kind": target["kind"] if target else "", "second_source": _url(res.get("second_source")) or "",
        "on_trackr": False,
    }
    return "screened", rec


def brief_markdown(firm: str, res: dict, roles: list[dict], today: date, screener: str = "gemini") -> str:
    lines = [f"# {firm}", "", f"_Updated {today.isoformat()} by the verifier ({SCREENER_LABEL[screener]}). "
             "Public sources only; spot-check every link._", "",
             "## What the firm does", "", (res.get("firm_summary") or "Not found.").strip(), ""]
    if res.get("division_notes"):
        lines += ["## Division", "", res["division_notes"].strip(), ""]
    lines += ["## Recent deals and news", ""]
    news = [n for n in res.get("news") or [] if isinstance(n, dict) and _url(n.get("url"))]
    lines += [f"- {n.get('date') or 'undated'}: {n.get('title', '').strip()} ([source]({n['url']}))" for n in news] \
        or ["- None found with a working source."]
    lines += ["", "## Why it fits a banking route", "", (res.get("why_fit") or "").strip() or "Not stated.", "",
              "## Roles", ""]
    for r in roles:
        conf = "confirmed" if r.get("confirmed") else "second source not found"
        lines.append(f"- [{r['role']}]({r['link']}) · {r['programme']} · deadline {r['deadline']} · "
                     f"tier {r['tier']}, score {r['score']} · {conf}")
    if any(r.get("second_source") for r in roles):
        lines += ["", "## Sources", ""] + [f"- {r['second_source']}" for r in roles if r.get("second_source")]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- run

def event(etype: str, app: str, data: dict, at: str) -> dict:
    # "gemini" is the shared schema's name for the verifier, whichever screener ran.
    return {"from": "gemini", "type": etype, "app": app, "at": at, "data": data}


def screener_name(screener: str | None, post) -> str:
    if screener:
        return screener
    if post is not None:  # a Gemini stub was passed in (tests)
        return "gemini"
    name = os.environ.get("SCREENER", "").strip().lower() or "grok"
    if name not in SCREENER_LABEL:
        raise RuntimeError(f"SCREENER must be grok or gemini, not {name!r}")
    return name


def run(root: Path = rolestore.ROOT, today: date | None = None, post=None, link_session=None,
        now: datetime | None = None, screener: str | None = None) -> dict:
    root = Path(root)
    screener = screener_name(screener, post)
    now = now or datetime.now(timezone.utc)
    today = today or london(now).date()
    at = iso_z(now)
    pending = rolestore.Pending(root)
    done = rolestore.processed_found_events(root)
    screened = rolestore.records(root, "screened")
    dropped = rolestore.records(root, "dropped")
    summary = {"screened": [], "dropped": [], "waiting": [], "problems": {}}

    to_ask: list[dict] = []
    seen_ids: dict[str, dict] = {}
    for name, found in rolestore.found_events(root):
        if name in done:
            continue
        problems = ev.validate(found) if found else ["not valid JSON"]
        if not problems and found.get("type") != "role.found":
            problems = ["not a role.found event"]
        if problems:
            pending.write_json(f"roles/rejected/{Path(name).stem}.json",
                               {"found_events": [name], "problems": problems, "rejected_at": at})
            summary["problems"][name] = "; ".join(problems)
            continue
        d = found["data"]
        role = {"firm": d["firm"].strip(), "role": d["role"].strip(), "division": d.get("division", "").strip(),
                "programme": d["programme"], "link": d["link"], "source_url": d["source_url"],
                "deadline": d["deadline"], "opens": d.get("opens", ""), "scout_id": found["app"],
                "found_at": found["at"], "found_events": [name]}
        role["id"] = rolestore.canonical_id(role["firm"], role["role"], role["programme"])
        rid = role["id"]

        # Duplicate of a role already handled (or found twice in this run): record, no event.
        existing_kind = "screened" if rid in screened else "dropped" if rid in dropped else None
        if existing_kind:
            rec = (screened if existing_kind == "screened" else dropped)[rid]
            rec = dict(rec, found_events=sorted(set(rec.get("found_events", [])) | {name}))
            (screened if existing_kind == "screened" else dropped)[rid] = rec
            pending.write_json(f"roles/{existing_kind}/{rid}.json", rec)
            continue
        if rid in seen_ids:
            seen_ids[rid]["found_events"].append(name)
            continue
        seen_ids[rid] = role

        if link_check.is_trackr(role["link"]) or link_check.is_trackr(role["source_url"]):
            _drop(pending, role, "on_trackr", "the role's own link or source is on the-trackr.com", at, summary)
            continue
        if is_real_estate(role):
            _drop(pending, role, "real_estate", "real estate is excluded", at, summary)
            continue
        lr = link_check.check(role["link"], session=link_session)
        if lr.verdict == "on_trackr":
            _drop(pending, role, "on_trackr", lr.detail, at, summary)
            continue
        if lr.verdict == "dead_link":
            _drop(pending, role, "dead_link", lr.detail, at, summary)
            continue
        if lr.verdict == "unreachable":
            age = (now - datetime.fromisoformat(role["found_at"].replace("Z", "+00:00"))).days
            if age >= RETRY_DAYS:
                _drop(pending, role, "dead_link", f"unreachable for {age} days ({lr.detail})", at, summary)
            else:
                summary["waiting"].append(rid)
            continue
        to_ask.append(role)

    firm_results: dict[str, tuple[dict, list[dict]]] = {}
    if screener == "grok":
        groups = [(to_ask, grok_step(root, to_ask, pending, now, at, summary, link_session))]
    else:
        groups = []
        for i in range(0, len(to_ask), BATCH):
            group = to_ask[i:i + BATCH]
            results, problems = ask_batch(group, post)
            summary["problems"].update(problems)
            groups.append((group, results))
    for group, results in groups:
        for role in group:
            res = results.get(role["id"])
            if res is None:
                continue
            outcome, info = decide(role, res, today)
            if outcome == "dropped":
                _drop(pending, role, info["reason"], info["detail"], at, summary)
                continue
            rec = dict(info, scout_id=role["scout_id"], found_events=role["found_events"], screened_at=at)
            pending.write_json(f"roles/screened/{rec['id']}.json", rec)
            pending.event(event("role.screened", rec["id"], {
                "tier": rec["tier"], "score": rec["score"], "brief": rec["brief"], "on_trackr": False,
                "family": rec["family"], "portal": rec["portal"]}, at))
            summary["screened"].append(rec["id"])
            firm_results.setdefault(rolestore.firm_slug(role["firm"]), (res, []))[1].append(rec)

    for fslug, (res, recs) in firm_results.items():
        # Keep roles screened earlier for the same firm in the brief's role list.
        earlier = [r for r in screened.values() if rolestore.firm_slug(r["firm"]) == fslug
                   and r["id"] not in {x["id"] for x in recs}]
        pending.write_text(f"briefs/{fslug}.md", brief_markdown(recs[0]["firm"], res, earlier + recs, today,
                                                                  screener))

    if screener == "grok":
        _tidy_queue(root, pending, set(screened) | set(dropped) | {r for r, _ in summary["dropped"]})

    summary["written"] = [str(p.relative_to(root)) for p in pending.flush()]
    return summary


def _tidy_queue(root: Path, pending, handled: set[str]):
    """Take roles already screened or dropped some other way out of Grok's queue."""
    qdir = root / QUEUE_DIR
    for q in sorted(qdir.glob("*.json")) if qdir.is_dir() else []:
        if q.stem in handled:
            pending.remove(f"{QUEUE_DIR}/{q.name}")
            pending.remove(f"{ANSWER_DIR}/{q.name}")


def _drop(pending, role, reason, detail, at, summary):
    rec = {"id": role["id"], "firm": role["firm"], "role": role["role"], "programme": role["programme"],
           "link": role["link"], "source_url": role["source_url"], "reason": reason, "detail": detail,
           "scout_id": role["scout_id"], "found_events": role["found_events"], "dropped_at": at}
    pending.write_json(f"roles/dropped/{role['id']}.json", rec)
    pending.event(event("role.dropped", role["id"], {"reason": reason, "detail": detail[:300]}, at))
    summary["dropped"].append((role["id"], reason))


@run_agent("verifier")
def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    s = run()
    print(f"screened {len(s['screened'])}, dropped {len(s['dropped'])}, waiting {len(s['waiting'])}")
    for rid, reason in s["dropped"]:
        print(f"  dropped {rid}: {reason}")
    if s["problems"]:
        for k, v in s["problems"].items():
            print(f"  problem {k}: {v}")
        ntfy.send("verifier problem", f"verifier: {len(s['problems'])} role(s) left unverified; see the Actions log")
        sys.exit(1)


if __name__ == "__main__":
    main()
