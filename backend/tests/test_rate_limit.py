from app.rate_limit import consume_daily


def test_consume_daily_enforces_cap_and_resets_on_new_day(tmp_path):
    path = tmp_path / "usage.json"

    assert consume_daily(path, "detect_regions", 2, today="2026-12-19") == (True, 1)
    assert consume_daily(path, "detect_regions", 2, today="2026-12-19") == (True, 2)
    assert consume_daily(path, "detect_regions", 2, today="2026-12-19") == (False, 2)
    assert consume_daily(path, "detect_regions", 2, today="2026-12-20") == (True, 1)

    assert path.is_file()


def test_consume_daily_treats_corrupt_file_as_empty(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("not json", encoding="utf-8")

    assert consume_daily(path, "detect_regions", 1, today="2026-12-19") == (True, 1)


def test_cap_zero_blocks_everything(tmp_path):
    path = tmp_path / "usage.json"

    assert consume_daily(path, "detect_regions", 0, today="2026-12-19") == (False, 0)
    assert not path.exists()
