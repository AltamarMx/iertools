"""Offline tests for TB.get_df: no network and no credentials needed."""
import json

import pandas as pd
import pytest

from iertools import tb

# Any warning (e.g. a pandas deprecation such as Timedelta('-6H')) fails the
# test, except the known utcfromtimestamp deprecation in tb.py, left for later.
pytestmark = [
    pytest.mark.filterwarnings("error"),
    pytest.mark.filterwarnings(
        "ignore:datetime.datetime.utcfromtimestamp:DeprecationWarning"
    ),
]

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
