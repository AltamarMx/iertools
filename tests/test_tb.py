"""Offline tests for TB.get_df: no network and no credentials needed."""
import json

import pandas as pd
import pytest

from iertools import tb

# Any warning (e.g. a pandas deprecation such as Timedelta('-6H') or the
# concat sort default) fails the test.
pytestmark = pytest.mark.filterwarnings("error")

# The first four are the sensor names that motivated the fix: pd.read_json
# turned "T<number>" into dates. The rest are other names it could reinterpret.
KEYS = ["T1", "T36", "T101", "t_transcurrido_min", "2024", "1.5", "timestamp"]

# Newest first, as the server sends them.
RECORDS = [
    {"ts": 1796233225201, "value": "23.035"},
    {"ts": 1796233165201, "value": "22.9"},
]

# ts is 2026-12-02 17:40:25.201 UTC and one minute earlier; get_df shifts -6 h.
EXPECTED = {
    pd.Timestamp("2026-12-02 11:40:25.201"): 23.035,
    pd.Timestamp("2026-12-02 11:39:25.201"): 22.9,
}


def payload(key):
    return json.dumps({key: RECORDS})


def assert_sensor_df(df, key):
    assert list(df.columns) == [key]
    assert type(df.columns[0]) is str
    assert df.index.name == "ts"
    assert df[key].dtype == "float64"
    assert df[key].to_dict() == EXPECTED


@pytest.mark.parametrize("key", KEYS)
def test_telemetry_to_df_keeps_sensor_name(key):
    assert_sensor_df(tb._telemetry_to_df(payload(key), key), key)


class FakeResponse:
    def __init__(self, text):
        self.text = text


def test_telemetry_to_df_sorts_by_time():
    df = tb._telemetry_to_df(payload("T1"), "T1")
    assert df.index.is_monotonic_increasing


def test_telemetry_to_df_key_without_records():
    df = tb._telemetry_to_df(json.dumps({}), "T1")
    assert df.empty
    assert list(df.columns) == ["T1"]
    assert df["T1"].dtype == "float64"
    assert isinstance(df.index, pd.DatetimeIndex)


@pytest.mark.parametrize(
    "dt, ms",
    [
        # Naive datetimes are local time (UTC-6), like the index get_df returns.
        ("2026-12-02 11:40:25.201", 1796233225201),
        ("2026-12-11", 1796968800000),  # 2026-12-11 06:00 UTC
        # Aware datetimes keep their own zone.
        ("2026-12-02 17:40:25.201+00:00", 1796233225201),
    ],
)
def test_local_to_ms(dt, ms):
    assert tb._local_to_ms(pd.Timestamp(dt)) == ms


def test_local_to_ms_round_trips_with_index():
    # A record asked for by its own local timestamp comes back with that index.
    local = next(iter(EXPECTED))
    assert tb._local_to_ms(local) == RECORDS[0]["ts"]


def fake_server(monkeypatch, tmp_path, body, urls):
    def fake_post(url, **kwargs):
        assert url.endswith("/api/auth/login")
        return FakeResponse(json.dumps({"token": "fake-token"}))

    def fake_get(url, **kwargs):
        urls.append(url)
        if "/keys/timeseries" in url:
            return FakeResponse(json.dumps(list(body)))
        return FakeResponse(json.dumps(body))

    monkeypatch.setattr(tb.requests, "post", fake_post)
    monkeypatch.setattr(tb.requests, "get", fake_get)

    config = tmp_path / "local.ini"
    config.write_text(
        "[DEFAULT]\n"
        "host = tb.invalid\n"
        "port = 8080\n"
        "tenant = nobody@example.com\n"
        "password = not-a-real-password\n"
        "device_id = 00000000-0000-0000-0000-000000000000\n"
    )
    return tb.TB(config_file=str(config), device_name="DEFAULT")


def query(url):
    from urllib.parse import parse_qs, urlparse
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def test_get_df_sends_local_times(monkeypatch, tmp_path):
    urls = []
    device = fake_server(monkeypatch, tmp_path, {"T1": RECORDS}, urls)
    device.get_df(key="T1", start_datetime="2026-12-11", end_datetime="2026-12-12")
    q = query(urls[-1])
    assert int(q["startTs"]) == 1796968800000  # 2026-12-11 00:00 UTC-6
    assert int(q["endTs"]) == 1797055200000    # 2026-12-12 00:00 UTC-6


def test_get_df_default_end_is_now(monkeypatch, tmp_path):
    import time
    urls = []
    device = fake_server(monkeypatch, tmp_path, {"T1": RECORDS}, urls)
    before = time.time() * 1000
    device.get_df(key="T1", start_datetime="2026-12-11")
    after = time.time() * 1000
    assert before - 1 <= int(query(urls[-1])["endTs"]) <= after + 1


def test_get_df_list_of_keys(monkeypatch, tmp_path):
    other = [{"ts": 1796233195201, "value": "21.5"}]  # between the two RECORDS
    urls = []
    device = fake_server(
        monkeypatch, tmp_path, {"T1": RECORDS, "T36": other}, urls
    )
    df = device.get_df(key=["T1", "T36", "T2"],
                       start_datetime="2026-12-01", end_datetime="2026-12-03")
    assert query(urls[-1])["keys"] == "T1,T36,T2"
    assert list(df.columns) == ["T1", "T36", "T2"]
    assert df.index.is_monotonic_increasing
    assert len(df) == 3
    assert df["T1"].dropna().to_dict() == EXPECTED
    assert df["T36"].dropna().to_dict() == {
        pd.Timestamp("2026-12-02 11:39:55.201"): 21.5
    }
    assert df["T2"].isna().all()


@pytest.mark.parametrize("key", KEYS)
def test_get_df_without_network(key, monkeypatch, tmp_path):
    def fake_post(url, **kwargs):
        assert url.endswith("/api/auth/login")
        return FakeResponse(json.dumps({"token": "fake-token"}))

    def fake_get(url, **kwargs):
        if "/keys/timeseries" in url:
            return FakeResponse(json.dumps([key]))
        assert "/values/timeseries?keys={}&".format(key) in url
        return FakeResponse(payload(key))

    monkeypatch.setattr(tb.requests, "post", fake_post)
    monkeypatch.setattr(tb.requests, "get", fake_get)

    config = tmp_path / "local.ini"
    config.write_text(
        "[DEFAULT]\n"
        "host = tb.invalid\n"
        "port = 8080\n"
        "tenant = nobody@example.com\n"
        "password = not-a-real-password\n"
        "device_id = 00000000-0000-0000-0000-000000000000\n"
    )

    device = tb.TB(config_file=str(config), device_name="DEFAULT")
    df = device.get_df(key=key, start_datetime="2026-12-01", end_datetime="2026-12-03")

    assert_sensor_df(df, key)
    assert device.datos is df
