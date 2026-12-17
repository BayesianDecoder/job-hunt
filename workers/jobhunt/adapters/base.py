"""Shared HTTP helpers for the adapters."""

from __future__ import annotations

import random
import time
from typing import Any

import httpx

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


class SourceBlocked(RuntimeError):
    """The site refused us (403/429): back off rather than push."""


def http_client() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(30.0, connect=15.0),
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"},
    )


def request_json(client: httpx.Client, url: str, *, method: str = "GET", params: dict | None = None,
                 json: Any = None, headers: dict | None = None, retries: int = 2) -> Any:
    """GET/POST and parse JSON. Retries server errors; a 403/429 raises SourceBlocked at once."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = client.request(method, url, params=params, json=json, headers=headers)
        except httpx.TransportError as e:
            last = e
        else:
            if resp.status_code in (403, 429):
                raise SourceBlocked(f"{resp.status_code} from {httpx.URL(url).host}")
            if resp.status_code >= 500:
                last = RuntimeError(f"{resp.status_code} from {httpx.URL(url).host}")
            else:
                resp.raise_for_status()
                return resp.json()
        time.sleep(1.5 * (attempt + 1) + random.random())
    raise RuntimeError(f"request failed: {last}")


def polite_pause(low: float = 1.0, high: float = 3.0) -> None:
    time.sleep(random.uniform(low, high))
