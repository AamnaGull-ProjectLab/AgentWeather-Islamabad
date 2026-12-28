import pandas as pd
import pytest

from weather import data


@pytest.mark.parametrize("offset, reason", [
    (5, None),
    (12, "ahead of receipt"),
    (None, "missing observation time"),
    (-3600, "minutes old"),
    (1420, "belongs to next hour"),
])
def test_provider_receipt_time(monkeypatch, offset, reason):
    start = pd.Timestamp("2026-12-27 18:36:27Z")
    received = start + pd.Timedelta(seconds=1430 if offset == 1420 else 8)
    raw = pd.DataFrame(
        dict(temperature=[10.0], weather_source=["Open-Meteo recent"],
             air_source=["CAMS via Open-Meteo"], aqi=[80.0]),
        index=[start.floor("h")],
    )
    monkeypatch.setattr(data, "archive", lambda *args: raw)
    monkeypatch.setenv("OPENWEATHER_KEY", "dummy")
    monkeypatch.delenv("AQICN_TOKEN", raising=False)
    weather = dict(main=dict(temp=18, humidity=45), wind=dict(speed=2, deg=10))
    if offset is not None:
        weather["dt"] = int(start.timestamp()) + offset
    monkeypatch.setattr(data, "request", lambda *a, **kw: weather)
    result, issues = data.live(start, clock=lambda: received)
    if reason:
        assert reason in issues[0]
        assert result.attrs["observation"] is None
        assert result.temperature.iloc[0] == 10
    else:
        assert result.attrs["observation"] == dict(
            celsius=18.0, observed_at="2026-12-27T18:36:32+00:00"
        )
        assert result.temperature.iloc[0] == 18
        assert "OpenWeather" in result.weather_source.iloc[0]
