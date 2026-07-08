"""Shared test doubles: a fake requests.Session — no network anywhere."""

from __future__ import annotations

import json
from typing import List, Optional

import pytest


class FakeResponse:
    """Minimal stand-in for requests.Response."""

    def __init__(
        self,
        status_code: int = 200,
        body: Optional[dict] = None,
        headers: Optional[dict] = None,
        text: str = "",
    ) -> None:
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.text = text if body is None else json.dumps(body)

    def json(self):
        if self._body is None:
            raise ValueError("No JSON body")
        return self._body


class FakeSession:
    """Returns queued FakeResponses in order and records every call."""

    def __init__(self, responses: List[FakeResponse]) -> None:
        self._responses = list(responses)
        self.calls: List[dict] = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(
            {"url": url, "params": params, "headers": headers, "timeout": timeout}
        )
        if not self._responses:
            raise AssertionError("FakeSession ran out of queued responses")
        return self._responses.pop(0)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """Neutralize retry/politeness sleeps so tests stay instant."""
    monkeypatch.setattr("tradevodata.client.time.sleep", lambda s: None)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Tests control the API-key env var explicitly."""
    monkeypatch.delenv("TRADEVODATA_API_KEY", raising=False)


AAPL_PAYLOAD = {
    "ticker": "AAPL",
    "as_of": "2024-06-30",
    "count": 2,
    "fundamentals": [
        {
            "concept": "Revenue",
            "fiscal_year": 2023,
            "period_end": "2023-09-30",
            "filed": "2023-11-03",
            "value": 383285000000,
            "latest_value": 383285000000,
            "restated": False,
            "qa_status": "clean",
        },
        {
            "concept": "NetIncome",
            "fiscal_year": 2023,
            "period_end": "2023-09-30",
            "filed": "2023-11-03",
            "value": 96995000000,
            "latest_value": 96995000000,
            "restated": False,
            "qa_status": "clean",
        },
    ],
}
