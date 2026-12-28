"""Mục 8.2: B1 theo dõi sao lưu, cảnh báo khi bản sao cũ quá ngưỡng mất dữ liệu hoặc lần chạy cuối lỗi."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from b1.identity.roles import Role


def ago(**kw) -> str:
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(**kw)).isoformat()


@pytest.fixture
def backup(app, tmp_path, monkeypatch):
    f = tmp_path / "backup-status.json"
    monkeypatch.setattr(app.state.settings, "backup_status_file", str(f))
    monkeypatch.setattr(app.state.settings, "backup_check_every_s", 0.0)
    bm = app.state.backup
    yield bm, f
    monkeypatch.setattr(app.state.settings, "backup_status_file", None)
    bm.tick()  # đóng cảnh báo của bài này


def write(f, **repos):
    f.write_text(json.dumps({"repos": repos}), encoding="utf-8")


def test_wal_state_read_from_database(app):
    w = app.state.backup.state()["wal"]
    assert w["enabled"] is False and w["max_age_s"] == 900  # CSDL kiểm thử không bật lưu trữ WAL: không cảnh báo
    assert app.state.backup.state()["problems"] == []


def test_fresh_backups_ok_and_api(client, app, make_user, backup):
    bm, f = backup
    fresh = {"db": {"last_ok": ago(hours=3), "label": "x-incr"}, "files": {"last_ok": ago(minutes=4)}}
    write(f, local=fresh, offsite={**fresh, "wal": {"last_ok": ago(minutes=4)}})
    st = bm.state()
    assert st["ok"] and st["repos"]["offsite"]["wal"]["age_s"] < 300
    _, it = make_user(Role.IT_ENGINEER)
    r = client.get("/v1/data/backup", headers=it)
    assert r.status_code == 200 and r.json()["ok"] is True
    _, cust = make_user(Role.CUSTOMER_OPERATOR)
    assert client.get("/v1/data/backup", headers=cust).status_code == 403


def test_stale_offsite_and_failed_run_raise_alerts(app, backup):
    bm, f = backup
    write(f, local={"db": {"last_ok": ago(hours=3)}, "files": {"last_ok": ago(minutes=2),
                                                                 "last_error": {"at": ago(minutes=1), "message": "đĩa đầy"}}},
          offsite={"db": {"last_ok": ago(hours=30)}, "files": {"last_ok": ago(minutes=20)}, "wal": {"last_ok": ago(minutes=3)}})
    st = bm.state()
    subj = {p["subject"]: p["message"] for p in st["problems"]}
    assert set(subj) == {"files:local", "db:offsite", "files:offsite"}
    assert "đĩa đầy" in subj["files:local"] and "20 phút" in subj["files:offsite"] and "30.0 giờ" in subj["db:offsite"]
    bm._last_tick = 0.0
    bm.tick()
    assert app.state.monitor.is_open(None, "BACKUP", "db:offsite") and app.state.monitor.is_open(None, "BACKUP", "files:local")
    # Sao lưu chạy lại được: cảnh báo tự đóng
    fresh = {"db": {"last_ok": ago(minutes=1)}, "files": {"last_ok": ago(minutes=1)}}
    write(f, local=fresh, offsite={**fresh, "wal": {"last_ok": ago(minutes=1)}})
    bm.tick()
    assert not app.state.monitor.is_open(None, "BACKUP", "db:offsite") and not app.state.monitor.is_open(None, "BACKUP", "files:local")


def test_missing_status_file_means_no_backup(app, backup):
    bm, f = backup
    subj = {p["subject"] for p in bm.state()["problems"]}
    assert {"db:local", "files:local", "db:offsite", "files:offsite", "wal:offsite"} <= subj


def test_wal_archiving_stale(app, backup, monkeypatch):
    bm, f = backup
    fresh = {"db": {"last_ok": ago(minutes=1)}, "files": {"last_ok": ago(minutes=1)}}
    write(f, local=fresh, offsite={**fresh, "wal": {"last_ok": ago(minutes=1)}})
    last = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=40)
    monkeypatch.setattr(bm, "wal", lambda: {"archive_mode": "on", "archive_timeout": "1min", "archived_count": 9,
                                            "last_archived_wal": "000000010000000000000009", "last_archived_time": last,
                                            "failed_count": 0, "last_failed_wal": None, "last_failed_time": None})
    st = bm.state()
    assert [p["subject"] for p in st["problems"]] == ["wal"] and "40 phút" in st["problems"][0]["message"]
    monkeypatch.setattr(bm, "wal", lambda: {"archive_mode": "on", "archive_timeout": "1min", "archived_count": 9,
                                            "last_archived_wal": "x", "last_archived_time": dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=2),
                                            "failed_count": 1, "last_failed_wal": "y",
                                            "last_failed_time": dt.datetime.now(dt.timezone.utc)})
    assert "lỗi" in bm.state()["problems"][0]["message"]


def test_failed_verify_raises_alert(app, backup):
    bm, f = backup
    fresh = {"db": {"last_ok": ago(minutes=1)}, "files": {"last_ok": ago(minutes=1)}}
    f.write_text(json.dumps({"repos": {"local": fresh, "offsite": {**fresh, "wal": {"last_ok": ago(minutes=1)}}},
                             "verify": {"at": ago(hours=1), "ok": False, "full": "20261227T011500Z-full"}}), encoding="utf-8")
    subj = {p["subject"]: p["message"] for p in bm.state()["problems"]}
    assert set(subj) == {"verify"} and "20261227T011500Z-full" in subj["verify"]
    bm._last_tick = 0.0
    bm.tick()
    assert app.state.monitor.is_open(None, "BACKUP", "verify")
    f.write_text(json.dumps({"repos": {"local": fresh, "offsite": {**fresh, "wal": {"last_ok": ago(minutes=1)}}},
                             "verify": {"at": ago(minutes=1), "ok": True}}), encoding="utf-8")
    bm.tick()
    assert not app.state.monitor.is_open(None, "BACKUP", "verify")
