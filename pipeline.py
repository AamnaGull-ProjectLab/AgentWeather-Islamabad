"""One scheduler entry point. Bootstrap once, then run hourly and daily."""

import argparse
import json
import os
from pathlib import Path

import pandas as pd

from weather import agents, analytics, data, evaluation, models
from weather.store import Store


def ingest(store, now, bootstrap):
    hour = now.floor("h")
    pieces = []
    if bootstrap:
        boundary = hour.date() - pd.Timedelta(days=8)
        pieces.append(
            data.archive(str(hour.date() - pd.Timedelta(days=365)), str(boundary))
        )
        start = pd.Timestamp(boundary, tz="UTC") + pd.Timedelta(days=1)
    else:
        old = store.read("raw")
        pieces.append(old)
        start = old.index.max() + pd.Timedelta(hours=1)
    if start < hour:
        recent = data.archive(str(start.date()), str(hour.date()), True)
        pieces.append(recent.loc[start : hour - pd.Timedelta(hours=1)])
    current, issues = data.live(now)
    pieces.append(current)
    raw = pd.concat(pieces)
    raw = raw[~raw.index.duplicated(keep="last")].sort_index()
    delta = raw if bootstrap else raw.loc[min(start, hour) :]
    store.put("raw", delta)
    frame = data.dataset(raw)
    store.put(
        "features",
        frame if bootstrap else frame.loc[min(start, hour) - pd.Timedelta(hours=24) :],
    )
    store.log(
        now,
        ingestion=dict(
            rows=len(delta),
            weather=current.weather_source.iloc[0],
            air=current.air_source.iloc[0],
            fallbacks=issues,
        ),
    )
    print("Ingested", len(delta), "hours", issues, flush=True)
    return raw


def fit(store, stamp, frame, raw, previous, reason):
    eda = analytics.explore(raw)
    bundle, validation = models.train(frame, previous)
    changed = [k for k in bundle if not previous or bundle[k] is not previous[k]]
    validation["alerts"] = evaluation.alert_quality(bundle, frame, validation["split"])
    validation["promoted"] = changed
    if changed:
        store.promote(bundle)
    print("Promotion", changed, flush=True)
    store.log(
        stamp,
        baseline=[r for r in validation["scores"] if r["family"] == "naive"],
        candidates=[r for r in validation["scores"] if r["family"] != "naive"],
        validation=validation,
        training=dict(reason=reason, changed=changed),
        eda=eda,
    )
    return bundle, validation


def execute(store, mode, now):
    bootstrap = mode == "bootstrap"
    raw = store.read("raw") if mode == "train" else ingest(store, now, bootstrap)
    frame = store.read("features").loc[:, data.dataset(raw).columns]
    if not frame.index.equals(raw.asfreq("h").index):
        raise RuntimeError("Feature Store has not materialized latest observations")
    bundle = store.load()
    if mode == "train":
        fit(store, now, frame, raw, bundle, "daily")
        return
    logs = store.read("ledger")

    def recent(name, hours=96):
        rows = logs.loc[logs.category == name]
        if hours:
            rows = rows.loc[rows.index >= now - pd.Timedelta(hours=hours)]
        return [json.loads(s) for s in rows.payload]

    def latest(name):
        return (recent(name, None) or [{}])[-1]

    if bootstrap or bundle is None:
        bundle, validation = fit(store, now, frame, raw, bundle, "bootstrap")
    else:
        validation = latest("validation")
    history = [
        row for group in recent("forecast") for row in group if row["lead"] == 24
    ]
    state = agents.run(bundle, frame, raw, latest("state"), history)
    failed = [c for c in state["calls"] if c["status"] == "failed"]
    for failure in failed:
        print("::warning::Groq fallback", failure["response"])
    events = [c for c in state["checks"] if c["action"] in ("retrain", "cooldown")]
    for line in state["actions"]:
        print(line, flush=True)
    if events:
        print("::warning::Drift detected", json.dumps(events), flush=True)
    context = {
        k: state[k]
        for k in ("alerts", "report", "report_day", "last_request", "report_status")
    }
    store.log(
        now,
        forecast=state["ledger"],
        state=context,
        actions=state["actions"],
        calls=state["calls"],
        failures=failed,
        drift=state["checks"],
        events=events,
    )
    result = dict(
        mode="Scheduled forecast",
        issued=str(frame.index[-1]),
        state=state,
        validation=validation,
        eda=analytics.explore(raw),
        shap=analytics.explain(bundle, frame),
        failures=[r for batch in recent("failures") for r in batch] + failed,
        events=[r for batch in recent("events") for r in batch] + events,
        sources=raw.iloc[-1][["weather_source", "air_source"]].to_dict(),
    )
    Path("latest.json").write_text(json.dumps(result, allow_nan=False))
    if state["trigger"] and not bootstrap:
        if url := os.getenv("TEAM_WEBHOOK"):
            import requests

            try:
                requests.post(
                    url,
                    json={"text": "Islamabad drift detected. Review Actions logs."},
                    timeout=10,
                ).raise_for_status()
            except requests.RequestException:
                store.log(now, notification="webhook failed")
        fit(store, pd.Timestamp.now(tz="UTC"), frame, raw, bundle, "drift")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["bootstrap", "hourly", "train"])
    args = parser.parse_args()
    store = Store()
    now = pd.Timestamp.now(tz="UTC")
    try:
        execute(store, args.mode, now)
    except Exception as exc:
        store.log(now, pipeline_failure=dict(mode=args.mode, error=type(exc).__name__))
        raise
