from unittest.mock import Mock

import pandas as pd
import pytest
from requests.exceptions import ConnectionError, SSLError, Timeout

from weather.store import Store


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr("weather.store.time.sleep", lambda _: None)
    db = Store.__new__(Store)
    db.put = Mock(side_effect=[ConnectionError("lost response"), None])
    db.read = Mock()
    return db


stamp = pd.Timestamp("2026-12-28T08:14:16.123456Z")


@pytest.mark.parametrize("count", [0, 1, 2])
def test_reconcile(store, count):
    def receipt(name):
        saved = store.put.call_args.args[1].iloc[:count].copy()
        saved.index = saved.index.floor("ms")
        return saved

    store.read.side_effect = receipt
    store.log(stamp, forecast=[1], events=["drift"])
    assert store.put.call_count == (1 if count == 2 else 2)
    if count < 2:
        retry = store.put.call_args.args[1]
        assert list(retry.category) == ["forecast", "events"][count:]
        assert (retry.index == stamp).all()


def test_outage_is_visible(store):
    store.put.side_effect = Timeout()
    store.read.side_effect = ConnectionError()
    with pytest.raises(ConnectionError):
        store.log(stamp, forecast=[])
    assert store.put.call_count == 3


@pytest.mark.parametrize("error", [ValueError, SSLError])
def test_permanent_failure(store, error):
    store.put.side_effect = error()
    with pytest.raises(error):
        store.log(stamp, forecast=[])
    assert store.put.call_count == 1


def test_conflicting_payload(store):
    store.read.return_value = pd.DataFrame(
        {"category": ["forecast"], "payload": ["[42]"]}, index=[stamp.floor("ms")]
    )
    with pytest.raises(RuntimeError, match="Conflicting"):
        store.log(stamp, forecast=[])
    assert store.put.call_count == 1


def test_cooldown_requires_completed_drift_fit():
    from weather.store import last_drift_fit

    logs = pd.DataFrame(
        {"category": ["events", "training", "training"],
         "payload": ['["retrain"]', '{"reason":"daily"}', '{"reason":"drift"}']},
        index=[stamp, stamp, stamp - pd.Timedelta(hours=1)],
    )
    assert last_drift_fit(logs.iloc[:2]) == ""
    assert last_drift_fit(logs) == "2026-12-28 07:00:00+00:00"


def test_hdfs_read_error_reconciles_missing_commit(store):
    store.put.side_effect = [OSError("Generic HdfsObjectStore error Failed to read 1690 bytes"), None]
    store.read.return_value = pd.DataFrame(columns=["category", "payload"])
    store.log(stamp, training={"reason": "daily"})
    assert store.put.call_count == 2
    assert store.read.call_count == 1


def test_permanent_os_error_not_retried(store):
    store.put.side_effect = PermissionError()
    with pytest.raises(PermissionError):
        store.log(stamp, training={})
    assert store.put.call_count == 1


def test_wrapped_query_timeout_has_one_retry(store):
    class FlightTimedOutError(Exception):
        pass

    wrapped = RuntimeError("Could not read data using Hopsworks Query Service")
    wrapped.__cause__ = FlightTimedOutError("Deadline Exceeded")
    store.fs = Mock()
    read = store.fs.get_feature_group.return_value.read
    read.side_effect = [wrapped, pd.DataFrame({"utc_ms": [0], "temperature": [11.]})]
    result = Store.read(store, "raw")
    assert result.temperature.iloc[0] == 11
    assert read.call_count == 2
    read.reset_mock()
    read.side_effect = wrapped
    with pytest.raises(RuntimeError):
        Store.read(store, "features")
    assert read.call_count == 2


def test_query_permission_error_does_not_retry(store):
    store.fs = Mock()
    read = store.fs.get_feature_group.return_value.read
    read.side_effect = PermissionError()
    with pytest.raises(PermissionError):
        Store.read(store, "ledger")
    assert read.call_count == 1
