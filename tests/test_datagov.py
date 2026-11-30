"""F-11: danh mục 3 nhóm, thời hạn lưu (chỉ xoá telemetry khi đã có gói niêm phong), làm mờ, trích xuất có mục đích."""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import zipfile

from sqlalchemy import text

from b1.datagov.redact import Redactor
from b1.identity.roles import Role
from tests.test_records import fly_and_land


def _zip(content: bytes) -> tuple[zipfile.ZipFile, dict]:
    z = zipfile.ZipFile(io.BytesIO(content))
    return z, json.loads(z.read("manifest.json"))


def test_redactor_aliases_consistently_and_drops():
    r = Redactor(b"k" * 32, "lan-1")
    out = r({"actor_label": "nguyen.a", "actor_roles": ["auditor"], "source_ip": "1.2.3.4", "generated_by": "system:b1",
             "items": [{"issued_by_label": "nguyen.a"}, {"subject": "UAS-1"}], "signer": {"subject": "nguyen.a"}})
    assert out["actor_label"] == out["items"][0]["issued_by_label"] == out["signer"]["subject"]
    assert out["actor_label"].startswith("ẩn-") and "source_ip" not in out and out["generated_by"] == "system:b1"
    assert out["items"][1]["subject"] == "UAS-1" and out["actor_roles"] == ["auditor"]
    assert Redactor(b"k" * 32, "lan-2").alias("nguyen.a") != out["actor_label"]


def test_export_profiles_purpose_and_audit(client, app, flying, make_user):
    f = flying()
    fly_and_land(client, app, f, n=5)
    _, dso = make_user(Role.DUTY_SAFETY_OFFICER)
    rec = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "thử trích xuất"}).json()
    _, aud = make_user(Role.AUDITOR)
    _, reg = make_user(Role.REGULATOR)
    url = f"/v1/records/{rec['id']}/export"
    # Mục đích bắt buộc, phải trong danh mục
    assert client.get(url, headers=reg).status_code == 422
    assert client.get(url + "?purpose=tò-mò", headers=reg).status_code == 422
    # Không có quyền đọc dữ liệu cá nhân: auto → làm mờ; đòi bản đầy đủ → 403; tải gói gốc → 403
    r = client.get(url + "?purpose=authority_request", headers=reg)
    assert r.status_code == 200 and r.headers["x-export-profile"] == "redacted"
    assert hashlib.sha256(r.content).hexdigest() == r.headers["x-export-sha256"]
    claims = app.state.signer.verify(r.headers["x-export-signature"])
    assert claims["sha256"] == r.headers["x-export-sha256"] and claims["record_sha256"] == rec["sha256"]
    z, man = _zip(r.content)
    assert man["format"] == "b1.flight-record-export/0.1" and man["profile"] == "redacted" and man["purpose"] == "authority_request"
    assert man["derived_from"]["sha256"] == rec["sha256"] and man["redaction"]["fields"] > 0
    for e in man["files"]:
        assert hashlib.sha256(z.read(e["path"])).hexdigest() == e["sha256"], e["path"]
    audit = json.loads(z.read("audit.json"))
    people = [a["actor_label"] for a in audit if not a["actor_label"].startswith("system")]
    assert people and all(x.startswith("ẩn-") for x in people) and all("source_ip" not in a for a in audit)
    assert z.read("telemetry.csv") == zipfile.ZipFile(io.BytesIO(app.state.records.blob(rec["id"])[1])).read("telemetry.csv")
    assert z.read("summary.pdf").startswith(b"%PDF")
    assert client.get(url + "?purpose=audit&profile=full", headers=reg).status_code == 403
    assert client.get(f"/v1/records/{rec['id']}/download?purpose=audit", headers=reg).status_code == 403
    # Kiểm toán: auto → đầy đủ, tệp trùng mã băm gói gốc
    r = client.get(url + "?purpose=audit", headers=aud)
    z, man = _zip(r.content)
    assert man["profile"] == "full" and man["redaction"] is None and all(e["same_as_source"] for e in man["files"])
    assert client.get(f"/v1/records/{rec['id']}/download", headers=aud).status_code == 422
    # Nhật ký: mọi lần trích xuất kèm mục đích, kể cả bị từ chối
    log = client.get(f"/v1/audit?target_id={rec['id']}", headers=aud).json()["items"]
    ex = [x for x in log if x["action"] == "records.flight_record.export"]
    assert {(x["outcome"], x["detail"]["profile"]) for x in ex} >= {("ok", "redacted"), ("ok", "full"), ("denied", "full")}
    assert all(x["detail"]["purpose"] for x in ex)


def test_retention_keeps_unsealed_telemetry_and_evidence(client, app, flying, make_user, monkeypatch):
    sealed, unsealed = flying(), flying()
    fly_and_land(client, app, sealed, n=3)
    fly_and_land(client, app, unsealed, n=3)
    _, dso = make_user(Role.DUTY_SAFETY_OFFICER)
    rec = client.post(f"/v1/flights/{sealed['fid']}/records", headers=dso, json={"reason": "trước khi xoá"}).json()
    _, it = make_user(Role.IT_ENGINEER)
    _, it_nomfa = make_user(Role.IT_ENGINEER, mfa=False)
    _, aud = make_user(Role.AUDITOR)
    cat = client.get("/v1/data/catalog", headers=aud).json()
    assert {c["key"] for c in cat["classes"]} == {"personal", "technical", "security"} and cat["audit_min_days"] >= 1825
    # Chưa chốt hạn: không xoá gì
    out = client.post("/v1/data/retention/run", headers=it, json={"dry_run": False}).json()
    assert out["purged"] == {} and set(out["skipped_classes"]) == {"technical", "security"}
    assert client.post("/v1/data/retention/run", headers=it_nomfa, json={"dry_run": True}).status_code == 403
    assert client.post("/v1/data/retention/run", headers=aud, json={"dry_run": True}).status_code == 403
    # Lùi giờ ghi của cả hai chuyến về 400 ngày trước, đặt hạn kỹ thuật 365 ngày
    old = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=400)
    with app.state.engine.begin() as c:
        c.execute(text("UPDATE telemetry.sample SET t_ingest = :t WHERE flight_id IN (:a, :b)"),
                  {"t": old, "a": sealed["fid"], "b": unsealed["fid"]})
    monkeypatch.setattr(app.state.settings, "retention_days_technical", 365)
    dry = client.post("/v1/data/retention/run", headers=it, json={"dry_run": True}).json()
    assert dry["purged"] == {} and dry["due"]["telemetry.sample"] >= 10
    out = client.post("/v1/data/retention/run", headers=it, json={"dry_run": False}).json()
    assert out["purged"]["telemetry.sample"] >= 5 and out["purged"]["flights_kept"] >= 1
    assert app.state.telemetry.samples(sealed["fid"]) == []
    assert len(app.state.telemetry.samples(unsealed["fid"])) == 5  # chưa có gói: giữ
    # Gói vẫn kiểm được, vẫn phát lại được từ gói
    assert client.get(f"/v1/records/{rec['id']}/verify", headers=aud).json()["ok"]
    assert client.get(f"/v1/records/{rec['id']}/replay", headers=aud).json()["n"] > 0
    st = client.get("/v1/data/retention", headers=aud).json()
    assert next(x for x in st["stores"] if x["store"] == "audit.audit_log")["earliest_delete"]
    log = client.get("/v1/audit?target_id=retention", headers=aud).json()["items"]
    assert any(x["action"] == "datagov.retention.run" and x["detail"]["dry_run"] is False and x["detail"]["purged"] for x in log)
