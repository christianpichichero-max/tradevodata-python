> [!IMPORTANT]
> **This repo is superseded and unmaintained.** The published client lives at
> **[tradevodata-py](https://github.com/christianpichichero-max/tradevodata-py)** and is on
> PyPI as [`tradevodata`](https://pypi.org/project/tradevodata/):
>
> ```bash
> pip install tradevodata
> ```
>
> Note the API differs: use `tv.sample()`, not `load_sample()`. This repo was never
> published to PyPI; keeping two clients under one package name only creates the kind of
> mismatch that wastes a user's afternoon.

# tradevodata

Official Python client for [Tradevo Data](https://tradevodata.com) — point-in-time US equity
fundamentals from SEC EDGAR. Every value is stamped with the date it *first became public*,
so your backtest can only use numbers it could actually have known. That one property kills
lookahead bias — the silent bug that inflates almost every fundamental backtest.

## Install

```bash
pip install git+https://github.com/christianpichichero-max/tradevodata-python
```

Until the PyPI release lands:

```bash
pip install tradevodata  # (PyPI release pending — use the git install below today)
```

## 30 seconds, no API key

The free sample — 40 large-cap US companies, 7 concepts, up to 12 fiscal years — needs no key:

```python
from tradevodata import load_sample

df = load_sample()  # downloads once, then cached
df[df.ticker == "AAPL"].head()
```

Two columns do all the work: `period_end` (when the fiscal period ended) and `first_filed`
(when the numbers actually became public). Join your backtest on `first_filed`. Joining on
`period_end` is lookahead bias — on this sample the gap averages **43 days** (max 61); across
the full universe it's 66 (median 60, max 120).

See the bug live: [examples/lookahead_bias_demo.ipynb](examples/lookahead_bias_demo.ipynb)
([open in Colab](https://colab.research.google.com/github/christianpichichero-max/tradevodata-python/blob/main/examples/lookahead_bias_demo.ipynb)) —
runs end-to-end with zero key.

## With a key: the full universe

5,212 US companies, 313k+ point-in-time rows, server-side `as_of` semantics —
[$49/mo, key issued instantly, cancel anytime](https://tradevodata.com).

```python
from tradevodata import Client

client = Client(api_key="tvd_...")  # or set TRADEVODATA_API_KEY
df = client.fundamentals("AAPL", as_of="2024-06-30")
print(df[["concept", "fiscal_year", "value", "filed"]])
```

As of June 2024, that returns Apple's **FY2023** numbers — because FY2024 wasn't filed until
November 2024. Nothing you couldn't have known. That's the product.

Several tickers at once (one request each, polite 50 ms spacing):

```python
df = client.as_of_frame(["AAPL", "MSFT", "NVDA"], as_of="2024-06-30")
```

Big universes don't belong in a request loop — bulk is included in the plan:

```bash
# entire dataset, one call (gzipped CSV; verify the x-dataset-sha256 header)
curl -H "x-api-key: $TRADEVODATA_API_KEY" https://tradevodata.com/v1/download -o tradevodata.csv.gz
# whole-universe point-in-time cross-section for one date
curl -H "x-api-key: $TRADEVODATA_API_KEY" "https://tradevodata.com/v1/snapshot?as_of=2024-06-30&concept=Revenue"
```

Docs: [tradevodata.com/docs#bulk](https://tradevodata.com/docs#bulk).

## Errors are typed

```python
from tradevodata import AuthError, RateLimitError, TickerNotFoundError, TradevoDataError

try:
    df = client.fundamentals("AAPL", as_of="2024-06-30")
except RateLimitError as e:
    print(f"Daily limit hit — resets in {e.retry_after}s (00:00 UTC)")
except TickerNotFoundError:
    print("Not in the 5,212-company universe")
```

The client auto-retries transient 5xx twice with backoff. It **never** auto-retries a 429 —
the daily quota is real, and burning it in a retry loop helps nobody.

## Honest limits, stated up front

- **Annual only.** 10-K / 10-K/A filings. Quarterly (10-Q) is on the roadmap.
- **US only.** SEC EDGAR XBRL, 5,212 companies with 10-K data.
- **7 concepts.** Revenue, NetIncome, Assets, StockholdersEquity, OperatingCashFlow,
  EPSDiluted, DilutedShares.
- **Rate limits.** 5,000 requests/day and 2,500 *distinct* tickers/day per key (repeat calls
  for the same ticker are free). Both reset at 00:00 UTC; every 429 carries a `Retry-After`
  header.

If you need quarterly or delisted coverage today, a research-grade vendor (Compustat PIT,
FactSet) will fit you better. This is the affordable tier for lookahead-safe annual
fundamentals.

## Links

- Docs: [tradevodata.com/docs](https://tradevodata.com/docs)
- Free sample dataset + methodology: [github.com/christianpichichero-max/pit-fundamentals](https://github.com/christianpichichero-max/pit-fundamentals)
- Full API: [tradevodata.com](https://tradevodata.com) — $49/mo

## License

MIT — see [LICENSE](LICENSE). Source data is U.S. SEC EDGAR (public domain).
Tradevo Data is a product of Tradevo Technologies Inc.
