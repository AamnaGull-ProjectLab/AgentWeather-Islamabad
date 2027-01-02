import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from run_mode import ROOT, choose


@pytest.mark.parametrize("mode", ["hourly", "bootstrap", "train"])
def test_local_auto_and_production(mode):
    assert choose(mode, {}) == "demo"
    assert choose(mode, {"OPENWEATHER_KEY": "test"}) == "demo"
    live = {"HOPSWORKS_PROJECT": "test", "HOPSWORKS_API_KEY": "test"}
    assert choose(mode, live) == "live"
    assert choose(mode, dict(live, GITHUB_ACTIONS="true")) == "live"
    with pytest.raises(ValueError, match="HOPSWORKS_API_KEY"):
        choose(mode, {"GITHUB_ACTIONS": "true"})
    with pytest.raises(ValueError, match="HOPSWORKS_PROJECT"):
        choose(mode, {"HOPSWORKS_API_KEY": "test"})


def test_explicit_demo():
    assert choose("demo", {"GITHUB_ACTIONS": "true"}) == "demo"


def test_clean_clone_without_site_packages(tmp_path):
    for name in ("pipeline.py", "dashboard.py", "run_mode.py", "snapshot.py", "example.json"):
        shutil.copy(ROOT / name, tmp_path)
    shutil.copytree(ROOT / "ui", tmp_path / "ui")
    (tmp_path / "weather").mkdir()
    shutil.copy(ROOT / "weather/agents.py", tmp_path / "weather")
    live = tmp_path / "latest.json"
    live.write_bytes(b"live file must remain untouched")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("HOPSWORKS_", "GITHUB_", "PYTHON"))}
    command = [sys.executable, "-S", "pipeline.py", "hourly"]
    preview = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, check=True)
    assert b"Saved example only" in preview.stdout
    folder = tmp_path / ".cache/demo"
    result = json.loads((folder / "forecast.json").read_bytes())
    assert len(result["state"]["ledger"]) == 192
    assert '"replay": true' in (folder / "dashboard.html").read_text(encoding="utf8")
    for args, cfg in [(command + ["--live"], env),
                      (command, dict(env, GITHUB_ACTIONS="true"))]:
        process = subprocess.run(args, cwd=tmp_path, env=cfg, capture_output=True)
        assert process.returncode != 0
        assert b"Missing live configuration" in process.stderr
    assert live.read_bytes() == b"live file must remain untouched"
