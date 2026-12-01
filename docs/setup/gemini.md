# Gemini setup (about 5 minutes)

> **Not used by default since 1 December 2026.** Free keys can no longer use Google Search grounding, so the verifier now screens through the free Grok Screen routine (`agents/screen.md`). This page only matters if you set the repository variable `SCREENER` to `gemini` with a paid key.

The verifier and the Monday deadline radar call the Gemini API from GitHub Actions in this repo.

## 1. Create the key

1. Open https://aistudio.google.com, choose **Get API key**, then **Create API key**.
2. In this repo: Settings, Secrets and variables, Actions, **New repository secret**. Name `GEMINI_API_KEY`, paste the key. Do the same in `Application-pipeline` (the email triage uses it).
3. Never paste the key into a chat or a file.

## 2. Which model, and what is free

The verifier must run Google Search (to check Trackr and confirm deadlines). On the free tier this works **only on `gemini-2.5-flash`** (and `gemini-2.5-flash-lite`), with 500 grounded requests a day shared between them. On the Gemini 3 models, Google Search is not available on the free tier (checked on Google's pricing page on 30 November 2026). That is why the default is:

    gemini-2.5-flash

The verifier uses a handful of requests a day, so the limit is not a concern.

**Google may retire 2.5 models.** If that happens, runs fail, you get an ntfy alert naming the verifier and the error, and no role is changed. To switch, set a repository variable (not a secret): Settings, Secrets and variables, Actions, Variables, `GEMINI_MODEL`. Options:

- Another free model that supports search, if Google lists one.
- A Gemini 3 model such as `gemini-3.8-flash`, which needs billing turned on for the key. Google gives 5,000 free search queries a month, then charges $14 per 1,000. At this volume that is a few hundred queries a month, so it should stay at £0, but set a budget alert in Google Cloud first.

## 3. Privacy note

On the free tier Google may use the content of requests to improve its products. The verifier only sends public firm and role data, never anything about you.

**Update, 1 December 2026:** Google now refuses `gemini-2.5-flash` for new API keys ("no longer available to new users"), so the default moved to `gemini-3.8-flash`. If Google Search grounding is refused on that model, billing must be enabled on the key's Google project, or set the `GEMINI_MODEL` Actions variable to a model that allows it.
