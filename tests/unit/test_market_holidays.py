"""quant.market_holidays: the owner's list of weekdays without a trading session (month-end routine)."""
from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

from quant import market_holidays as mh
from quant.config import Config, load as load_config

REPO = Path(__file__).resolve().parents[2]
D = datetime.date.fromisoformat


def _cfg(root: Path, holidays_file: str | None = "config/holidays.json") -> Config:
    calendar = {"timezone": "Asia/Kolkata"}
    if holidays_file is not None:
        calendar["holidays_file"] = holidays_file
    return Config({"paths": {"data_dir": "data"}, "calendar": calendar}, root)


def _write(root: Path, payload) -> Path:
    path = root / "config" / "holidays.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
    return path


# ----------------------------------------------------------------------------- the file

def test_parse_accepts_entries_with_a_name_and_plain_dates():
    days = mh.parse(json.dumps({"version": 1, "holidays": [
        {"date": "2026-11-24", "name": "Guru Nanak Jayanti"}, "2026-12-25", {"date": "2026-10-02"}]}))
    assert days == {"2026-10-02": "", "2026-11-24": "Guru Nanak Jayanti", "2026-12-25": ""}
    assert list(days) == sorted(days)


def test_parse_accepts_an_entry_whose_name_is_null():
    assert mh.parse('{"holidays": [{"date": "2026-12-25", "name": null}]}') == {"2026-12-25": ""}


def test_parse_keeps_a_name_on_one_line_and_short():
    days = mh.parse(json.dumps({"holidays": [{"date": "2026-11-24", "name": "  Guru\n Nanak\tJayanti " + "x" * 200}]}))
    name = days["2026-11-24"]
    assert name.startswith("Guru Nanak Jayanti") and "\n" not in name and "\t" not in name and len(name) <= 60


@pytest.mark.parametrize("bad", [
    "not json", "[]", '{"holidays": {}}', '{"days": []}', '{"holidays": ["24-11-2026"]}',
    '{"holidays": ["2026-02-30"]}', '{"holidays": [{"name": "no date"}]}', '{"holidays": [20261124]}',
    '{"holidays": [{"date": "2026-11-24", "name": 7}]}',
], ids=["not-json", "a-list", "holidays-not-a-list", "no-holidays-key", "wrong-date-format", "impossible-date",
        "entry-without-date", "entry-is-a-number", "name-not-text"])
def test_parse_rejects_a_file_it_does_not_understand(bad):
    with pytest.raises(ValueError):
        mh.parse(bad)


def test_load_reads_the_file_named_in_the_config_relative_to_the_code_root(tmp_path):
    path = _write(tmp_path, {"holidays": [{"date": "2026-11-24", "name": "Guru Nanak Jayanti"}]})
    hol = mh.load(_cfg(tmp_path))
    assert hol.days == {"2026-11-24": "Guru Nanak Jayanti"} and hol.error == "" and Path(hol.path) == path


def test_load_accepts_an_absolute_path(tmp_path):
    path = tmp_path / "elsewhere.json"
    path.write_text('{"holidays": ["2026-12-25"]}')
    hol = mh.load(_cfg(tmp_path / "root", str(path)))
    assert hol.days == {"2026-12-25": ""} and hol.error == ""


def test_no_file_or_no_config_key_is_an_empty_list_without_an_error(tmp_path):
    for cfg in (_cfg(tmp_path), _cfg(tmp_path, None), _cfg(tmp_path, "")):
        hol = mh.load(cfg)
        assert hol.days == {} and hol.error == ""
    assert Path(mh.load(_cfg(tmp_path)).path) == tmp_path / "config" / "holidays.json"


def test_a_file_that_cannot_be_understood_gives_an_empty_list_and_says_why(tmp_path):
    _write(tmp_path, '{"holidays": ["2026-11-24", "soon"]}')
    hol = mh.load(_cfg(tmp_path))
    assert hol.days == {} and "soon" in hol.error            # one bad entry switches the whole list off


def test_load_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANT_CONFIG_PATH", str(tmp_path / "no_such_config.toml"))
    hol = mh.load()
    assert hol.days == {} and hol.error


def test_the_tracked_list_can_be_read():
    """config/holidays.json is the owner's file: whatever it lists, it must be in the format the routine reads."""
    hol = mh.load(load_config(REPO / "config" / "quant.toml"))
    assert hol.error == "" and Path(hol.path) == REPO / "config" / "holidays.json" and Path(hol.path).is_file()


# ----------------------------------------------------------------------------- the calendar rules

def test_without_a_list_every_weekday_is_a_session_and_the_month_ends_on_its_last_weekday():
    none = mh.Holidays({}, "")
    assert none.is_session_day(D("2026-11-24")) and not none.is_session_day(D("2026-11-22"))      # Tuesday, Sunday
    assert none.month_end_session(D("2026-11-24")) == D("2026-11-30")
    assert none.month_end_session(D("2026-10-05")) == D("2026-10-30")                              # 31 Oct is a Saturday
    assert none.skipped_at_month_end(D("2026-10-05")) == []


def test_a_listed_weekday_is_not_a_session():
    hol = mh.Holidays({"2026-11-24": "Guru Nanak Jayanti"}, "")
    assert not hol.is_session_day(D("2026-11-24")) and hol.is_session_day(D("2026-11-25"))
    assert hol.name_of(D("2026-11-24")) == "Guru Nanak Jayanti" and hol.name_of(D("2026-11-25")) is None
    assert hol.month_end_session(D("2026-11-24")) == D("2026-11-30")       # a holiday earlier in the month moves nothing


def test_the_month_end_session_skips_listed_holidays():
    hol = mh.Holidays({"2026-10-30": "pretend", "2026-10-29": ""}, "")
    assert hol.month_end_session(D("2026-10-05")) == D("2026-10-28")
    assert hol.skipped_at_month_end(D("2026-10-05")) == [D("2026-10-29"), D("2026-10-30")]
    assert mh.Holidays({"2026-10-30": "pretend"}, "").month_end_session(D("2026-10-31")) == D("2026-10-29")
    assert mh.Holidays({"2026-10-31": "a Saturday"}, "").skipped_at_month_end(D("2026-10-05")) == []


def test_a_list_that_closes_a_whole_month_falls_back_to_the_last_weekday():
    every_day = {datetime.date(2026, 10, d).isoformat(): "" for d in range(1, 32)}
    assert mh.Holidays(every_day, "").month_end_session(D("2026-10-05")) == D("2026-10-30")
