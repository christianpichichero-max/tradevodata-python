"""Typed exceptions for the Tradevo Data client.

Every error the API can return maps to exactly one exception class, so callers
can catch precisely what they care about::

    try:
        df = client.fundamentals("AAPL", as_of="2024-06-30")
    except RateLimitError as e:
        print(f"quota hit, resets in {e.retry_after}s")
"""

from __future__ import annotations

from typing import Optional


class TradevoDataError(Exception):
    """Base error for everything this client raises.

    Also raised directly for 400 (bad parameters) and 500 (server fault)
    responses, and for 5xx responses that persist after retries.
    """

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        #: HTTP status code of the failing response, if there was one.
        self.status = status


class AuthError(TradevoDataError):
    """401 — missing, invalid, or deactivated API key.

    Keys are issued at https://tradevodata.com and start with ``tvd_``.
    No key at all? ``load_sample()`` works without one.
    """


class RateLimitError(TradevoDataError):
    """429 — a daily limit was hit (5,000 requests or 2,500 distinct tickers).

    Both limits reset at 00:00 UTC. ``retry_after`` carries the seconds until
    that reset, parsed from the ``Retry-After`` header. The client never
    auto-retries a 429 — the quota is real and retrying would just burn it.
    """

    def __init__(
        self,
        message: str,
        retry_after: Optional[int] = None,
        status: Optional[int] = None,
    ) -> None:
        super().__init__(message, status=status)
        #: Seconds until the daily limits reset (00:00 UTC), or None if the
        #: header was missing/unparseable.
        self.retry_after = retry_after


class TickerNotFoundError(TradevoDataError):
    """404 — the ticker is not in the Tradevo Data universe.

    The universe is 5,212 US companies with 10-K XBRL data. This is different
    from a valid ticker with an ``as_of`` before its first filing — that case
    returns an empty DataFrame, not an error.
    """
