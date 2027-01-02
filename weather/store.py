"""Hopsworks storage boundary. All persisted clocks are UTC epoch milliseconds."""

import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import pandas as pd
from requests.exceptions import ConnectionError, SSLError, Timeout

NAME = "islamabad_hourly"


def last_drift_fit(logs):
    """Use the latest completed drift fit, independent of daily fits or requests."""
    training = logs.loc[logs.category == "training", "payload"]
    for stamp, payload in training.sort_index(ascending=False).items():
        if json.loads(payload).get("reason") == "drift":
            return str(stamp.floor("h"))
    return ""


def transient(exc):
    if isinstance(exc, SSLError):
        return False
    return isinstance(exc, (ConnectionError, Timeout)) or (
        "HdfsObjectStore" in str(exc) and "Failed to read" in str(exc)
    )


def retry_io(operation):
    # Reads and keyed raw/feature merges only. Never retry registry creation.
    for delay in (5, 20, 0):
        try:
            return operation()
        except OSError as exc:
            if not delay or not transient(exc):
                raise
            print(f"::warning::Retrying feature storage in {delay}s", flush=True)
            time.sleep(delay)


def query_timeout(exc):
    # HSFS wraps FlightTimedOutError in a generic FeatureStoreException.
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if type(exc).__name__ == "FlightTimedOutError":
            return True
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return False


class Store:
    def __init__(self):
        import hopsworks

        if not os.getenv("HOPSWORKS_HOST", "").strip():
            os.environ.pop("HOPSWORKS_HOST", None)
        project = hopsworks.login(
            project=os.environ["HOPSWORKS_PROJECT"],
            api_key_value=os.environ["HOPSWORKS_API_KEY"],
            engine="python",
            host=os.getenv("HOPSWORKS_HOST") or None,
        )
        self.fs = project.get_feature_store()
        self.registry = project.get_model_registry()

    def group(self, name):
        keys = ["utc_ms", "category"] if name == "ledger" else ["utc_ms"]
        return self.fs.get_or_create_feature_group(
            name="isb_" + name,
            version=1,
            primary_key=keys,
            statistics_config=False,
            online_enabled=False,
        )

    def put(self, name, df):
        data = df.copy()
        data["utc_ms"] = data.index.as_unit("ms").asi8
        def write():
            self.group(name).insert(
                data.reset_index(drop=True), write_options={"wait_for_job": True}
            )

        if name == "ledger":
            write()
        else:
            retry_io(write)

    def read(self, name):
        def fetch():
            return self.fs.get_feature_group(name="isb_" + name, version=1).read()

        try:
            data = retry_io(fetch)
        except Exception as exc:
            if not query_timeout(exc):
                raise
            # A query may already have waited several minutes. Retry once only.
            print(f"::warning::Query timeout on isb_{name}. Retrying once.", flush=True)
            time.sleep(10)
            data = fetch()
        data.index = pd.to_datetime(data.pop("utc_ms"), unit="ms", utc=True)
        return data.sort_index()

    def log(self, stamp, **records):
        frame = pd.DataFrame(
            [
                dict(category=k, payload=json.dumps(v, allow_nan=False))
                for k, v in records.items()
            ],
            index=[stamp] * len(records),
        )
        # A lost response may follow a successful commit. Reconcile before
        # resending, always retaining the same (utc_ms, category) keys.
        key = pd.Timestamp(stamp).floor("ms")
        for delay in (5, 20, 0):
            try:
                self.put("ledger", frame)
                return
            except SSLError:
                raise
            except OSError as exc:
                if not transient(exc):
                    raise
                print(f"::warning::Ledger {type(exc).__name__}, checking receipt", flush=True)
                if delay:
                    time.sleep(delay)
                try:
                    saved = self.read("ledger")
                except SSLError:
                    raise
                except OSError as read_error:
                    if not transient(read_error) or not delay:
                        raise
                    continue
                rows = saved.loc[saved.index == key]
                received = dict(zip(rows.category, rows.payload))
                pending = []
                for category, payload in zip(frame.category, frame.payload):
                    if category not in received:
                        pending.append(category)
                    elif received[category] != payload:
                        raise RuntimeError("Conflicting ledger record at same key") from exc
                if not pending:
                    print("Ledger commit confirmed by read-back", flush=True)
                    return
                if not delay:
                    raise
                frame = frame.loc[frame.category.isin(pending)].copy()

    def load(self):
        entries = self.registry.get_models(NAME)
        if not entries:
            return None
        path = max(entries, key=lambda e: e.version).download()
        return joblib.load(next(Path(path).rglob("champions.pkl")))

    def promote(self, bundle):
        with TemporaryDirectory() as folder:
            joblib.dump(bundle, Path(folder) / "champions.pkl", compress=3)
            model = self.registry.python.create_model(
                name=NAME,
                metrics={k: float(v["rmse"]) for k, v in bundle.items()},
                description="Islamabad +24 h. Per-output winners, RMSE in native units.",
            )
            model.save(folder)
