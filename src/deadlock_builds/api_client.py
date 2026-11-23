"""HTTP client for querying public builds from api.deadlock-api.com."""

from __future__ import annotations

import json
from typing import Any
import urllib.request

DEADLOCK_API_BASE = "https://api.deadlock-api.com/v1"


def fetch_build_by_id(build_id: int, timeout: float = 15.0) -> dict[str, Any]:
    """Fetch the latest version of a published Deadlock build by numeric Build ID."""
    url = f"{DEADLOCK_API_BASE}/builds?build_id={int(build_id)}"
    req = urllib.request.Request(url, headers={"User-Agent": "deadlock-builds/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, list) or not data:
        raise LookupError(f"No build found on deadlock-api.com for build_id={build_id}")
    # API may return multiple versions; pick most recently updated
    data.sort(key=lambda b: (b.get("hero_build") or {}).get("last_updated_timestamp", 0), reverse=True)
    return data[0]
