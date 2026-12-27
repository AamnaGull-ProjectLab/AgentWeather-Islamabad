"""Hopsworks storage boundary. All persisted clocks are UTC epoch milliseconds."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import pandas as pd

NAME = "islamabad_hourly"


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
        self.group(name).insert(
            data.reset_index(drop=True), write_options={"wait_for_job": True}
        )

    def read(self, name):
        data = self.fs.get_feature_group(name="isb_" + name, version=1).read()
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
        self.put("ledger", frame)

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
