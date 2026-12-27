"""Four graph nodes. Return JSON-compatible state for the next scheduled run."""

import os
import time
from typing import TypedDict

import pandas as pd
import requests
from langgraph.graph import END, START, StateGraph
from scipy.stats import ks_2samp

from .data import TZ, observations
from .models import forecast, score

# Project thresholds, not official warnings. Values use the units in README.
RULES = [
    ("aqi", 151, "High AQI", "Reduce strenuous outdoor activity."),
    ("temperature", 40, "Heat", "Seek shade and plan breaks."),
    ("rain", 10, "Heavy rain", "Avoid flooded roads."),
    ("humidity", 90, "High humidity", "Check local heat and visibility updates."),
    ("uv", 8, "Very high UV", "Use shade and protective clothing."),
    ("wind", 50, "Strong wind", "Move away from loose outdoor objects."),
]


def alerts(df):
    items = []
    for metric, threshold, title, advice in RULES:
        hits = df[metric][df[metric] >= threshold]
        if len(hits):
            items.append(
                dict(
                    metric=metric,
                    title=title,
                    peak=float(hits.max()),
                    threshold=threshold,
                    start=str(hits.index[0].tz_convert(TZ)),
                    hours=len(hits),
                    public=advice,
                    sensitive="Prioritize indoor alternatives. " + advice,
                    workers="Review outdoor tasks with your supervisor. " + advice,
                )
            )
    return items


def generate(prompt, fallback, enabled):
    start = time.monotonic()
    response, status = "", "disabled"
    if enabled and os.getenv("GROQ_API_KEY"):
        try:
            result = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
                json={
                    "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
                    "temperature": 0,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=15,
            )
            result.raise_for_status()
            response = result.json()["choices"][0]["message"]["content"].strip()
            if not response:
                raise ValueError("empty")
            status = "ok"
        except (
            requests.RequestException,
            KeyError,
            TypeError,
            ValueError,
            IndexError,
            AttributeError,
        ) as exc:
            status, response = "failed", type(exc).__name__
            if isinstance(exc, requests.HTTPError) and exc.response is not None:
                response = f"HTTP {exc.response.status_code}"
    return response if status == "ok" else fallback, dict(
        prompt=prompt,
        response=response,
        latency_ms=round(1000 * (time.monotonic() - start)),
        status=status,
    )


def drift(bundle, frame, raw, ledger):
    checks = []
    actual = observations(raw)
    for metric, item in bundle.items():
        key = {"wet": "rain", "bearing": "direction_cos"}.get(metric, metric)
        reference = item["reference"][:, item["columns"].index(key)]
        stat = ks_2samp(reference, frame[key].tail(168)).statistic
        checks.append(
            dict(metric=metric, kind="data", score=float(stat), threshold=0.45)
        )
        matched = {}
        for entry in ledger:
            t = pd.Timestamp(entry["target"])
            if (
                entry["metric"] == metric
                and entry["lead"] == 24
                and t in actual.index
                and entry.get("version") == item["trained"]
                and raw.index[-1] - pd.Timedelta(hours=72) < t <= raw.index[-1]
                and pd.notna(actual.at[t, metric])
            ):
                matched[t] = (entry["value"], actual.at[t, metric])
        pairs = list(matched.values())
        ratio = None
        if len(pairs) >= 24:
            ratio = score(metric, *zip(*pairs))["rmse"] / max(item["rmse"], 1e-6)
        checks.append(
            dict(metric=metric, kind="model", score=ratio, threshold=1.5, n=len(pairs))
        )
    return checks


class State(TypedDict, total=False):
    ledger: list
    alerts: list
    report: str
    report_day: str
    report_status: str
    calls: list
    checks: list
    actions: list
    trigger: bool
    last_request: str


def run(bundle, frame, raw, previous, history, enabled=True):
    now = frame.index[-1]
    day = str(now.tz_convert(TZ).date())

    def predict_node(state):
        predictions = forecast(bundle, frame)
        rows = [
            dict(
                issued=str(now),
                target=str(t),
                lead=i + 1,
                metric=k,
                value=float(v),
                family=bundle[k]["family"],
                version=bundle[k]["trained"],
            )
            for i, (t, row) in enumerate(predictions.iterrows())
            for k, v in row.items()
        ]
        return dict(ledger=rows, actions=["Forecast produced 192 values"])

    def table(state):
        df = pd.DataFrame(state["ledger"]).pivot(
            index="target", columns="metric", values="value"
        )
        df.index = pd.to_datetime(df.index, utc=True)
        return df

    def alert_node(state):
        items = alerts(table(state))
        return dict(
            alerts=items,
            actions=state["actions"]
            + [f"Alert checked six rules and raised {len(items)}"],
        )

    def report_node(state):
        new = {a["metric"] for a in state["alerts"]} - {
            a["metric"] for a in previous.get("alerts", [])
        }
        if (
            previous.get("report_day") == day
            and not new
            and previous.get("report")
            and previous.get("report_status") in ("ok", "disabled")
        ):
            return dict(
                report=previous["report"],
                report_status=previous["report_status"],
                report_day=day,
                calls=[],
                actions=state["actions"] + ["Report reused today's bulletin"],
            )
        f = table(state)
        hazards = (
            ", ".join(a["title"] for a in state["alerts"])
            or "No project thresholds crossed"
        )
        summary = (
            f"Islamabad, {now.tz_convert(TZ):%d %b %Y %H:%M} PKT. Over the next 24 hours, "
            f"temperatures are expected to range from {f.temperature.min():.1f} to {f.temperature.max():.1f} °C. "
            f"Forecast rain totals {f.rain.sum():.1f} mm, with a peak hourly chance of {f.wet.max():.0%}. "
            f"AQI peaks at {f.aqi.max():.0f}, humidity at {f.humidity.max():.0f}%, "
            f"UV at {f.uv.max():.1f} and wind at {f.wind.max():.1f} km/h. {hazards}."
        )
        report, call = generate(
            "Write a short plain-text English news paragraph without markdown. Preserve all numbers and alerts. "
            "Add no facts or advice. " + summary,
            summary,
            enabled,
        )
        return dict(
            report=report,
            report_status=call["status"],
            report_day=day,
            calls=[call],
            actions=state["actions"] + ["Report generated • LLM " + call["status"]],
        )

    def monitor_node(state):
        checks = drift(bundle, frame, raw, history)
        last = previous.get("last_request", "")
        ready = not last or now - pd.Timestamp(last) >= pd.Timedelta(hours=12)
        for c in checks:
            crossed = c["score"] is not None and c["score"] > c["threshold"]
            c["action"] = (
                ("retrain" if ready else "cooldown")
                if crossed
                else ("collecting" if c["score"] is None else "monitor")
            )
            c["time"] = str(now)
        trigger = any(c["action"] == "retrain" for c in checks)
        return dict(
            checks=checks,
            trigger=trigger,
            last_request=str(now) if trigger else last,
            actions=state["actions"]
            + ["Drift requested training" if trigger else "Drift checks logged"],
        )

    graph = StateGraph(State)
    prior = START
    for name, node in [
        ("forecast_agent", predict_node),
        ("alert_agent", alert_node),
        ("report_agent", report_node),
        ("drift_agent", monitor_node),
    ]:
        graph.add_node(name, node)
        graph.add_edge(prior, name)
        prior = name
    graph.add_edge(prior, END)
    return graph.compile().invoke({"actions": []})
