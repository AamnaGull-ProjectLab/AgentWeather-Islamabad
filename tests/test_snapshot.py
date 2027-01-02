from copy import deepcopy
from io import BytesIO

import pytest
import snapshot


def test_refresh_keeps_newest_complete_run(monkeypatch):
    saved = snapshot.bundled()
    fresh = dict(saved, run_number=str(int(saved["run_number"]) + 1))
    monkeypatch.setattr(snapshot, "urlopen", lambda *a, **kw: BytesIO(snapshot.json.dumps(fresh).encode()))
    assert snapshot.newest(saved, snapshot.published()) == fresh
    assert snapshot.newest(fresh, saved, None) == fresh


def test_unavailable_remote(monkeypatch):
    def offline(*args, **kwargs):
        raise TimeoutError()
    monkeypatch.setattr(snapshot, "urlopen", offline)
    assert snapshot.published() is None


@pytest.mark.parametrize("fault", ["short", "duplicate", "wrong_hour", "nan"])
def test_reject_invalid_snapshot(fault):
    data = deepcopy(snapshot.bundled())
    rows = data["state"]["ledger"]
    if fault == "short":
        rows.pop()
    elif fault == "duplicate":
        rows[-1] = rows[0]
    elif fault == "wrong_hour":
        rows[0]["target"] = data["issued"]
    else:
        rows[0]["value"] = float("nan")
    with pytest.raises(ValueError):
        snapshot.checked(data)
