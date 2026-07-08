"""HTTP client for the Tradevo Data point-in-time fundamentals API.

One endpoint, one promise: ask what was knowable about a company on a date,
and that's exactly — and only — what you get back.

Honest limits, stated up front: annual (10-K/10-K/A) data only, US companies
only, 7 concepts, 5,000 requests/day and 2,500 distinct tickers/day per key.
Full docs: https://tradevodata.com/docs
"""

from __future__ import annotations

import datetime as dt
import os
import time
from typing import Iterable, List, Optional, Union

import pandas as pd
import requests

from .errors import AuthError, RateLimitError, TickerNotFoundError, TradevoDataError

DEFAULT_BASE_URL = "https://tradevodata.com"
ENV_KEY = "TRADEVODATA_API_KEY"

#: The seven concepts the API serves. Passing anything else returns a 400.
CONCEPTS = (
    "Revenue",
    "NetIncome",
    "Assets",
    "StockholdersEquity",
    "OperatingCashFlow",
    "EPSDiluted",
    "DilutedShares",
)

#: Columns of the DataFrame returned by :meth:`Client.fundamentals`.
FUNDAMENTALS_COLUMNS = [
    "ticker",
    "as_of",
    "concept",
    "fiscal_year",
    "period_end",
    "filed",
    "value",
    "latest_value",
    "restated",
    "qa_status",
]

# Retry policy: transient 5xx only, never 429 (the daily quota is real —
# retrying a 429 would just burn requests without ever succeeding).
_MAX_RETRIES = 2
_BACKOFF_BASE_SECONDS = 0.5

DateLike = Union[str, dt.date, dt.datetime]


def _format_as_of(as_of: DateLike) -> str:
    """Normalize an as_of argument to the YYYY-MM-DD string the API expects."""
    if isinstance(as_of, dt.datetime):
        return as_of.date().isoformat()
    if isinstance(as_of, dt.date):
        return as_of.isoformat()
    return str(as_of).strip()


def _error_message(response: requests.Response) -> str:
    """Pull the API's {"error": "..."} message out of a failing response."""
    try:
        body = response.json()
        if isinstance(body, dict) and isinstance(body.get("error"), str):
            return body["error"]
    except ValueError:
        pass
    return f"HTTP {response.status_code} from Tradevo Data."


def _parse_retry_after(response: requests.Response) -> Optional[int]:
    """Parse the Retry-After header (seconds until 00:00 UTC reset), if present."""
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


class Client:
    """Client for the Tradevo Data API ($49/mo, key issued instantly).

    Args:
        api_key: Your API key (starts with ``tvd_``). If omitted, read from
            the ``TRADEVODATA_API_KEY`` environment variable.
        base_url: API root. You almost never need to change this.
        timeout: Per-request timeout in seconds.
        session: Optional pre-configured :class:`requests.Session` (mainly
            for testing or connection pooling across clients).

    Raises:
        AuthError: If no key is given and the environment variable is unset.
            (No key? :func:`tradevodata.load_sample` needs none.)

    Example::

        from tradevodata import Client

        client = Client()  # reads TRADEVODATA_API_KEY
        df = client.fundamentals("AAPL", as_of="2024-06-30")
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 30.0,
        session: Optional[requests.Session] = None,
    ) -> None:
        key = api_key or os.environ.get(ENV_KEY)
        if not key:
            raise AuthError(
                "No API key. Pass Client(api_key=...) or set the "
                f"{ENV_KEY} environment variable. Get a key at "
                "https://tradevodata.com — or use tradevodata.load_sample() "
                "for the free 40-company sample, which needs no key."
            )
        self.api_key = key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = session or requests.Session()

    # ------------------------------------------------------------------ HTTP

    def _get(self, path: str, params: dict) -> dict:
        """GET with auth, typed error mapping, and 5xx-only retry.

        Retries at most twice on 5xx with a short backoff. Never retries 429:
        the daily quota resets at 00:00 UTC and hammering it helps nobody —
        a :class:`RateLimitError` with ``retry_after`` is raised instead.
        """
        url = f"{self.base_url}{path}"
        headers = {"x-api-key": self.api_key}

        response: Optional[requests.Response] = None
        for attempt in range(_MAX_RETRIES + 1):
            response = self._session.get(
                url, params=params, headers=headers, timeout=self.timeout
            )
            if response.status_code < 500:
                break
            if attempt < _MAX_RETRIES:
                time.sleep(_BACKOFF_BASE_SECONDS * (2 ** attempt))

        assert response is not None  # loop always runs at least once
        status = response.status_code

        if status == 200:
            return response.json()
        if status == 401:
            raise AuthError(_error_message(response), status=status)
        if status == 404:
            raise TickerNotFoundError(_error_message(response), status=status)
        if status == 429:
            raise RateLimitError(
                _error_message(response),
                retry_after=_parse_retry_after(response),
                status=status,
            )
        # 400s and post-retry 5xx both land here.
        raise TradevoDataError(_error_message(response), status=status)

    # ------------------------------------------------------------------- API

    def fundamentals(
        self,
        ticker: str,
        as_of: DateLike,
        concept: Optional[str] = None,
    ) -> pd.DataFrame:
        """Point-in-time fundamentals for one ticker, as knowable on a date.

        Returns, for each concept, the most recent fiscal period whose 10-K
        had been filed on or before ``as_of`` — the point-in-time view, no
        lookahead. The boundary is inclusive; filings often land after market
        close, so use the prior day for strict before-the-open semantics.

        Args:
            ticker: US ticker symbol, e.g. ``"AAPL"``.
            as_of: The knowledge date — ``"YYYY-MM-DD"`` string, ``date``, or
                ``datetime``.
            concept: Optional filter to a single concept (one of
                :data:`CONCEPTS`, case-insensitive). Omit for all seven.

        Returns:
            One row per concept with columns ``ticker, as_of, concept,
            fiscal_year, period_end, filed, value, latest_value, restated,
            qa_status``. ``period_end``, ``filed``, and ``as_of`` are parsed
            to datetimes. ``value`` is the first-reported number — the one
            that was actually knowable at ``filed``; use it for backtests.
            ``latest_value`` is the most recent revision and may post-date
            ``as_of`` — it is NOT point-in-time safe. An empty (but correctly
            typed) frame means the ticker exists but nothing had been filed
            on or before ``as_of``.

        Raises:
            AuthError: 401 — bad or deactivated key.
            TickerNotFoundError: 404 — ticker not in the universe.
            RateLimitError: 429 — a daily limit hit; see ``retry_after``.
            TradevoDataError: 400 (bad params) or persistent 5xx.
        """
        params = {"ticker": ticker, "as_of": _format_as_of(as_of)}
        if concept is not None:
            params["concept"] = concept

        payload = self._get("/v1/fundamentals", params)

        rows = payload.get("fundamentals", [])
        df = pd.DataFrame(rows, columns=FUNDAMENTALS_COLUMNS[2:])
        df.insert(0, "as_of", payload.get("as_of"))
        df.insert(0, "ticker", payload.get("ticker"))
        for col in ("as_of", "period_end", "filed"):
            df[col] = pd.to_datetime(df[col])
        return df

    def as_of_frame(
        self,
        tickers: Iterable[str],
        as_of: DateLike,
        concept: Optional[str] = None,
    ) -> pd.DataFrame:
        """Point-in-time fundamentals for several tickers, one stacked frame.

        A convenience loop over :meth:`fundamentals` — one API request per
        ticker, with a polite 50 ms pause between calls. Any error (unknown
        ticker, rate limit, ...) raises immediately and is not swallowed.

        Honest sizing note: each ticker costs one request and one slot of the
        2,500 distinct-tickers/day limit. A watchlist or a few-hundred-name
        backtest is exactly what this is for; a full-universe pull is not —
        that's what the bulk endpoints are for (included in your plan):
        ``GET /v1/download`` returns the entire dataset as one gzipped CSV and
        ``GET /v1/snapshot?as_of=...`` returns a whole-universe cross-section.
        See https://tradevodata.com/docs#bulk.

        Args:
            tickers: Ticker symbols to fetch.
            as_of: The knowledge date, shared by every row.
            concept: Optional single-concept filter, as in :meth:`fundamentals`.

        Returns:
            The concatenation of the per-ticker frames (same columns), with a
            fresh integer index.
        """
        frames: List[pd.DataFrame] = []
        for i, ticker in enumerate(tickers):
            if i > 0:
                time.sleep(0.05)
            frames.append(self.fundamentals(ticker, as_of, concept=concept))
        if not frames:
            return pd.DataFrame(columns=FUNDAMENTALS_COLUMNS)
        return pd.concat(frames, ignore_index=True)
