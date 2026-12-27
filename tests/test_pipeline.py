import json

import numpy as np
import pandas as pd
import pytest
import requests

from weather import agents, data, models


@pytest.fixture
def raw():
    return pd.read_csv(
        "sample/islamabad.csv.gz", index_col=0, parse_dates=True, nrows=600
    )


def naive(frame):
    columns = [k for k in frame if not k.startswith("target_")]
    return {
        k: dict(
            family="naive",
            model=models.components(k, columns),
            columns=columns,
            trained="v1",
            reference=frame[columns].tail(168).to_numpy(),
            rmse=1.0,
        )
        for k in data.OUTPUT
    }


def test_gaps_cannot_see_future(raw):
    raw = raw.drop(raw.index[201:211])
    earlier = data.features(raw.iloc[:350])
    pd.testing.assert_frame_equal(earlier, data.features(raw).loc[earlier.index])
    assert earlier.iloc[201].temperature == earlier.iloc[200].temperature
    assert earlier.iloc[210].missing == 8
    assert np.isnan(data.dataset(raw).iloc[177].target_temperature)


def test_target_shift_and_embargo(raw):
    frame = data.dataset(raw)
    assert frame.target_temperature.iloc[0] == raw.temperature.iloc[24]
    assert frame.filter(like="target_").tail(24).isna().all().all()
    frame["counter"] = np.arange(len(frame))
    _, train, _, val, _, _ = models.split(frame)
    assert train[-1, -1, -1] + 24 < val[0, -1, -1]


def test_direction():
    assert models.score("bearing", [359, 1], [1, 359])["rmse"] == 2


def test_graph_and_daily_reuse(raw):
    frame = data.dataset(raw)
    bundle = naive(frame)
    state = agents.run(bundle, frame, raw, {}, [], False)
    assert len(state["ledger"]) == 192
    assert state["calls"][0]["status"] == "disabled"
    assert len(state["actions"]) == 4
    second = agents.run(bundle, frame, raw, state, [], False)
    assert second["calls"] == []
    for row in state["ledger"]:
        assert 1 <= row["lead"] <= 24
        t = pd.Timestamp(row["target"]) - pd.Timedelta(hours=24)
        if row["metric"] == "temperature":
            assert row["value"] == raw.at[t, "temperature"]


def test_all_thresholds_and_failed_call(monkeypatch):
    frame = pd.DataFrame(
        {k: [value] for k, value, *_ in agents.RULES},
        index=pd.date_range("2026-01-01", periods=1, tz="UTC"),
    )
    assert len(agents.alerts(frame)) == 6
    monkeypatch.setenv("GROQ_API_KEY", "dummy")

    def timeout(*args, **kwargs):
        raise requests.Timeout()

    monkeypatch.setattr(requests, "post", timeout)
    answer, log = agents.generate("test", "fallback", True)
    assert answer == "fallback" and log["status"] == "failed"


def test_model_drift_requires_mature_predictions(raw):
    frame = data.dataset(raw)
    bundle = naive(frame)
    history = [
        dict(metric="temperature", target=str(t), lead=24, value=100, version="v1")
        for t in raw.index[-24:]
    ]

    def model_check(rows):
        return agents.drift(bundle, frame, raw, rows)[1]

    assert model_check(history[:-1])["score"] is None
    assert model_check(history)["score"] > 1.5
    bundle["temperature"]["reference"][:, :] = 1000
    state = agents.run(bundle, frame, raw, {}, history, False)
    assert state["trigger"] and state["checks"][0]["action"] == "retrain"
    assert not agents.run(bundle, frame, raw, state, history, False)["trigger"]


def test_example():
    with open("example.json") as file:
        snapshot = json.load(file)
    assert len(snapshot["state"]["ledger"]) == 192
    assert set(snapshot["shap"]) == set(data.OUTPUT)
    assert len(snapshot["test"]) == 16


def test_live_alignment(raw, monkeypatch):
    t = raw.index[-1]
    monkeypatch.setattr(data, "archive", lambda *args: raw)
    monkeypatch.setenv("OPENWEATHER_KEY", "dummy")
    monkeypatch.setenv("AQICN_TOKEN", "dummy")

    def source(url, **params):
        if "waqi" in url:
            return {
                "data": {"time": {"iso": str(t - pd.Timedelta(hours=2))}, "aqi": 400}
            }
        return {
            "dt": t.timestamp(),
            "main": {"temp": 23, "humidity": 40},
            "wind": {"speed": 5, "deg": 20},
        }

    monkeypatch.setattr(data, "request", source)
    df, issues = data.live(t)
    assert df.wind.iloc[0] == 18 and df.aqi.iloc[0] == raw.aqi.iloc[-1]
    assert len(issues) == 1


def test_failed_bulletin_retries_once_successful(raw, monkeypatch):
    frame = data.dataset(raw)
    model = naive(frame)
    monkeypatch.setenv("GROQ_API_KEY", "dummy")
    monkeypatch.delenv("GROQ_MODEL", raising=False)

    def answer(*args, **kwargs):
        assert kwargs["json"]["model"] == "openai/gpt-oss-20b"
        response = requests.Response()
        response.status_code = 200
        response._content = (
            b'{"choices":[{"message":{"content":"Islamabad bulletin"}}]}'
        )
        return response

    monkeypatch.setattr(requests, "post", answer)
    prior = agents.run(model, frame, raw, {}, [], False)
    prior["report_status"] = "failed"
    retried = agents.run(model, frame, raw, prior, [])
    assert retried["report_status"] == "ok"
    assert agents.run(model, frame, raw, retried, [])["calls"] == []


def test_air_token_error_and_valid_station(raw, monkeypatch):
    now = raw.index[-1]
    monkeypatch.setenv("AQICN_TOKEN", "dummy")
    monkeypatch.setattr(data, "archive", lambda *args: raw)
    monkeypatch.setattr(
        data, "request", lambda *a, **kw: {"status": "error", "data": "Invalid key"}
    )
    assert "invalid token" in data.live(now)[1][-1]
    sample = {"time": {"iso": str(now)}, "aqi": 96, "city": {"name": "Islamabad"}}
    monkeypatch.setattr(
        data, "request", lambda *a, **kw: {"status": "ok", "data": sample}
    )
    assert data.live(now)[0].aqi.iloc[0] == 96
