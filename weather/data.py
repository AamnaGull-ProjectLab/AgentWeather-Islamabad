"""Islamabad observations. UTC internally, Pakistan time for calendar features."""

import os
import re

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
                    raise_on_status=False,
                )
            ),
        )
        try:
            response = session.get("https://" + url, params=params, timeout=60)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            response = getattr(exc, "response", None)
            reason = (
                f"HTTP {response.status_code}"
                if response is not None
                else type(exc).__name__
            )
            raise ProviderError(reason) from None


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


class ProviderError(RuntimeError):
    """An allowlisted diagnostic, safe to include in the public run log."""


def checked_number(value, low, high):
    value = float(value)
    if not low <= value <= high:
        raise ProviderError("measurement outside accepted range")
    return value


def observation_time(raw):
    info = raw["time"]
    if info.get("iso"):
        timestamp = pd.Timestamp(info["iso"])
    else:
        timestamp = pd.Timestamp(info["s"])
    if timestamp.tzinfo is None:
        offset = info.get("tz", "")
        if not re.fullmatch(r"[+-]\d\d:\d\d", offset):
            raise ProviderError("missing timezone")
        timestamp = pd.Timestamp(timestamp.isoformat() + offset)
    return timestamp.tz_convert("UTC")


def age_minutes(stamp, now):
    if pd.isna(stamp):
        raise ProviderError("missing observation time")
    if stamp > now:
        raise ProviderError(
            f"observation {stamp.isoformat()} ahead of receipt {now.isoformat()}"
        )
    elapsed = (now - stamp).total_seconds() / 60
    if elapsed >= 60:
        raise ProviderError(f"reading is {int(elapsed)} minutes old")
    return int(elapsed)


def weather_reading(clock):
    key = os.getenv("OPENWEATHER_KEY", "").strip()
    if not key:
        raise ProviderError("missing key")
    w = request(
        "api.openweathermap.org/data/2.5/weather",
        lat=LOCATION["latitude"],
        lon=LOCATION["longitude"],
        units="metric",
        appid=key,
    )
    received = clock()
    if w.get("dt") is None:
        raise ProviderError("missing observation time")
    stamp = pd.Timestamp(w["dt"], unit="s", tz="UTC")
    age_minutes(stamp, received)
    fields = {
        "temperature": checked_number(w["main"]["temp"], -90, 65),
        "humidity": checked_number(w["main"]["humidity"], 0, 100),
        "rain": checked_number((w.get("rain") or {}).get("1h", 0), 0, 500),
        "wind": checked_number(w["wind"]["speed"], 0, 130) * 3.6,
    }
    if w["wind"].get("deg") is not None:
        fields["bearing"] = checked_number(w["wind"]["deg"], 0, 360)
    return stamp, fields, "OpenWeather", received


def air_payload(path, token, **params):
    result = request("api.waqi.info/" + path, token=token, **params)
    value = result["data"]
    if result.get("status", "ok") != "ok" or not isinstance(value, (dict, list)):
        raise ProviderError(
            {
                "invalid key": "invalid token",
                "invalid token": "invalid token",
                "over quota": "quota exceeded",
                "unknown station": "unknown station",
            }.get(str(value).strip().lower(), "provider error")
        )
    return value


def distance_km(geo):
    # Haversine distance to the configured Islamabad point.
    lat, lon = map(float, geo)
    a, b, c, d = np.radians([LOCATION["latitude"], LOCATION["longitude"], lat, lon])
    h = np.sin((c - a) / 2) ** 2 + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2
    km = 12742 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))
    if not np.isfinite(km) or km > 25:
        raise ProviderError("station beyond 25 km")
    return km


def air_reading(clock):
    token = os.getenv("AQICN_TOKEN", "").strip()
    if not token:
        raise ProviderError("missing token")

    def read(feed):
        a = air_payload(feed, token)
        received = clock()
        stamp = observation_time(a)
        age_minutes(stamp, received)
        city = a["city"]
        if city.get("geo"):
            distance_km(city["geo"])
        elif "islamabad" not in city["name"].lower():
            raise ProviderError("unverified station location")
        labels = [
            v["name"]
            for v in a.get("attributions", [])
            if isinstance(v, dict) and v.get("name")
        ]
        credit = "AQICN · " + city["name"] + " · " + ", ".join(labels)
        return stamp, {"aqi": checked_number(a["aqi"], 0, 1000)}, credit.rstrip(" ·"), received

    try:
        return read("feed/geo:33.69;73.04/")
    except ProviderError as exc:
        reason = str(exc)
        if reason in ("invalid token", "quota exceeded") or reason.startswith("HTTP"):
            raise
    except (ValueError, KeyError, TypeError, AttributeError):
        reason = "missing or invalid station measurement"
    # Only check the two nearest named candidates. Revalidate their full feeds.
    candidates = []
    for row in air_payload("search/", token, keyword="Islamabad"):
        try:
            uid = int(row["uid"])
            if uid > 0:
                candidates.append((distance_km(row["station"]["geo"]), uid))
        except (KeyError, TypeError, ValueError, ProviderError):
            continue
    for _, uid in sorted(set(candidates))[:2]:
        try:
            return read(f"feed/@{uid}/")
        except ProviderError as exc:
            if str(exc) in ("invalid token", "quota exceeded") or str(exc).startswith(
                "HTTP"
            ):
                raise
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    raise ProviderError(reason + "; no fresh nearby station")


def live(now, *, clock=None):
    # Fixed cutoff for replay. Production samples UTC after each HTTP response.
    if clock is None:
        clock = lambda: now
    hour = now.floor("h")
    df = archive(str(hour.date()), str(hour.date()), True).loc[[hour]].copy()
    errors = []
    observation = None
    overlay = {}
    for name, field, reader in [
        ("OpenWeather", "weather_source", weather_reading),
        ("AQICN", "air_source", air_reading),
    ]:
        try:
            stamp, fields, credit, received = reader(clock)
            if stamp >= hour + pd.Timedelta(hours=1):
                raise ProviderError("observation belongs to next hour")
            age = age_minutes(stamp, received)
            note = f"{credit} | {stamp.isoformat()} ({age} min old)"
            if field == "weather_source" and "bearing" not in fields:
                note += " | direction via Open-Meteo"
            if stamp < hour:
                # Keep current-hour estimates for targets and verification.
                # The preceding hour's reading is available only as an input.
                note += " | prior-hour input"
                overlay.update(fields)
                note += " | target via " + str(df.at[hour, field])
            else:
                for key, value in fields.items():
                    df.loc[hour, key] = value
            if field == "weather_source":
                observation = dict(
                    celsius=float(fields["temperature"]),
                    observed_at=stamp.isoformat(),
                )
            df.loc[hour, field] = note
        except (
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            RuntimeError,
            OverflowError,
        ) as exc:
            detail = str(exc) if isinstance(exc, ProviderError) else type(exc).__name__
            errors.append(f"{name} fallback: {detail}")
    df.attrs["observation"] = observation
    df.attrs["overlay"] = overlay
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


def dataset(raw, overrides=None):
    # Keep delayed inputs separate from the measured or modelled target series.
    inputs = raw.copy()
    for timestamp, values in (overrides or {}).items():
        if timestamp in inputs.index:
            for key, value in values.items():
                if key in COLUMNS:
                    inputs.at[timestamp, key] = value
    x = features(inputs)
    # Never label an imputed observation. Shift on a complete hourly grid.
    y = observations(raw.reindex(x.index)).shift(-24)
    return x.join(y.add_prefix("target_"))
