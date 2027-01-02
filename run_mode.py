"""Choose the execution path before importing any optional ML packages."""

import argparse
import json
import os
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLOUD = ("HOPSWORKS_PROJECT", "HOPSWORKS_API_KEY")
ML = ("torch", "numpy", "pandas", "statsmodels", "scipy", "sklearn",
      "shap", "langgraph", "requests", "joblib")


def choose(mode, env):
    production = env.get("GITHUB_ACTIONS", "").lower() == "true"
    if mode == "demo":
        return "demo"
    if mode == "live" or production or any(env.get(k, "").strip() for k in CLOUD):
        missing = [k for k in CLOUD if not env.get(k, "").strip()]
        if missing:
            raise ValueError("Missing live configuration: " + ", ".join(missing))
        return "live"
    return "demo"


def demo(request):
    from dashboard import render

    output = ROOT / ".cache" / "demo"
    output.mkdir(parents=True, exist_ok=True)
    missing = [module for module in ML if find_spec(module) is None]
    print(f"OFFLINE DEMO ({request}) | Historical data only. No cloud writes.", flush=True)
    if missing:
        print("Saved example only. No training or new inference. Missing: " + ", ".join(missing))
        print("For full training follow 'Reproduce training' in README.md.")
        result = json.loads((ROOT / "example.json").read_bytes())
        result["mode"] = "Saved historical example"
    else:
        from replay import build
        print("Fitting historical models and running four agents.", flush=True)
        result = build(output, ROOT / "sample/islamabad.csv.gz")
    rows = result["state"]["ledger"]
    from snapshot import OUTPUTS
    if len(rows) != 192 or {(r["lead"], r["metric"]) for r in rows} != {
        (h, field) for h in range(1, 25) for field in OUTPUTS
    }:
        raise ValueError("Incomplete demo forecast")
    (output / "forecast.json").write_text(json.dumps(result, allow_nan=False), encoding="utf8")
    (output / "dashboard.html").write_text(render(result, historical=True), encoding="utf8")
    print(f'{result["mode"]} | 192 values | {output / "dashboard.html"}')


def parse_run():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="hourly",
                        choices=["hourly", "train", "bootstrap", "demo"])
    parser.add_argument("--live", action="store_true", help="Require Hopsworks credentials")
    args = parser.parse_args()
    if args.live and args.mode == "demo":
        parser.error("demo cannot be combined with --live")
    try:
        route = choose("live" if args.live else args.mode, os.environ)
    except ValueError as exc:
        parser.error(str(exc))
    if route == "demo":
        demo(args.mode)
        raise SystemExit(0)
    return args
