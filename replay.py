"""Rebuild the public example from a fixed historical period without cloud secrets."""

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd

from weather import agents, analytics, data, evaluation, models


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--reuse", action="store_true", help="Reuse your trusted local fit"
    )
    args = parser.parse_args()
    cache = Path(".cache")
    cache.mkdir(exist_ok=True)
    path = Path("sample/islamabad.csv.gz")
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        data.archive("2026-01-01", "2026-12-20").to_csv(path)
    result = build(cache, path, reuse=args.reuse)
    Path("example.json").write_text(json.dumps(result, allow_nan=False, indent=2))
    print(result["state"]["report"])


def build(cache, path, *, reuse=False):
    full = pd.read_csv(path, index_col=0, parse_dates=True)
    raw = full.iloc[:-24]
    eda = analytics.explore(raw)
    frame = data.dataset(raw)
    model = cache / "fit.pkl"
    if reuse:
        bundle, validation = joblib.load(model)
    else:
        bundle, validation = models.train(frame, original_replay=True)
        joblib.dump((bundle, validation), model)
    validation["alerts"] = evaluation.alert_quality(bundle, frame, validation["split"])
    state = agents.run(bundle, frame, raw, {}, [], enabled=False)
    result = dict(
        mode="Historical replay",
        issued=str(raw.index[-1]),
        eda=eda,
        validation=validation,
        state=state,
        failures=[],
        events=[],
        test=evaluation.holdout(bundle, frame, full),
        shap=analytics.explain(bundle, frame),
    )
    return result


if __name__ == "__main__":
    main()
