from datetime import datetime, timezone
from hour_guard import due


def test_backup_trigger():
    now = datetime(2027, 1, 2, 19, 22, tzinfo=timezone.utc)
    current = {"issued": "2027-01-03T00:00:00+05:00"}
    assert not due("hourly", True, current, now)
    assert due("hourly", False, current, now)
    assert due("train", True, current, now)
    assert due("hourly", True, None, now)
    assert due("hourly", True, {"issued": "2027-01-02T18:00:00+00:00"}, now)
