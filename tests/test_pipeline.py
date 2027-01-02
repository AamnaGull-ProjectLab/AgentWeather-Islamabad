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


def test_recent_reading_across_hour_boundary(raw, monkeypatch):
    stamp = raw.index[-1]
    now = stamp + pd.Timedelta(minutes=3)
    earlier = stamp - pd.Timedelta(minutes=4)
    monkeypatch.setattr(data, "archive", lambda *a: raw)
    monkeypatch.setenv("OPENWEATHER_KEY", " test ")
    monkeypatch.setenv("AQICN_TOKEN", " test ")

    def source(url, **params):
        if "waqi" in url:
            return {
                "data": {
                    "time": {
                        "s": earlier.tz_convert(data.TZ).strftime("%F %T"),
                        "tz": "+05:00",
                    },
                    "aqi": "99",
                    "city": {"name": "Islamabad", "geo": [33.7, 73.04]},
                }
            }
        assert params["appid"] == "test"
        return {
            "dt": earlier.timestamp(),
            "main": {"temp": 22, "humidity": 80},
            "wind": {"speed": 2},
        }

    monkeypatch.setattr(data, "request", source)
    current, issues = data.live(now)
    assert not issues
    overrides = {stamp: current.attrs["overlay"]}
    frame = data.dataset(raw, overrides)
    assert frame.temperature.iloc[-1] == 22 and frame.aqi.iloc[-1] == 99
    assert frame.target_temperature.iloc[-25] == raw.temperature.iloc[-1]
    assert frame.target_aqi.iloc[-25] == raw.aqi.iloc[-1]
    assert "direction via Open-Meteo" in current.weather_source.iloc[-1]


def test_station_search_rejects_distant_and_stale(raw, monkeypatch):
    now = raw.index[-1]
    monkeypatch.setenv("AQICN_TOKEN", "mock")

    def station(t):
        return {
            "data": {
                "time": {"iso": t.isoformat()},
                "aqi": 110,
                "city": {"geo": [33.69, 73.04], "name": "Islamabad"},
            }
        }

    def reply(path, **params):
        if "geo:" in path:
            return station(now - pd.Timedelta(hours=3))
        if "search/" in path:
            return {
                "data": [
                    {"uid": 1, "station": {"geo": [31, 74]}},
                    {"uid": 2, "station": {"geo": [33.7, 73.01]}},
                ]
            }
        assert path.endswith("@2/")
        return station(now)

    monkeypatch.setattr(data, "request", reply)
    assert data.air_reading(lambda: now)[1] == {"aqi": 110}


def test_drift_ignores_duplicate_forecasts(raw):
    frame = data.dataset(raw)
    history = [
        dict(
            metric="temperature",
            target=str(raw.index[-1]),
            lead=24,
            value=100,
            version="v1",
        )
    ] * 30
    check = agents.drift(naive(frame), frame, raw, history)[1]
    assert check["n"] == 1 and check["score"] is None


def test_ingestion_ledger_replacing_delayed_reading(raw):
    from pipeline import input_overrides

    t = raw.index[-1]
    logs = pd.DataFrame(
        {
            "category": ["ingestion", "ingestion"],
            "payload": ['{"prior_inputs":{"aqi":95}}', "{}"],
        },
        index=[t, t + pd.Timedelta(minutes=30)],
    )
    assert input_overrides(logs)[t] == {}


def test_no_key_or_request_url_in_logs(raw, monkeypatch):
    monkeypatch.setattr(data, "archive", lambda *args: raw)
    monkeypatch.setenv("OPENWEATHER_KEY", "private")
    monkeypatch.setenv("AQICN_TOKEN", "private")

    def mock(*args, **kwargs):
        response = requests.Response()
        response.status_code = 401
        response.url = "https://example.invalid/?token=private"
        return response

    monkeypatch.setattr(requests.Session, "get", mock)
    _, errors = data.live(raw.index[-1])
    assert len(errors) == 2 and all("401" in e and "private" not in e for e in errors)


def test_reported_station_delay(raw, monkeypatch):
    now = pd.Timestamp("2026-12-27T17:12:00Z")
    monkeypatch.setenv("AQICN_TOKEN", "dummy")

    def delayed(path, **kwargs):
        if "search/" in path:
            return {"data": []}
        return {"data": {"time": {"iso": "2026-12-27T11:30:00+00:00"}, "aqi": 155}}

    monkeypatch.setattr(data, "request", delayed)
    with pytest.raises(data.ProviderError, match="342 minutes old"):
        data.air_reading(lambda: now)


@pytest.mark.parametrize("fail_fit", [False, True])
def test_cloud_hourly_roundtrip(raw, tmp_path, monkeypatch, fail_fit):
    import pipeline
    from weather import analytics

    monkeypatch.chdir(tmp_path)
    bundle = naive(data.dataset(raw))
    now = raw.index[-1] + pd.Timedelta(minutes=15)

    class Memory:
        def __init__(self):
            self.d = {"raw": raw.iloc[:-1], "features": data.dataset(raw.iloc[:-1])}
            self.log(now - pd.Timedelta(hours=1), validation={"n_train": 450})

        def log(self, stamp, **records):
            rows = pd.DataFrame(
                [
                    {"category": k, "payload": json.dumps(v, allow_nan=False)}
                    for k, v in records.items()
                ],
                index=[stamp] * len(records),
            )
            self.d["ledger"] = pd.concat([self.d.get("ledger"), rows])

        def put(self, key, df):
            rows = pd.concat([self.d[key], df])
            self.d[key] = rows[~rows.index.duplicated(keep="last")]

        def read(self, key):
            assert key != "features", "Hourly forecast must not re-query the feature table"
            return self.d[key]

        def load(self):
            return bundle

    current = raw.tail(1).copy()
    current.attrs["overlay"] = {"temperature": 12.3}
    current.attrs["observation"] = dict(celsius=12.3, observed_at=now.isoformat())
    monkeypatch.setattr(
        data, "live", lambda now, **kwargs: (current.copy(), ["AQICN fallback: test"])
    )
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("TEAM_WEBHOOK", raising=False)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "step.md"))
    monkeypatch.setattr(analytics, "explain", lambda *a: {})
    store = Memory()
    if fail_fit:
        monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
        monkeypatch.setattr(agents, "drift", lambda *a: [
            dict(metric="temperature", kind="data", score=.8, threshold=.45)
        ])

        def fail(*args):
            raise RuntimeError("training unavailable")

        monkeypatch.setattr(pipeline, "fit", fail)
        with pytest.raises(RuntimeError, match="training unavailable"):
            pipeline.execute(store, "hourly", now)
        assert "snapshot=ready" in (tmp_path / "out").read_text()
    else:
        pipeline.execute(store, "hourly", now)
    exported = json.loads((tmp_path / "latest.json").read_text())
    assert exported["observation"] == current.attrs["observation"]
    assert exported["diagnostics"] == ["AQICN fallback: test"]
    assert len(exported["state"]["ledger"]) == 192
    assert exported["state"]["report_status"] == "disabled"
    assert store.d["features"].temperature.iloc[-1] == 12.3
    assert store.d["features"].target_temperature.iloc[-25] == raw.temperature.iloc[-1]


def test_sarimax_alternate_optimizer(monkeypatch):
    from unittest.mock import Mock
    fit = Mock()
    monkeypatch.setattr(models, "SARIMAX", fit)
    fit.return_value.fit.side_effect = [
        Mock(mle_retvals={"converged": False}),
        Mock(mle_retvals={"converged": True}, params=np.array([2., 3., 4.])),
    ]
    coef = models.stable_regression("humidity", np.ones((10, 1)), np.ones((10, 2)))
    assert coef.tolist() == [[2., 3.]]
    assert fit.return_value.fit.call_args.kwargs["method"] == "powell"


def test_humidity_failure_is_local(monkeypatch):
    from unittest.mock import Mock
    fit = Mock()
    monkeypatch.setattr(models, "SARIMAX", fit)
    fit.return_value.fit.return_value.mle_retvals = {"converged": False}
    cols = ["humidity", "clock_sin", "clock_cos", "year_sin", "year_cos"]
    options = models.fit_models("humidity", cols, np.ones((10, 1, 5)),
                                np.ones((10, len(data.OUTPUT))), object())
    assert set(options) == {"forest", "blend", "naive", "lstm"}


def test_daily_training_still_reads_persisted_features(raw, monkeypatch):
    from unittest.mock import Mock
    import pipeline

    frame = data.dataset(raw)
    store = Mock()
    store.read.side_effect = {"raw": raw, "features": frame}.__getitem__
    fit = Mock()
    monkeypatch.setattr(pipeline, "fit", fit)
    pipeline.execute(store, "train", raw.index[-1])
    assert [c.args[0] for c in store.read.call_args_list] == ["raw", "features"]
    pd.testing.assert_frame_equal(fit.call_args.args[2], frame)
    assert fit.call_args.args[-1] == "daily"
