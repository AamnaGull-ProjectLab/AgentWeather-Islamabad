"""Islamabad observations. UTC internally, Pakistan time for calendar features."""

import os

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

LOCATION = dict(latitude=33.69, longitude=73.04)
WEATHER = dict(
    temperature_2m="temperature",
    relative_humidity_2m="humidity",
    precipitation="rain",
    wind_speed_10m="wind",
    wind_direction_10m="bearing",
)
AIR = dict(us_aqi="aqi", uv_index="uv", pm2_5="pm25")
OUTPUT = ["temperature", "humidity", "rain", "wind", "bearing", "aqi", "uv", "wet"]
COLUMNS = list(WEATHER.values()) + list(AIR.values())
TZ = "Asia/Karachi"


def request(url, **params):
    with requests.Session() as session:
        session.mount(
            "https://",
            HTTPAdapter(
                max_retries=Retry(
                    total=3,
                    backoff_factor=1,
                    status_forcelist=[429, 500, 502, 503, 504],
                )
            ),
        )
        try:
            response = session.get("https://" + url, params=params, timeout=60)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            raise RuntimeError(url.split("/")[0] + " " + type(exc).__name__) from None


def archive(start, end, recent=False):
    host = (
        "api.open-meteo.com/v1/forecast"
        if recent
        else "archive-api.open-meteo.com/v1/archive"
    )
    frames = []
    for url, names in [
        (host, WEATHER),
        ("air-quality-api.open-meteo.com/v1/air-quality", AIR),
    ]:
        data = request(
            url, hourly=",".join(names), **LOCATION, start_date=start, end_date=end
        )
        frames.append(
            pd.DataFrame(data["hourly"]).set_index("time").rename(columns=names)
        )
    df = pd.concat(frames, axis=1)
    df.index = pd.to_datetime(df.index, utc=True)
    df["weather_source"] = "Open-Meteo recent" if recent else "Open-Meteo archive"
    df["air_source"] = "CAMS via Open-Meteo"
    return df


def live(now):
    hour = now.floor("h")
    df = archive(str(hour.date()), str(hour.date()), True).loc[[hour]].copy()
    errors = []
    try:
        w = request(
            "api.openweathermap.org/data/2.5/weather",
            lat=33.69,
            lon=73.04,
            units="metric",
            appid=os.environ["OPENWEATHER_KEY"],
        )
        stamp = pd.Timestamp(w["dt"], unit="s", tz="UTC")
        if stamp.floor("h") != hour or stamp > now:
            raise ValueError("stale")
        df.loc[hour, list(WEATHER.values())] = [
            w["main"]["temp"],
            w["main"]["humidity"],
            w.get("rain", {}).get("1h", 0),
            w["wind"]["speed"] * 3.6,
            w["wind"]["deg"],
        ]
        df.loc[hour, "weather_source"] = "OpenWeather"
    except (KeyError, ValueError, RuntimeError, TypeError) as exc:
        errors.append("OpenWeather fallback " + type(exc).__name__)
    reason = "unavailable"
    try:
        token = os.getenv("AQICN_TOKEN", "").strip()
        if not token:
            reason = "missing token"
            raise ValueError
        result = request("api.waqi.info/feed/geo:33.69;73.04/", token=token)
        a = result["data"]
        if not isinstance(a, dict) or result.get("status", "ok") != "ok":
            reason = {
                "invalid key": "invalid token",
                "over quota": "quota exceeded",
                "unknown station": "unknown station",
            }.get(str(a).lower(), "provider error")
            raise ValueError
        reason = "invalid sensor timestamp or AQI"
        stamp = pd.Timestamp(a["time"]["iso"]).tz_convert("UTC")
        if stamp > now or stamp.floor("h") != hour:
            reason = f"sensor timestamp {stamp.isoformat()} outside issue hour"
            raise ValueError
        reading = float(a["aqi"])
        if not 0 <= reading <= 1000:
            raise ValueError
        station = a["city"]["name"]
        df.loc[hour, "aqi"] = reading
        df.loc[hour, "air_source"] = "AQICN " + station
    except (KeyError, ValueError, RuntimeError, TypeError) as exc:
        errors.append(f"AQICN fallback ({type(exc).__name__}) {reason}")
    return df, errors


def features(raw):
    raw = raw.sort_index().asfreq("h")
    obs = raw[COLUMNS].astype(float)
    x = obs.ffill(limit=3)
    # Rolling statistics use only previous observations at the same local hour.
    typical = x.groupby(x.index.hour).transform(
        lambda s: s.shift().rolling(14, min_periods=2).median()
    )
    x = x.fillna(typical)
    x["missing"] = obs.isna().sum(axis=1)
    local = x.index.tz_convert(TZ)
    x["hour"], x["day"], x["month"] = local.hour, local.day, local.month
    for name, phase in [
        ("clock", local.hour / 24),
        ("year", local.dayofyear / 365.25),
        ("direction", x.pop("bearing") / 360),
    ]:
        x[name + "_sin"] = np.sin(2 * np.pi * phase)
        x[name + "_cos"] = np.cos(2 * np.pi * phase)
    for name in list(x.columns[:7]) + ["direction_sin", "direction_cos"]:
        x[name + "_delta"] = x[name].diff()
        for n in (6, 24):
            x[f"{name}_mean{n}"] = x[name].rolling(n).mean()
    return x


def observations(raw):
    y = raw[OUTPUT[:-1]].astype(float).copy()
    y["wet"] = (y.rain >= 0.1).astype(float).where(y.rain.notna())
    return y


def dataset(raw):
    x = features(raw)
    # Never label an imputed observation. Shift on a complete hourly grid.
    y = observations(raw.reindex(x.index)).shift(-24)
    return x.join(y.add_prefix("target_"))
