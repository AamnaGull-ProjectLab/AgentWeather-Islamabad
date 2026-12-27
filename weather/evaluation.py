from .agents import RULES
from .data import OUTPUT, observations
from .models import forecast, predict, score, windows


def alert_quality(bundle, frame, cutoff):
    x = frame.loc[cutoff:]
    seq = windows(frame.loc[:, bundle["aqi"]["columns"]])[-len(x) :]
    rows = []
    for k, threshold, *_ in RULES:
        spec = bundle[k]
        actual = x["target_" + k].to_numpy()
        import numpy as np

        valid = np.isfinite(actual) & np.isfinite(seq).all(axis=(1, 2))
        hit = actual[valid] >= threshold
        raised = predict(k, spec["family"], spec["model"], seq[valid]) >= threshold
        tp = int((hit & raised).sum())
        rows.append(
            dict(
                metric=k,
                actual=int(hit.sum()),
                raised=int(raised.sum()),
                correct=tp,
                precision=tp / int(raised.sum()) if raised.any() else None,
                recall=tp / int(hit.sum()) if hit.any() else None,
            )
        )
    return rows


def holdout(bundle, frame, raw):
    f = forecast(bundle, frame)
    y = observations(raw)
    return [
        dict(metric=k, family=name, **score(k, pred, y.loc[f.index, k].to_numpy()))
        for k in OUTPUT
        for name, pred in [
            ("selected", f[k].to_numpy()),
            ("naive", y[k].shift(24).loc[f.index].to_numpy()),
        ]
    ]
