"""The free sample: 40 large-cap US companies, no API key required.

``load_sample()`` is the zero-friction way in — it downloads the public
point-in-time sample once, caches it in your temp directory, and hands you a
typed DataFrame. Same semantics as the paid API, at 40-company scale.
"""

from __future__ import annotations

import os
import tempfile

import pandas as pd
import requests

SAMPLE_URL = (
    "https://raw.githubusercontent.com/christianpichichero-max/"
    "pit-fundamentals/main/data/pit_fundamentals_history.csv"
)

_CACHE_FILENAME = "tradevodata_sample_v1.csv"

#: Columns of the sample CSV (and of the frame ``load_sample`` returns).
SAMPLE_COLUMNS = [
    "ticker",
    "cik",
    "concept",
    "xbrl_tag",
    "fiscal_year",
    "period_end",
    "first_filed",
    "lag_days",
    "filed_reliable",
    "original_value",
    "latest_value",
    "restated",
    "qa_status",
]

_DATE_COLUMNS = ("period_end", "first_filed")
_BOOL_COLUMNS = ("filed_reliable", "restated")


def _cache_path() -> str:
    return os.path.join(tempfile.gettempdir(), _CACHE_FILENAME)


def _read_sample_csv(path_or_buffer) -> pd.DataFrame:
    """Parse the sample CSV into a typed DataFrame (dates and bools coerced)."""
    df = pd.read_csv(path_or_buffer)
    for col in _DATE_COLUMNS:
        df[col] = pd.to_datetime(df[col])
    for col in _BOOL_COLUMNS:
        if df[col].dtype == object:
            # CSV serializes bools as the strings "True"/"False".
            df[col] = df[col].map(lambda v: str(v).strip().lower() == "true")
        else:
            df[col] = df[col].astype(bool)
    return df


def load_sample(refresh: bool = False) -> pd.DataFrame:
    """Load the free point-in-time fundamentals sample. No API key needed.

    Downloads the public sample CSV (40 large-cap US companies, 7 concepts,
    up to 12 fiscal years, ~3,200 rows) on first call and caches it in your
    system temp directory; later calls read the cache.

    The point-in-time promise, in two columns: ``period_end`` is when the
    fiscal period ended, ``first_filed`` is when the numbers actually became
    public (the 10-K filing). Join your backtest on ``first_filed`` — joining
    on ``period_end`` is lookahead bias. ``lag_days`` is the gap between them.

    Honest limits: annual (10-K) data only, US large caps only in this
    sample, 7 concepts. The full universe (5,212 companies, 313k+ rows) is
    the paid API — https://tradevodata.com, $49/mo.

    Args:
        refresh: If True, re-download even if a cached copy exists.

    Returns:
        DataFrame with columns ``ticker, cik, concept, xbrl_tag, fiscal_year,
        period_end, first_filed, lag_days, filed_reliable, original_value,
        latest_value, restated, qa_status``. ``period_end`` / ``first_filed``
        are datetimes; ``filed_reliable`` / ``restated`` are booleans.

    Raises:
        requests.HTTPError: If the download fails (only reached when there is
            no usable cached copy).
    """
    path = _cache_path()
    if refresh or not os.path.exists(path):
        response = requests.get(SAMPLE_URL, timeout=60)
        response.raise_for_status()
        # Write atomically-ish: tmp file then replace, so a failed download
        # never leaves a truncated cache behind.
        tmp_path = path + ".part"
        with open(tmp_path, "wb") as f:
            f.write(response.content)
        os.replace(tmp_path, path)
    return _read_sample_csv(path)
