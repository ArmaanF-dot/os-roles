"""ntfy alerts. Messages carry only firm, role and the action, never personal details."""
import os

import requests


def send(title: str, message: str, priority: int = 3, topic: str | None = None) -> bool:
    topic = topic or os.environ.get("NTFY_TOPIC")
    if not topic:
        print(f"[ntfy skipped: no NTFY_TOPIC] {title}: {message}")
        return False
    resp = requests.post(
        f"https://ntfy.sh/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": title, "Priority": str(priority)},
        timeout=15,
    )
    return resp.ok
