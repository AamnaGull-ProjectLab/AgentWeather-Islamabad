"""Choose the newest complete Islamabad forecast without exposing credentials."""
import json
import math
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
URL = "https://raw.githubusercontent.com/AamnaGull-ProjectLab/AgentWeather-Islamabad/main/latest.json"
OUTPUTS = ("temperature", "humidity", "rain", "wet", "wind", "bearing", "uv", "aqi")


def checked(data):
    int(data["run_number"])
    issued = datetime.fromisoformat(data["issued"])
    if issued.tzinfo is None:
        raise ValueError("Missing timezone")
    if not all(data.get(k) for k in ("validation", "eda", "shap", "sources")):
        raise ValueError("Missing dashboard panels")
    rows = data["state"]["ledger"]
    if len(rows) != 192:
        raise ValueError("Expected 24 hours × 8 outputs")
    for metric in OUTPUTS:
        series = [row for row in rows if row["metric"] == metric]
        if len(series) != 24:
            raise ValueError("Incomplete series")
        for lead, row in enumerate(series, 1):
            if (row["lead"] != lead or not math.isfinite(row["value"])
                    or datetime.fromisoformat(row["target"]) != issued + timedelta(hours=lead)):
                raise ValueError("Invalid forecast value or horizon")
    return data


def published():
    try:
        with urlopen(URL, timeout=6) as response:
            return checked(json.loads(response.read(2_000_000)))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, AttributeError):
        return None


def newest(*sources):
    def order(item):
        return (datetime.fromisoformat(item["issued"]), int(item["run_number"]))

    return max((item for item in sources if item), key=order, default=None)


def bundled():
    try:
        return checked(json.loads((ROOT / "latest.json").read_bytes()))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, AttributeError):
        return None
