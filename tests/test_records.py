"""F-10, AT-11 (phần gói): gói hồ sơ chuyến bay niêm phong SHA-256, đủ định dạng, không sửa được."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import pathlib
import uuid
import xml.etree.ElementTree as ET
import zipfile

import pytest
from sqlalchemy import text

from b1.identity.roles import Role
from tests.test_stop_ladder import now, tel

FILES = {"manifest.json", "flight.json", "telemetry.csv", "telemetry.parquet", "track.geojson", "track.kml", "events.json",
         "surveillance.json", "audit.json", "summary.pdf"}


@pytest.fixture
def dso(make_user):
    return make_user(Role.DUTY_SAFETY_OFFICER)[1]


def fly_and_land(client, app, f, n=20):
    """n mẫu đang bay 5 Hz, rồi hai mẫu tắt động cơ cách nhau 10,2 giây (B1 coi là đã hạ cánh). Trả số mẫu."""
    t0 = now() - dt.timedelta(seconds=n * 0.2 + 12)
    for i in range(n):
        tel(client, f, km=2.0 + i * 0.01, t=t0 + dt.timedelta(milliseconds=200 * i))
    ground = {"armed": False, "altitude": {"value": 0.0, "reference": "AGL"}, "velocity": {"groundSpeed": 0, "verticalSpeed": 0, "track": 0}}
    tel(client, f, km=2.2, t=t0 + dt.timedelta(milliseconds=200 * n), **ground)
    tel(client, f, km=2.2, t=t0 + dt.timedelta(milliseconds=200 * n + 10_200), **ground)
    assert app.state.operations.flight(f["fid"])["state"] == "landed"
    return n + 2


def test_pack_contents_hash_and_formats(client, app, flying, dso, make_user):
    f = flying()
    n = fly_and_land(client, app, f)
    r = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "thử gói"})
    assert r.status_code == 201, r.text
    rec = r.json()
    assert rec["version"] == 1 and rec["sample_count"] == n and len(rec["sha256"]) == 64
    assert {x["path"] for x in rec["files"]} == FILES - {"manifest.json"}
    _, aud = make_user(Role.AUDITOR)
    d = client.get(f"/v1/records/{rec['id']}/download?purpose=audit", headers=aud)
    assert d.status_code == 200 and d.headers["content-type"] == "application/zip"
    assert hashlib.sha256(d.content).hexdigest() == rec["sha256"] == d.headers["x-record-sha256"]
    z = zipfile.ZipFile(io.BytesIO(d.content))
    assert set(z.namelist()) == FILES
    man = json.loads(z.read("manifest.json"))
    assert man["format"] == "b1.flight-record/0.1" and man["record_id"] == rec["id"] and len(man["limitations"]) >= 3
    for e in man["files"]:
        assert hashlib.sha256(z.read(e["path"])).hexdigest() == e["sha256"], e["path"]
        assert e["class"] in ("personal", "technical", "security")
    rows = list(csv.DictReader(io.StringIO(z.read("telemetry.csv").decode())))
    assert len(rows) == n and rows[0]["t_source"].endswith("Z") and rows[0]["t_receive"] and rows[0]["t_ingest"]
    import pyarrow.parquet as pq
    t = pq.read_table(io.BytesIO(z.read("telemetry.parquet")))
    assert t.num_rows == n and str(t.schema.field("t_source").type) == "timestamp[ms, tz=UTC]"
    gj = json.loads(z.read("track.geojson"))
    line = next(x for x in gj["features"] if x["properties"]["kind"] == "track")
    assert line["geometry"]["type"] == "LineString" and len(line["geometry"]["coordinates"]) == n
    kml = ET.fromstring(z.read("track.kml"))
    assert kml.tag.endswith("kml")
    assert z.read("summary.pdf").startswith(b"%PDF")
    fl = json.loads(z.read("flight.json"))
    assert fl["flight"]["id"] == str(f["fid"]) and fl["clearance"]["sha256"]
    audit = json.loads(z.read("audit.json"))
    assert any(a["action"] == "flight.clear_takeoff" for a in audit)
    # Kiểm niêm phong
    v = client.get(f"/v1/records/{rec['id']}/verify", headers=aud).json()
    assert v["ok"] and v["sha256_ok"] and v["signature_ok"] and all(x["ok"] for x in v["files"])
    # Tải về có nhật ký
    log = client.get(f"/v1/audit?target_id={rec['id']}", headers=aud).json()["items"]
    assert {"records.flight_record.create", "records.flight_record.download"} <= {x["action"] for x in log}


def test_versions_permissions_and_immutability(client, app, flying, dso, make_user):
    f = flying()
    fly_and_land(client, app, f, n=5)
    a = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "lần 1"}).json()
    b = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "có mẫu gửi bù"}).json()
    assert (a["version"], b["version"]) == (1, 2)
    _, aud = make_user(Role.AUDITOR)
    assert [x["version"] for x in client.get(f"/v1/flights/{f['fid']}/records", headers=aud).json()["items"]] == [1, 2]
    assert client.post(f"/v1/flights/{f['fid']}/records", headers=aud, json={"reason": "không được"}).status_code == 403
    assert client.get(f"/v1/flights/{f['fid']}/records", headers=f["tel"]).status_code == 403
    assert client.post(f"/v1/flights/{uuid.uuid4()}/records", headers=dso, json={"reason": "không có"}).status_code == 404
    with app.state.engine.begin() as c, pytest.raises(Exception, match="không sửa được"):
        c.execute(text("UPDATE records.flight_record SET reason = 'sửa' WHERE id = :i"), {"i": a["id"]})


def test_tampered_store_is_detected(client, app, flying, dso, make_user):
    f = flying()
    fly_and_land(client, app, f, n=3)
    rec = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "thử sửa kho"}).json()
    key = tamper_store(app, rec["id"])
    _, aud = make_user(Role.AUDITOR)
    v = client.get(f"/v1/records/{rec['id']}/verify", headers=aud).json()
    assert v["ok"] is False and v["sha256_ok"] is False
    assert client.get(f"/v1/records/{rec['id']}/download?purpose=audit", headers=aud).status_code == 409
    with pytest.raises(FileExistsError):  # kho ghi một lần
        app.state.records.store.put(key, b"y")


def tamper_store(app, record_id: str) -> str:
    """Kẻ có quyền trên kho sửa gói hồ sơ, theo từng loại kho (B1_RECORDS_STORE). Trả về khoá của gói."""
    store = app.state.records.store
    with app.state.engine.connect() as c:
        key = c.execute(text("SELECT storage_key FROM records.flight_record WHERE id = :i"), {"i": record_id}).scalar()
    if store.name == "file":
        p = pathlib.Path(app.state.settings.records_dir) / key
        os.chmod(p, 0o644)
        p.write_bytes(p.read_bytes() + b"x")
    elif store.name == "pg":
        with app.state.engine.begin() as c:
            c.exec_driver_sql("ALTER TABLE records.object_blob DISABLE TRIGGER object_blob_append_only")
            c.execute(text("UPDATE records.object_blob SET data = data || 'x'::bytea WHERE key = :k"), {"k": key})
            c.exec_driver_sql("ALTER TABLE records.object_blob ENABLE TRIGGER object_blob_append_only")
    else:
        raise AssertionError(f"chưa có cách sửa kho {store.name}")
    return key


def test_auto_record_after_landing(client, app, flying, monkeypatch):
    f = flying()
    fly_and_land(client, app, f, n=3)
    monkeypatch.setattr(app.state.settings, "records_settle_s", 0.0)
    app.state.records._last_tick = 0.0
    app.state.records.tick()
    items = app.state.records.list(f["fid"])
    assert len(items) == 1 and items[0]["created_by_label"] == "system:b1" and items[0]["reason"] == "tự lập sau hạ cánh"
    app.state.records._last_tick = 0.0
    app.state.records.tick()  # không lập trùng
    assert len(app.state.records.list(f["fid"])) == 1


def test_replay_from_sealed_pack_at_10hz(client, app, flying, dso, make_user):
    f = flying()
    _, aud = make_user(Role.AUDITOR)
    assert client.get(f"/v1/flights/{f['fid']}/replay", headers=aud).status_code == 404
    n = fly_and_land(client, app, f, n=25)
    stop = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "HOLD", "reason": "thử phát lại", "flight_id": str(f["fid"])})
    assert stop.status_code in (201, 409), stop.text
    rec = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "phát lại"}).json()
    r = client.get(f"/v1/records/{rec['id']}/replay", headers={**aud, "Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    d = r.json()
    assert d["record_id"] == rec["id"] and d["sha256"] == rec["sha256"] and d["samples"] == n and d["rate_hz"] == 10
    # 25 mẫu 5 Hz (4,8 s) + mẫu chạm đất ở 5,0 s + mẫu cuối ở 15,2 s → 153 khung 10 Hz
    assert d["duration_s"] == pytest.approx(15.2, abs=0.01) and d["n"] == 153
    assert all(len(v) == d["n"] for v in d["series"].values())
    assert d["series"]["gap"][10] == 0 and d["series"]["gap"][100] == 1  # khoảng 10,2 giây không có mẫu
    assert d["series"]["armed"][0] == 1 and d["series"]["armed"][-1] == 0
    assert d["dict"]["mode"] and d["open_ms"] >= 0 and d["limitations"]
    assert d["series"]["lat"][0] is not None and d["series"]["track"][0] is not None
    # Phát lại theo chuyến dùng phiên bản mới nhất
    assert client.get(f"/v1/flights/{f['fid']}/replay", headers=aud).json()["record_id"] == rec["id"]
    assert any(x["flight_id"] == str(f["fid"]) for x in client.get("/v1/records?limit=500", headers=aud).json()["items"])
    assert client.get(f"/v1/records/{rec['id']}/replay", headers=f["tel"]).status_code == 403


@pytest.mark.parametrize("kind", ["file", "pg"])
def test_record_store_contract(app, tmp_path, kind):
    """Mọi kho gói hồ sơ cùng một hợp đồng (AT-13): ghi một lần, không ghi đè, khoá chưa có thì FileNotFoundError."""
    from b1.records import storage

    st = storage.make(kind, str(tmp_path / "kho"), app.state.engine)
    key = f"at13/{uuid.uuid4()}.zip"
    assert not st.exists(key)
    with pytest.raises(FileNotFoundError):
        st.get(key)
    st.put(key, b"\x00goi\xff")
    assert st.exists(key) and st.get(key) == b"\x00goi\xff"
    with pytest.raises(FileExistsError):
        st.put(key, b"khac")
    assert st.get(key) == b"\x00goi\xff"
    if kind == "pg":
        for stmt in ("UPDATE records.object_blob SET data = 'x'", "DELETE FROM records.object_blob", "TRUNCATE records.object_blob"):
            with pytest.raises(Exception, match="chỉ được ghi thêm"):
                with app.state.engine.begin() as c:
                    c.exec_driver_sql(stmt)
