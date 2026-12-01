# Grok Bot setup (about 15 minutes)

You need SuperGrok. This repo is public, so Grok can only ever see public firm and role data.

## 1. Create the bot

1. Open Grok, then Bots (or Agents), and create a new bot named **Scout**.
2. Connect GitHub when it asks, and grant access to **`ArmaanF-dot/os-roles` only**. Do not give it `Application-pipeline` (that repo holds your personal data).
3. Allow it to read and write contents (commit and push to `main`).

## 2. Create four routines

For each, the prompt is one line. Use the repo name exactly.

| Routine | Schedule (Europe/London) | Prompt |
|---|---|---|
| Scout | Every day 06:00 | `Read agents/scout.md in ArmaanF-dot/os-roles and follow it.` |
| Screen | Every day 06:30 and 18:30 | `Read agents/screen.md in ArmaanF-dot/os-roles and follow it.` |
| Markets brief | Mon to Fri 07:00 | `Read agents/markets.md in ArmaanF-dot/os-roles and follow it.` |
| Interview news | Every hour | `Read agents/interview-news.md in ArmaanF-dot/os-roles and follow it.` |

If the routine asks for a time zone, choose Europe/London so summer time is handled for you.

## 3. Test it once

1. Run Scout manually. Within a few minutes there should be a commit `scout: N roles` on `main` with files in `roles/found/` and `events/`.
2. Within about five minutes of that push, the **verify-screen** action runs (Actions tab). It drops dead links and real estate straight away and queues the rest in `screens/queue/`.
3. Run Screen manually. It should push `screen: N roles` with files in `screens/`. That push runs **verify-screen** again, which adds `roles/screened/`, `roles/dropped/` and `briefs/`.
4. Check that no role in `roles/screened/` is one you know is on Trackr. Tell Claude if one is.

## If GitHub does not work for Grok

The prompts say what to do: Grok emails its result with the subject `[OS-EVENT]`. A `role.found` email is **not** converted automatically, because it would skip the Trackr check. If you get one, copy its events into `events/` in this repo by hand (or ask Claude to), and the verifier takes it from there.
