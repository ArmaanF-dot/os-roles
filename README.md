# os-roles

Public repo. Public firm and role data only. Grok Bot works here (and Gemini, if a paid key is ever set); nothing personal ever goes in (a test enforces it).

Layout and contracts: see `application-os-plan.md` in the private os-core repo and the build brief. Shared helpers in `scripts/oslib/` are identical to the copy in `os-core`; change them only through workstream A.

    pip install -r requirements.txt && pytest

## What lives here

- `agents/` prompts for the Grok Bot routines: `scout.md`, `screen.md`, `markets.md`, `interview-news.md`.
- `scripts/verify_screen.py` (runs on every `role.found` push), `scripts/deadline_radar.py` (Mondays 08:00 London), `scripts/link_check.py`, `scripts/scoring.py`, `scripts/gemini.py`.
- `roles/{found,screened,dropped,rejected}/`, `screens/`, `briefs/`, `markets/`, `events/`, `requests/` data.
- `docs/setup/grok-bot.md` and `docs/setup/gemini.md` for the two things only you can set up.
- Tests use recorded Gemini responses in `tests/fixtures/gemini/`; they never call Gemini or the web.

Screening is free by default (repo variable `SCREENER` unset or `grok`): the verifier queues each role in `screens/queue/`, the Grok Screen routine answers in `screens/<id>.json` (with the exact Trackr query it ran), and its push runs the verifier again, which link-checks Grok's sources and decides. `SCREENER=gemini` brings back the Gemini route, which now needs a paid key.

One-way flow: Scout posts `role.found`; the verifier posts `role.screened`, `role.dropped` or `role.updated`. `os-core` copies only those three (never `role.found`).

Niche discovery: `targets/niche-firms.yaml` (about 110 boutiques, prop and market-making firms, mid-market funds, private credit, family offices and specialist firms) is rotated through by Scout, 15 firms a day; `targets/last-checked.json` tracks coverage. Niche roles get a small score bonus in `scripts/scoring.py`; the tier is unchanged.
