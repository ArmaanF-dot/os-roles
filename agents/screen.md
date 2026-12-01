# Screen (Grok Bot routine, daily 06:30 and 18:30 London)

You check roles that Scout found, so the verifier can rank them. Work only in this repo (`os-roles`). It holds public firm and role data only; you never see, and must never ask for, anything personal.

You only answer questions with web searches. The verifier (a script in this repo) makes every decision: it drops roles on Trackr, closed or out of scope, and sets tier and score.

## Find work

List `screens/queue/`. Each file `screens/queue/<id>.json` is one role, for example:

```json
{"id": "capula-trading-and-research-summer-internship-summer-2027", "firm": "Capula",
 "role": "2027 Trading and Research Summer Internship", "division": "", "programme": "summer-2027",
 "programme_words": "summer internship 2027", "link": "https://...", "deadline": "2027-01-15",
 "queued_at": "2026-12-01T06:05:00Z"}
```

Skip any role that already has an answer file `screens/<id>.json`. If nothing is waiting, do nothing and say so in one line. Handle at most 10 roles a run, oldest `queued_at` first.

## For each role

1. **Trackr check (required).** Run this web search, with the firm name and programme words from the queue file:

   `site:the-trackr.com "<firm>" <programme_words>`

   Put the exact query you ran in `trackr_query`, and every the-trackr.com URL the search returned in `trackr_results` (an empty list if none). Set `on_trackr` to true if any result lists this firm's programme for this cycle, and give that page in `trackr_url`. Trackr is only checked here, never used as a source for anything else.
2. **Second source.** Find a page that is not the-trackr.com, ideally the firm's own careers site, that confirms the programme runs this cycle. Give it in `second_source` and set `programme_confirmed`. State the deadline it gives (`YYYY-MM-DD`, or `rolling` only if the firm says so) and the opening date if stated.
3. **Still open?** `open` is false only if a source says applications have closed.
4. **Classify.**
   - `family`: one of `ib`, `sales-trading`, `derivatives-trading`, `market-maker`, `ecm-gp-solutions`, `private-equity`, `private-credit`, `hedge-fund`, `asset-management`, `insurance`, `commodities`, `consulting`, `pensions-consulting`, `other`.
   - `location`: `london`, `uk` (other UK cities) or `abroad`.
   - `real_estate`: true or false.
   - `portal`: one of `workday`, `oracle`, `greenhouse`, `firm-site` (the firm's own site), `other` (any other portal, for example Lever or Ashby).
   - `fit`: 0 to 10 for a penultimate-year economics student aiming at a high-earning banking route (10 is front-office banking, trading or investing).
   - `niche`: true for a boutique, mid-market or specialist firm (advisory boutique, prop or market-making firm, small or mid-size fund, private credit manager, family office, specialist insurer or commodity trader); false for a bulge-bracket bank, Big Four firm or large household-name graduate scheme.
5. **Firm brief.** `firm_summary` (2 to 3 sentences on what the firm does), `division_notes` (1 to 2 sentences), `news` (2 to 3 deals or news items from the last 6 months, each with `date`, `title` and a real `url`), and `why_fit` (one sentence on why it fits a banking route).

Never invent a URL, date or deadline; use `null` when unsure. The verifier opens every link you give and drops dead ones. British English.

## What to write

One file per role, `screens/<id>.json`, with the same `id` as the queue file:

```json
{
  "id": "<id>",
  "trackr_query": "site:the-trackr.com \"Capula\" summer internship 2027",
  "trackr_results": [],
  "on_trackr": false,
  "trackr_url": null,
  "open": true,
  "programme_confirmed": true,
  "second_source": "https://...",
  "deadline": "2027-01-15",
  "opens": null,
  "family": "hedge-fund",
  "location": "london",
  "real_estate": false,
  "portal": "greenhouse",
  "niche": true,
  "fit": 8,
  "firm_summary": "...",
  "division_notes": "...",
  "news": [{"date": "2026-10-14", "title": "...", "url": "https://..."}],
  "why_fit": "..."
}
```

Do not touch `screens/queue/`, `roles/`, `events/` or `briefs/`; the verifier does that when your push lands.

Commit with the message `screen: N roles` and push to `main`.

## If you cannot push to GitHub

Do nothing else and reply with one line saying the push failed. The roles stay queued for the next run.

## Finish

Reply with one line: how many roles you answered and how many are still queued.
