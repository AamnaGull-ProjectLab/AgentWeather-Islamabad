"""One scheduler entry point. Bootstrap once, then run hourly and daily."""

import json
import os
import time
from pathlib import Path

# Resolve the no-dependency demo before importing the ML and cloud modules.
if __name__ == "__main__":
    from run_mode import parse_run
    args = parse_run()

import pandas as pd

from weather import agents, analytics, data, evaluation, models
from weather.store import Store, last_drift_fit


def input_overrides(logs):
    # For repeated runs within an hour the last ingestion wins, including
    # an empty override when a current observation has become available.
    if logs is None:
        return {}
    return {
        stamp.floor("h"): json.loads(payload).get("prior_inputs", {})
        for stamp, payload in logs.loc[logs.category == "ingestion", "payload"].items()
    }


def ingest(store, now, bootstrap, logs=None):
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
    current, issues = data.live(now, clock=lambda: pd.Timestamp.now(tz="UTC"))
    print("Sources", current.weather_source.iloc[0], "|", current.air_source.iloc[0])
    overlays = input_overrides(logs)
    overlays[hour] = current.attrs.pop("overlay", {})
    observation = current.attrs.pop("observation", None)
    pieces.append(current)
    raw = pd.concat(pieces)
    raw = raw[~raw.index.duplicated(keep="last")].sort_index()
    delta = raw if bootstrap else raw.loc[min(start, hour) :]
    store.put("raw", delta)
    frame = data.dataset(raw, overlays)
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
            prior_inputs=overlays[hour],
        ),
    )
    print("Ingested", len(delta), "hours", issues, flush=True)
    raw.attrs["observation"] = observation
    return raw, frame, issues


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
    logs = None if bootstrap or mode == "train" else store.read("ledger")
    if mode == "train":
        raw = store.read("raw")
        columns = data.dataset(raw).columns
        for wait in (0, 10, 30):
            if wait:
                time.sleep(wait)
            frame = store.read("features").loc[:, columns]
            if frame.index.equals(raw.asfreq("h").index):
                break
        else:
            raise RuntimeError("Feature Store has not materialized latest observations")
    else:
        # Both writes and the ingestion log must succeed before inference.
        # Reuse the complete frame built from stored history and new observations.
        raw, frame, issues = ingest(store, now, bootstrap, logs)
        if not frame.index.equals(raw.asfreq("h").index):
            raise RuntimeError("Ingested features do not match the hourly grid")
        print("Using features from this ingestion", flush=True)
    bundle = store.load()
    if mode == "train":
        fit(store, now, frame, raw, bundle, "daily")
        return
    if logs is None:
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
    previous = latest("state")
    # A request can be persisted before training starts. Base cooldown on
    # completed drift fits, including recovery from a dropped ledger response.
    previous["last_request"] = last_drift_fit(logs)
    state = agents.run(bundle, frame, raw, previous, history)
    if state["calls"]:
        state["bulletin_call"] = state["calls"][-1]
    else:
        state["bulletin_call"] = previous.get("bulletin_call")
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
    context["bulletin_call"] = state["bulletin_call"]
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
        run_event="watchdog" if os.getenv("WATCHDOG") == "true" else os.getenv("GITHUB_EVENT_NAME", "local"),
        run_number=os.getenv("GITHUB_RUN_NUMBER", ""),
        diagnostics=issues,
        observation=raw.attrs.get("observation"),
        collected_at=pd.Timestamp.now(tz="UTC").isoformat(),
        issued=str(frame.index[-1]),
        state=state,
        validation=validation,
        eda=analytics.explore(raw),
        shap=analytics.explain(bundle, frame),
        failures=[r for batch in recent("failures") for r in batch] + failed,
        events=[r for batch in recent("events") for r in batch] + events,
        sources=raw.iloc[-1][["weather_source", "air_source"]].to_dict(),
    )
    result["training_action"] = "bootstrap completed" if bootstrap else "none"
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
        try:
            _, updated = fit(store, pd.Timestamp.now(tz="UTC"), frame, raw, bundle, "drift")
        except Exception:
            # The ledger already contains this complete forecast. Retain it
            # even if the subsequent fit or its registry write fails.
            result["training_action"] = "Drift training or its persistence failed. Check Actions."
            Path("latest.json").write_text(json.dumps(result, allow_nan=False), encoding="utf8")
            if output := os.getenv("GITHUB_OUTPUT"):
                with open(output, "a") as f:
                    print("snapshot=ready", file=f)
            raise
        result["training_action"] = "Drift training completed. Promoted outputs: " + (
            ", ".join(updated["promoted"]) or "none"
        )
    Path("latest.json").write_text(
        json.dumps(result, allow_nan=False), encoding="utf-8"
    )
    if summary := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as out:
            print("## Islamabad forecast", result["issued"], file=out)
            for line in issues + state["actions"] + [result["training_action"]]:
                print("-", line, file=out)


if __name__ == "__main__":
    store = None
    now = pd.Timestamp.now(tz="UTC")
    try:
        store = Store()
        now = pd.Timestamp.now(tz="UTC")
        execute(store, args.mode, now)
    except Exception as exc:
        # Only emit the class and project frame, never request URLs or keys.
        import traceback
        frames = [f for f in traceback.extract_tb(exc.__traceback__)
                  if Path(f.filename).parent in (Path.cwd(), Path.cwd() / "weather")]
        where = frames[-1] if frames else None
        location = f"{Path(where.filename).name} {where.name} line {where.lineno}" if where else "startup"
        print(f"::error::{args.mode} {type(exc).__name__} in {location}", flush=True)
        if store is None:
            raise
        try:
            store.log(now, pipeline_failure=dict(mode=args.mode, error=type(exc).__name__))
        except Exception as log_error:
            print(f"::warning::Failure log unavailable ({type(log_error).__name__})")
        raise
