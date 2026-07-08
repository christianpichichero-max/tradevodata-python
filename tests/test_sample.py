"""load_sample: download-and-cache behavior plus CSV typing — no network."""

from __future__ import annotations

import os

import pandas as pd
import pytest

from tradevodata import load_sample
from tradevodata.sample import SAMPLE_COLUMNS, SAMPLE_URL, _read_sample_csv

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "sample_snippet.csv")


class FakeDownloadResponse:
    def __init__(self, content: bytes, status_code: int = 200) -> None:
        self.content = content
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


@pytest.fixture
def isolated_cache(tmp_path, monkeypatch):
    """Point the sample cache at a temp dir so tests never touch the real one."""
    path = str(tmp_path / "tradevodata_sample_v1.csv")
    monkeypatch.setattr("tradevodata.sample._cache_path", lambda: path)
    return path


@pytest.fixture
def fake_download(monkeypatch):
    """Serve the fixture CSV instead of hitting GitHub; count downloads."""
    with open(FIXTURE, "rb") as f:
        content = f.read()
    calls = []

    def fake_get(url, timeout=None):
        calls.append(url)
        return FakeDownloadResponse(content)

    monkeypatch.setattr("tradevodata.sample.requests.get", fake_get)
    return calls


def test_read_sample_csv_types():
    df = _read_sample_csv(FIXTURE)

    assert list(df.columns) == SAMPLE_COLUMNS
    assert len(df) == 4

    # Dates parsed.
    assert pd.api.types.is_datetime64_any_dtype(df["period_end"])
    assert pd.api.types.is_datetime64_any_dtype(df["first_filed"])
    assert df["first_filed"].iloc[0] == pd.Timestamp("2023-11-03")

    # "True"/"False" strings coerced to real booleans.
    assert df["restated"].dtype == bool
    assert df["filed_reliable"].dtype == bool
    assert df["restated"].tolist() == [False, False, True, False]
    assert df["filed_reliable"].tolist() == [True, True, True, False]

    # Values numeric; PIT semantics visible: the restated EPS row keeps its
    # first-reported (pre-split) value in original_value.
    eps = df[df["concept"] == "EPSDiluted"].iloc[0]
    assert eps["original_value"] == 11.89
    assert eps["latest_value"] == 2.97

    # lag_days numeric, and the flagged row carries its FLAG verdict.
    assert df["lag_days"].tolist() == [34, 34, 33, 407]
    assert df["qa_status"].iloc[3].startswith("FLAG:")


def test_load_sample_downloads_once_then_caches(isolated_cache, fake_download):
    df1 = load_sample()
    assert fake_download == [SAMPLE_URL]
    assert os.path.exists(isolated_cache)

    df2 = load_sample()  # second call must hit the cache, not the network
    assert fake_download == [SAMPLE_URL]
    pd.testing.assert_frame_equal(df1, df2)


def test_load_sample_refresh_redownloads(isolated_cache, fake_download):
    load_sample()
    load_sample(refresh=True)
    assert fake_download == [SAMPLE_URL, SAMPLE_URL]


def test_load_sample_needs_no_api_key(isolated_cache, fake_download, monkeypatch):
    monkeypatch.delenv("TRADEVODATA_API_KEY", raising=False)
    df = load_sample()  # the whole point: works with zero credentials
    assert len(df) == 4
