import numpy as np

from .data import TZ, observations
from .models import LENGTH, predict, windows


def explore(raw):
    obs = observations(raw)
    local = obs.index.tz_convert(TZ)
    stats = obs.describe(percentiles=[0.05, 0.5, 0.95]).T
    stats["missing"] = obs.isna().sum()
    stats["persistence_24h"] = obs.corrwith(obs.shift(24))
    return dict(
        summary=stats.round(4).to_dict("index"),
        hourly=obs.groupby(local.hour).mean().round(3).to_dict("list"),
        monthly=obs.groupby(local.strftime("%Y-%m")).mean().round(3).to_dict("index"),
        correlation=obs.corr().round(3).to_dict(),
        daily=obs.resample("D").mean().round(3).rename(index=str).to_dict("index"),
    )


def explain(bundle, frame):
    """Exact grouped Shapley values for the first target, relative to training means."""
    import shap

    groups = ["Weather", "Air quality", "Wind", "Calendar", "Changes and rolling means"]
    result = {}
    for metric, spec in bundle.items():
        columns = spec["columns"]
        ids = np.array(
            [
                4
                if "_delta" in k or "_mean" in k
                else 1
                if k in ("aqi", "pm25")
                else 2
                if k.startswith(("wind", "direction"))
                else 0
                if k in ("temperature", "humidity", "rain", "uv", "missing")
                else 3
                for k in columns
            ]
        )
        point = windows(frame[columns].tail(24 + LENGTH - 1))[0]
        base = spec["reference"].mean(axis=0)

        def evaluate(mask, ids=ids, point=point, base=base, metric=metric, spec=spec):
            data = np.where(mask[:, None, ids].astype(bool), point, base)
            return predict(metric, spec["family"], spec["model"], data)

        explanation = shap.Explainer(evaluate, np.zeros((1, 5)), algorithm="exact")(
            np.ones((1, 5))
        )
        result[metric] = dict(zip(groups, explanation.values[0].tolist()))
    return result
