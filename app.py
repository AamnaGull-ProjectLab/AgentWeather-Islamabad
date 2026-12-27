"""Lightweight, read-only Streamlit viewer. No training credentials in this app."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Islamabad • AgentWeather", page_icon="🌤", layout="wide")
live = Path("latest.json")
data = json.loads((live if live.exists() else Path("example.json")).read_text())
state = data["state"]
local = pd.Timestamp(data["issued"]).tz_convert("Asia/Karachi")
st.title("Islamabad weather")
st.caption(f"{data['mode']}   /   {local:%d %B %Y, %H:%M} PKT   /   Next 24 hours")
if not live.exists():
    st.warning(
        "Historical demonstration. These forecasts are for December 2026, not current conditions."
    )
elif pd.Timestamp.now(tz="UTC") - local > pd.Timedelta(hours=2):
    st.error("Updates are overdue. Check the last successful workflow run.")
df = pd.DataFrame(state["ledger"]).pivot(
    index="target", columns="metric", values="value"
)
df.index = (
    pd.to_datetime(df.index, utc=True).tz_convert("Asia/Karachi").tz_localize(None)
)
df.index.name = "Time (PKT)"
df["wet"] *= 100
labels = {
    "temperature": "Temperature (°C)",
    "aqi": "US AQI",
    "rain": "Rain (mm/h)",
    "wet": "Rain chance (%)",
    "humidity": "Humidity (%)",
    "uv": "UV index",
    "wind": "Wind (km/h)",
    "bearing": "Wind from (°)",
}
a, b, c, d = st.columns(4)
a.metric(
    "Temperature range", f"{df.temperature.min():.1f} – {df.temperature.max():.1f} °C"
)
b.metric("Peak AQI", f"{df.aqi.max():.0f}")
c.metric("Rain total", f"{df.rain.sum():.1f} mm")
d.metric("Peak wind", f"{df.wind.max():.1f} km/h")
st.write(state["report"])
forecast, activity, eda, models, monitor = st.tabs(
    [
        "24-hour outlook",
        "Agent activity",
        "Explore history",
        "Models & SHAP",
        "Monitoring",
    ]
)
with forecast:
    for i, (k, label) in enumerate(labels.items()):
        if i % 2 == 0:
            pair = st.columns(2)
        with pair[i % 2]:
            st.subheader(label)
            st.line_chart(df[k], height=200, color="#007F79")
    st.dataframe(df.rename(columns=labels).round(2))
    st.download_button(
        "Download forecast", df.rename(columns=labels).to_csv(), "islamabad.csv"
    )
with activity:
    st.subheader("Rule-based alerts")
    if not state["alerts"]:
        st.info("No project thresholds crossed for this window.")
    for item in state["alerts"]:
        st.warning(
            f"{item['title']} • first at {item['start']} • {item['hours']} hour(s)"
        )
        for key in ["public", "sensitive", "workers"]:
            st.write(key.title(), item[key])
    st.subheader("Latest graph run")
    for line in state["actions"]:
        st.write(line)
    st.json(state["calls"], expanded=False)
with eda:
    e = data["eda"]
    k = st.selectbox("Historical series", labels, format_func=labels.get)
    scale = 100 if k == "wet" else 1
    st.caption(
        "Daily mean by UTC date • wet is the fraction of rainy hours. Bearing averages are arithmetic and can wrap at north."
    )
    series = pd.DataFrame(e["daily"]).T[k] * scale
    series.index = pd.to_datetime(series.index)
    st.line_chart(series)
    left, right = st.columns(2)
    left.write("By hour in Pakistan")
    left.line_chart(pd.Series(e["hourly"][k]) * scale)
    right.write("Monthly mean")
    right.line_chart(pd.DataFrame(e["monthly"]).T[k] * scale)
    st.write("Summary • wet is on a 0–1 scale")
    st.dataframe(pd.DataFrame(e["summary"]).T)
    st.write("Pearson correlation • interpret angular values with caution")
    st.dataframe(pd.DataFrame(e["correlation"]))
with models:
    v = data["validation"]
    st.write(
        f"Training rows {v['n_train']:,} • Validation rows {v['n_validation']:,} • Split {v['split']}"
    )
    st.write("Validation scores • wet uses 0–1, bearing uses wrapped angular errors")
    st.dataframe(pd.DataFrame(v["scores"]).round(4))
    if data.get("test"):
        st.write("Independent final day • 24 hours only")
        st.dataframe(pd.DataFrame(data["test"]).round(4))
    st.write("Alert quality by validation hour")
    st.dataframe(pd.DataFrame(v["alerts"]))
    st.subheader("What shaped the first forecast hour?")
    metric = st.selectbox("Explain output", labels, format_func=labels.get)
    st.write(
        "Selected model",
        next(r["family"] for r in state["ledger"] if r["metric"] == metric),
    )
    st.bar_chart(pd.Series(data["shap"][metric]), color="#007F79")
    st.caption(
        "Signed grouped SHAP contributions relative to the training mean. Wet is in probability units. Direction wraps at 360°."
    )
with monitor:
    st.write(
        "Current checks • model drift needs 24 matched predictions from the same model version"
    )
    st.dataframe(pd.DataFrame(state["checks"]))
    st.write("Drift events • last 96 hours")
    if data["events"]:
        st.dataframe(pd.DataFrame(data["events"]))
    else:
        st.info("No previous drift events recorded in this view.")
    st.write("Failed LLM calls • last 96 hours")
    if data["failures"]:
        st.json(data["failures"])
    else:
        st.info("No failed calls logged. Disabled calls are excluded.")
st.caption(
    "Academic prototype • Follow official local warnings. Sources include Open-Meteo, CAMS, OpenWeather and AQICN."
)
if data.get("sources"):
    st.caption("Current source selection • " + " / ".join(data["sources"].values()))
st.markdown(
    "[Open-Meteo](https://open-meteo.com/) · [CAMS](https://atmosphere.copernicus.eu/) · [OpenWeather](https://openweathermap.org/) · [WAQI](https://aqicn.org/)"
)
