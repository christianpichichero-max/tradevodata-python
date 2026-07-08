"""Client behavior: key pickup, parsing, error mapping, retry policy."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

import tradevodata
from tradevodata import (
    AuthError,
    Client,
    RateLimitError,
    TickerNotFoundError,
    TradevoDataError,
)
from tradevodata.client import FUNDAMENTALS_COLUMNS

from conftest import AAPL_PAYLOAD, FakeResponse, FakeSession


def make_client(responses, api_key="tvd_test"):
    session = FakeSession(responses)
    return Client(api_key=api_key, session=session), session


# --------------------------------------------------------------- construction


def test_version():
    assert tradevodata.__version__ == "0.1.0"


def test_api_key_from_argument():
    client, _ = make_client([], api_key="tvd_explicit")
    assert client.api_key == "tvd_explicit"


def test_api_key_from_env(monkeypatch):
    monkeypatch.setenv("TRADEVODATA_API_KEY", "tvd_from_env")
    client = Client(session=FakeSession([]))
    assert client.api_key == "tvd_from_env"


def test_argument_beats_env(monkeypatch):
    monkeypatch.setenv("TRADEVODATA_API_KEY", "tvd_from_env")
    client = Client(api_key="tvd_arg", session=FakeSession([]))
    assert client.api_key == "tvd_arg"


def test_no_key_raises_auth_error():
    with pytest.raises(AuthError) as exc:
        Client()
    assert "TRADEVODATA_API_KEY" in str(exc.value)
    assert "load_sample" in str(exc.value)  # points key-less users at the sample


# ------------------------------------------------------------------- requests


def test_sends_key_header_and_params():
    client, session = make_client([FakeResponse(200, AAPL_PAYLOAD)])
    client.fundamentals("AAPL", as_of="2024-06-30", concept="Revenue")
    call = session.calls[0]
    assert call["url"] == "https://tradevodata.com/v1/fundamentals"
    assert call["headers"]["x-api-key"] == "tvd_test"
    assert call["params"] == {
        "ticker": "AAPL",
        "as_of": "2024-06-30",
        "concept": "Revenue",
    }


def test_concept_omitted_when_none():
    client, session = make_client([FakeResponse(200, AAPL_PAYLOAD)])
    client.fundamentals("AAPL", as_of="2024-06-30")
    assert "concept" not in session.calls[0]["params"]


def test_as_of_accepts_date_and_datetime():
    client, session = make_client(
        [FakeResponse(200, AAPL_PAYLOAD), FakeResponse(200, AAPL_PAYLOAD)]
    )
    client.fundamentals("AAPL", as_of=dt.date(2024, 6, 30))
    client.fundamentals("AAPL", as_of=dt.datetime(2024, 6, 30, 15, 30))
    assert session.calls[0]["params"]["as_of"] == "2024-06-30"
    assert session.calls[1]["params"]["as_of"] == "2024-06-30"


# -------------------------------------------------------------------- parsing


def test_fundamentals_returns_typed_dataframe():
    client, _ = make_client([FakeResponse(200, AAPL_PAYLOAD)])
    df = client.fundamentals("AAPL", as_of="2024-06-30")

    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == FUNDAMENTALS_COLUMNS
    assert len(df) == 2  # one row per concept
    assert set(df["concept"]) == {"Revenue", "NetIncome"}
    assert (df["ticker"] == "AAPL").all()

    # Dates parsed to datetimes.
    for col in ("as_of", "period_end", "filed"):
        assert pd.api.types.is_datetime64_any_dtype(df[col]), col
    assert df["filed"].iloc[0] == pd.Timestamp("2023-11-03")

    row = df[df["concept"] == "Revenue"].iloc[0]
    assert row["value"] == 383285000000
    assert row["fiscal_year"] == 2023
    assert bool(row["restated"]) is False
    assert row["qa_status"] == "clean"


def test_empty_fundamentals_gives_empty_typed_frame():
    payload = {
        "ticker": "AAPL",
        "as_of": "1994-01-01",
        "count": 0,
        "fundamentals": [],
        "note": "No fundamentals had been filed on or before this date.",
    }
    client, _ = make_client([FakeResponse(200, payload)])
    df = client.fundamentals("AAPL", as_of="1994-01-01")
    assert len(df) == 0
    assert list(df.columns) == FUNDAMENTALS_COLUMNS


# -------------------------------------------------------------- error mapping


def test_400_maps_to_tradevodata_error():
    client, _ = make_client(
        [FakeResponse(400, {"error": "Missing or invalid 'as_of'."})]
    )
    with pytest.raises(TradevoDataError) as exc:
        client.fundamentals("AAPL", as_of="not-a-date")
    assert exc.value.status == 400
    assert "as_of" in str(exc.value)


def test_401_maps_to_auth_error():
    client, _ = make_client([FakeResponse(401, {"error": "Invalid API key."})])
    with pytest.raises(AuthError) as exc:
        client.fundamentals("AAPL", as_of="2024-06-30")
    assert exc.value.status == 401


def test_404_maps_to_ticker_not_found():
    client, _ = make_client(
        [FakeResponse(404, {"error": "Ticker 'ZZZZ' is not in the Tradevo Data universe."})]
    )
    with pytest.raises(TickerNotFoundError) as exc:
        client.fundamentals("ZZZZ", as_of="2024-06-30")
    assert exc.value.status == 404
    assert "ZZZZ" in str(exc.value)


def test_429_maps_to_rate_limit_with_retry_after():
    client, session = make_client(
        [
            FakeResponse(
                429,
                {"error": "Daily request limit exceeded."},
                headers={"Retry-After": "12345"},
            )
        ]
    )
    with pytest.raises(RateLimitError) as exc:
        client.fundamentals("AAPL", as_of="2024-06-30")
    assert exc.value.status == 429
    assert exc.value.retry_after == 12345
    # Crucially: 429 is NEVER auto-retried — exactly one request went out.
    assert len(session.calls) == 1


def test_429_without_header_has_none_retry_after():
    client, _ = make_client([FakeResponse(429, {"error": "Limit."})])
    with pytest.raises(RateLimitError) as exc:
        client.fundamentals("AAPL", as_of="2024-06-30")
    assert exc.value.retry_after is None


def test_error_without_json_body_still_readable():
    client, _ = make_client([FakeResponse(400, body=None, text="Bad Request")])
    with pytest.raises(TradevoDataError) as exc:
        client.fundamentals("AAPL", as_of="2024-06-30")
    assert "400" in str(exc.value)


# --------------------------------------------------------------- retry policy


def test_5xx_retried_then_succeeds():
    client, session = make_client(
        [
            FakeResponse(500, {"error": "Internal error serving fundamentals."}),
            FakeResponse(502, body=None, text="Bad Gateway"),
            FakeResponse(200, AAPL_PAYLOAD),
        ]
    )
    df = client.fundamentals("AAPL", as_of="2024-06-30")
    assert len(df) == 2
    assert len(session.calls) == 3  # initial + 2 retries


def test_5xx_gives_up_after_two_retries():
    client, session = make_client(
        [FakeResponse(500, {"error": "boom"})] * 3
    )
    with pytest.raises(TradevoDataError) as exc:
        client.fundamentals("AAPL", as_of="2024-06-30")
    assert exc.value.status == 500
    assert len(session.calls) == 3  # never more than 1 + 2 retries


def test_4xx_not_retried():
    client, session = make_client([FakeResponse(400, {"error": "bad"})])
    with pytest.raises(TradevoDataError):
        client.fundamentals("AAPL", as_of="2024-06-30")
    assert len(session.calls) == 1


# ---------------------------------------------------------------- as_of_frame


def test_as_of_frame_concatenates_tickers():
    msft_payload = {
        "ticker": "MSFT",
        "as_of": "2024-06-30",
        "count": 1,
        "fundamentals": [
            {
                "concept": "Revenue",
                "fiscal_year": 2023,
                "period_end": "2023-06-30",
                "filed": "2023-07-27",
                "value": 211915000000,
                "latest_value": 211915000000,
                "restated": False,
                "qa_status": "clean",
            }
        ],
    }
    client, session = make_client(
        [FakeResponse(200, AAPL_PAYLOAD), FakeResponse(200, msft_payload)]
    )
    df = client.as_of_frame(["AAPL", "MSFT"], as_of="2024-06-30")
    assert len(session.calls) == 2
    assert len(df) == 3
    assert list(df["ticker"].unique()) == ["AAPL", "MSFT"]
    assert list(df.index) == [0, 1, 2]  # fresh index after concat


def test_as_of_frame_empty_ticker_list():
    client, session = make_client([])
    df = client.as_of_frame([], as_of="2024-06-30")
    assert len(df) == 0
    assert list(df.columns) == FUNDAMENTALS_COLUMNS
    assert len(session.calls) == 0


def test_as_of_frame_propagates_errors():
    client, _ = make_client(
        [
            FakeResponse(200, AAPL_PAYLOAD),
            FakeResponse(404, {"error": "Ticker 'ZZZZ' is not in the Tradevo Data universe."}),
        ]
    )
    with pytest.raises(TickerNotFoundError):
        client.as_of_frame(["AAPL", "ZZZZ"], as_of="2024-06-30")
