"""Link check: the role's own page must answer, and must not be on Trackr.

Results:
  ok           HTTP 200 (after redirects), or a bot wall (401/403/429) on a real
               careers host, which means the page exists but blocks scripts.
  on_trackr    the URL, or where it redirects, is on the-trackr.com (hard rule 1).
  dead_link    404 or 410, or the host does not resolve.
  unreachable  anything else (5xx, timeout). Transient: the verifier retries on
               its next run and only drops the role after RETRY_DAYS.
"""
from dataclasses import dataclass
from urllib.parse import urlparse

import requests

TRACKR_HOSTS = ("the-trackr.com",)
BOT_WALL = {401, 403, 429, 999}
DEAD = {404, 410}
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)


@dataclass
class LinkResult:
    verdict: str          # ok | on_trackr | dead_link | unreachable
    status: int | None
    final_url: str
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.verdict == "ok"


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def is_trackr(url: str) -> bool:
    h = host(url)
    return any(h == t or h.endswith("." + t) for t in TRACKR_HOSTS)


def check(url: str, session=None, timeout: int = 20) -> LinkResult:
    if not url or not url.startswith(("http://", "https://")):
        return LinkResult("dead_link", None, url or "", "not an http(s) URL")
    if is_trackr(url):
        return LinkResult("on_trackr", None, url, "link is on the-trackr.com")
    s = session or requests
    try:
        resp = s.get(url, allow_redirects=True, timeout=timeout,
                     headers={"User-Agent": USER_AGENT, "Accept-Language": "en-GB,en"})
    except requests.exceptions.ConnectionError as exc:
        text = str(exc)
        if "Name or service not known" in text or "NameResolutionError" in text or "getaddrinfo" in text:
            return LinkResult("dead_link", None, url, "host does not resolve")
        return LinkResult("unreachable", None, url, f"connection error: {type(exc).__name__}")
    except requests.exceptions.RequestException as exc:
        return LinkResult("unreachable", None, url, f"{type(exc).__name__}")
    final = getattr(resp, "url", url) or url
    if is_trackr(final):
        return LinkResult("on_trackr", resp.status_code, final, "redirects to the-trackr.com")
    if resp.status_code == 200:
        return LinkResult("ok", 200, final)
    if resp.status_code in BOT_WALL:
        return LinkResult("ok", resp.status_code, final, "bot wall; page exists")
    if resp.status_code in DEAD:
        return LinkResult("dead_link", resp.status_code, final, f"HTTP {resp.status_code}")
    return LinkResult("unreachable", resp.status_code, final, f"HTTP {resp.status_code}")


if __name__ == "__main__":
    import sys
    for u in sys.argv[1:]:
        print(u, check(u))
