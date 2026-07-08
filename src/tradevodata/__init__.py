"""tradevodata — official Python client for Tradevo Data.

Point-in-time US equity fundamentals from SEC EDGAR: every value stamped with
the date it first became public, so backtests can't peek at the future.

Zero-friction start (no API key)::

    from tradevodata import load_sample
    df = load_sample()  # 40 large caps, 7 concepts, point-in-time stamped

With a key (https://tradevodata.com, $49/mo)::

    from tradevodata import Client
    client = Client()  # or Client(api_key="tvd_...")
    df = client.fundamentals("AAPL", as_of="2024-06-30")

Honest limits: annual (10-K) only, US only, 7 concepts, 5,000 requests/day
and 2,500 distinct tickers/day per key.
"""

from .client import CONCEPTS, Client
from .errors import (
    AuthError,
    RateLimitError,
    TickerNotFoundError,
    TradevoDataError,
)
from .sample import SAMPLE_URL, load_sample

__version__ = "0.1.0"

__all__ = [
    "Client",
    "load_sample",
    "CONCEPTS",
    "SAMPLE_URL",
    "AuthError",
    "RateLimitError",
    "TickerNotFoundError",
    "TradevoDataError",
    "__version__",
]
