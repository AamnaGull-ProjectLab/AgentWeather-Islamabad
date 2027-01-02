"""Direct +24 hour models. Each sequence ends at its own observation hour."""

import numpy as np
import pandas as pd
import torch
from sklearn.ensemble import RandomForestRegressor
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.statespace.sarimax import SARIMAX
from torch import nn

from .data import OUTPUT

torch.set_num_threads(2)
LENGTH = 12


def windows(x):
    return np.lib.stride_tricks.sliding_window_view(
        x.to_numpy(float), LENGTH, axis=0
    ).transpose(0, 2, 1)


def delta(metric, predicted, actual):
    residual = np.asarray(predicted) - np.asarray(actual)
    return (residual + 180) % 360 - 180 if metric == "bearing" else residual


def score(metric, predicted, actual):
    error = delta(metric, predicted, actual)
    center = np.mean(actual)
    if metric == "bearing":
        center = np.angle(np.exp(1j * np.radians(actual)).mean(), deg=True)
    denom = np.mean(delta(metric, center, actual) ** 2)
    mse = np.mean(error**2)
    return dict(
        rmse=float(np.sqrt(mse)),
        mae=float(abs(error).mean()),
        r2=float(1 - mse / denom) if denom > 1e-10 else None,
    )


class SequenceNet(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.rnn = nn.LSTM(width, 40, batch_first=True)
        self.head = nn.Linear(40, 9)

    def forward(self, x):
        return self.head(self.rnn(x)[0][:, -1])


def encode(y):
    return np.column_stack(
        [y[:, :4], np.sin(np.radians(y[:, 4])), np.cos(np.radians(y[:, 4])), y[:, 5:]]
    )


def neural(x, y):
    torch.manual_seed(17)
    sx, sy = StandardScaler(), StandardScaler()
    a = torch.tensor(
        sx.fit_transform(x.reshape(-1, x.shape[-1])).reshape(x.shape),
        dtype=torch.float32,
    )
    b = torch.tensor(sy.fit_transform(encode(y)), dtype=torch.float32)
    net = SequenceNet(x.shape[-1])
    opt = torch.optim.Adam(net.parameters(), lr=0.003)
    for _ in range(12):
        for ids in torch.randperm(len(a)).split(128):
            loss = nn.functional.mse_loss(net(a[ids]), b[ids])
            opt.zero_grad()
            loss.backward()
            opt.step()
    return sx, sy, net.eval()


def components(metric, columns):
    if metric == "bearing":
        return [columns.index("direction_sin"), columns.index("direction_cos")]
    return [columns.index("rain" if metric == "wet" else metric)]


def stable_regression(metric, z, exog):
    coefficients = []
    for series in z.T:
        for method in ("lbfgs", "powell"):
            try:
                result = SARIMAX(
                    series, exog, order=(1, 0, 0), enforce_stationarity=True
                ).fit(method=method, disp=False, maxiter=100)
                if result.mle_retvals["converged"] and np.isfinite(result.params).all():
                    coefficients.append(result.params[:exog.shape[1]])
                    break
            except (np.linalg.LinAlgError, FloatingPointError):
                pass
            print(f"::warning::SARIMAX {metric} failed with {method}", flush=True)
        else:
            return None
    return np.array(coefficients)


def fit_models(metric, columns, x, y, network):
    indices = components(metric, columns)
    target = y[:, OUTPUT.index(metric)]
    z = encode(y)[:, 4:6] if metric == "bearing" else target[:, None]
    forest = RandomForestRegressor(
        n_estimators=50, max_depth=12, min_samples_leaf=7, random_state=17, n_jobs=2
    )
    forest.fit(x[:, -1], z if len(indices) == 2 else target)
    # Fit dynamic regression, retain the long-run regression terms. Future
    # residuals are unknown, so inference never conditions on validation labels.
    idx = indices + [
        columns.index(k) for k in ("clock_sin", "clock_cos", "year_sin", "year_cos")
    ]
    exog = np.column_stack([np.ones(len(x)), x[:, -1, idx]])
    coefs = stable_regression(metric, z, exog)
    candidates = {
        "naive": indices,
        "forest": forest,
        "lstm": network,
    }
    if coefs is not None:
        candidates["sarimax"] = (idx, coefs)
    if metric in ("temperature", "humidity", "uv"):
        candidates["blend"] = (forest, indices[0])
    return candidates


def predict(metric, family, model, x):
    if family == "naive":
        p = x[:, -1, model]
        if metric == "wet":
            p = p >= 0.1
    elif family == "blend":
        forest, index = model
        p = 0.5 * (forest.predict(x[:, -1]) + x[:, -1, index])
    elif family == "forest":
        p = model.predict(x[:, -1])
    elif family == "sarimax":
        idx, coef = model
        p = np.column_stack([np.ones(len(x)), x[:, -1, idx]]) @ coef.T
    else:
        sx, sy, net = model
        scaled = sx.transform(x.reshape(-1, x.shape[-1])).reshape(x.shape)
        with torch.no_grad():
            out = sy.inverse_transform(
                net(torch.tensor(scaled, dtype=torch.float32)).numpy()
            )
        j = OUTPUT.index(metric)
        p = out[:, 4:6] if j == 4 else out[:, j + int(j > 4)]
    if metric == "bearing":
        return np.degrees(np.arctan2(p[:, 0], p[:, 1])) % 360
    return np.clip(
        p.ravel().astype(float),
        -90 if metric == "temperature" else 0,
        {"humidity": 100, "wet": 1}.get(metric, np.inf),
    )


def split(frame):
    x = frame.loc[:, ~frame.columns.str.startswith("target_")]
    seq = windows(x)
    y = frame[["target_" + k for k in OUTPUT]].to_numpy()[LENGTH - 1 :]
    stamps = frame.index[LENGTH - 1 :]
    valid = np.isfinite(seq).all(axis=(1, 2)) & np.isfinite(y).all(axis=1)
    cut = stamps[valid][int(0.8 * valid.sum())]
    train = valid & (stamps + pd.Timedelta(hours=24) < cut)
    test = valid & (stamps >= cut)
    return list(x), seq[train], y[train], seq[test], y[test], str(cut)


def train(frame, incumbent=None, *, original_replay=False):
    columns, x, y, val, truth, cut = split(frame)
    if incumbent and incumbent["aqi"]["columns"] != columns:
        raise ValueError(
            "Training feature schema changed. Check feature order before promotion."
        )
    network = neural(x, y)
    rows, selected, excluded = [], {}, []
    for j, metric in enumerate(OUTPUT):
        candidates = fit_models(metric, columns, x, y, network)
        if "sarimax" not in candidates:
            excluded.append(dict(metric=metric, family="sarimax", reason="fit failed"))
        if original_replay and metric != "temperature":
            candidates.pop("blend", None)
        errors = {}
        if incumbent:
            candidates["incumbent"] = incumbent[metric]["model"]
        for name, model in candidates.items():
            family = incumbent[metric]["family"] if name == "incumbent" else name
            metrics = score(metric, predict(metric, family, model, val), truth[:, j])
            rows.append(dict(metric=metric, family=name, **metrics))
            errors[name] = metrics["rmse"]
        best = min(errors, key=errors.get)
        if incumbent and errors["incumbent"] <= errors[best]:
            selected[metric] = incumbent[metric]
        else:
            selected[metric] = dict(
                model=candidates[best],
                family=best,
                rmse=errors[best],
                reference=x[:: max(1, len(x) // 100), -1, :],
                columns=columns,
                trained=str(frame.index[-1]),
            )
        print(metric, selected[metric]["family"], errors, flush=True)
    return selected, dict(scores=rows, excluded=excluded, split=cut, n_train=len(x), n_validation=len(val))


def forecast(bundle, frame):
    values = {}
    for metric, item in bundle.items():
        seq = windows(frame[item["columns"]].tail(24 + LENGTH - 1))
        if len(seq) != 24 or not np.isfinite(seq).all():
            raise ValueError("Incomplete feature history")
        values[metric] = predict(metric, item["family"], item["model"], seq)
    return pd.DataFrame(values, index=frame.index[-24:] + pd.Timedelta(hours=24))
