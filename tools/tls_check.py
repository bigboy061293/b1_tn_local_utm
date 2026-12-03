"""Kiểm cổng TLS của B1 trước đánh giá an ninh (Mục 8.3, CT-6): chỉ nhận TLS 1.3, đòi chứng chỉ đúng CA.

    python tools/tls_check.py https://b1.example:443
    python tools/tls_check.py https://b1.example:8443 --mtls --cert kh.pem --key kh.key --wrong-cert tram.pem --wrong-key tram.key
    python tools/tls_check.py mqtts://mq.example:8883 --mtls --cert kh.pem --key kh.key
    thêm --ca ca-may-chu.pem để kiểm chứng chỉ máy chủ, --json để in kết quả máy đọc.

Mỗi dòng là một phép kiểm: nối bằng TLS 1.2 phải bị từ chối, TLS 1.3 phải được. Với --mtls: không có chứng chỉ khách hoặc
chứng chỉ của CA khác phải bị từ chối, chứng chỉ đúng phải được. Với HTTPS còn kiểm tiêu đề HSTS ở cổng không đòi
chứng chỉ khách. Mã thoát 1 khi có phép kiểm không đạt.
"""
from __future__ import annotations

import argparse
import json
import socket
import ssl
import sys
import urllib.parse


def _ctx(version: ssl.TLSVersion, ca: str | None, cert: str | None, key: str | None) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=ca) if ca else ssl.create_default_context()
    if not ca:  # chưa có CA máy chủ: vẫn đo phiên bản giao thức, ghi rõ là chưa kiểm chứng chỉ máy chủ
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    ctx.minimum_version = ctx.maximum_version = version
    if cert:
        ctx.load_cert_chain(cert, key)
    return ctx


def probe(host: str, port: int, scheme: str, version: ssl.TLSVersion, ca=None, cert=None, key=None) -> dict:
    """Bắt tay rồi gửi một yêu cầu nhỏ: HTTP GET / hoặc gói MQTT CONNECT. Trả kết quả bắt tay và phản hồi."""
    out: dict = {"handshake": False}
    try:
        with socket.create_connection((host, port), timeout=5) as raw, \
                _ctx(version, ca, cert, key).wrap_socket(raw, server_hostname=host) as s:
            out.update(handshake=True, version=s.version(), cipher=s.cipher()[0])
            if scheme == "https":
                s.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
                data = b""
                while len(data) < 65536:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                head = data.split(b"\r\n\r\n", 1)[0].decode("latin-1")
                lines = head.split("\r\n")
                out["status"] = int(lines[0].split()[1]) if lines and len(lines[0].split()) > 1 else None
                out["headers"] = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:])}
            else:  # MQTT 5 CONNECT tối giản, đọc CONNACK
                cid = b"tls-check"
                var = b"\x00\x04MQTT\x05\x02\x00\x1e\x00" + len(cid).to_bytes(2, "big") + cid
                s.sendall(b"\x10" + bytes([len(var)]) + var)
                resp = s.recv(16)
                out["connack"] = resp[3] if len(resp) >= 4 and resp[0] == 0x20 else None
    except (ssl.SSLError, OSError) as e:
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    return out


def accepted(r: dict, scheme: str) -> bool:
    """Kết nối được phục vụ: bắt tay xong và máy chủ không trả lỗi thiếu, sai chứng chỉ khách."""
    if not r["handshake"]:
        return False
    if scheme == "https":
        return r.get("status") not in (None, 400, 495, 496)  # nginx: 400 khi thiếu hoặc sai chứng chỉ khách
    return r.get("connack") == 0


def run(url: str, mtls: bool, ca=None, cert=None, key=None, wrong_cert=None, wrong_key=None) -> list[dict]:
    u = urllib.parse.urlparse(url)
    scheme, host, port = u.scheme, u.hostname, u.port or (8883 if u.scheme == "mqtts" else 443)
    if scheme not in ("https", "mqtts"):
        raise SystemExit("chỉ kiểm https:// hoặc mqtts://")
    good = (cert, key) if mtls else (None, None)
    checks = []

    def add(name, expect_ok, r):
        ok = accepted(r, scheme)
        checks.append({"check": name, "expected": "accepted" if expect_ok else "refused", "got": "accepted" if ok else "refused",
                       "pass": ok == expect_ok, "detail": {k: v for k, v in r.items() if k != "headers"}})
        return r

    add("TLS 1.2 bị từ chối", False, probe(host, port, scheme, ssl.TLSVersion.TLSv1_2, ca, *good))
    r13 = add("TLS 1.3 được nhận", True, probe(host, port, scheme, ssl.TLSVersion.TLSv1_3, ca, *good))
    if mtls:
        add("Không có chứng chỉ khách bị từ chối", False, probe(host, port, scheme, ssl.TLSVersion.TLSv1_3, ca))
        if wrong_cert:
            add("Chứng chỉ của CA khác bị từ chối", False, probe(host, port, scheme, ssl.TLSVersion.TLSv1_3, ca, wrong_cert, wrong_key))
    elif scheme == "https":
        hsts = (r13.get("headers") or {}).get("strict-transport-security", "")
        checks.append({"check": "Có HSTS", "expected": "max-age ≥ 1 năm", "got": hsts or "không có",
                       "pass": hsts.startswith("max-age=") and int(hsts.split("=")[1].split(";")[0]) >= 31536000, "detail": {}})
    if not ca:
        checks.append({"check": "Chứng chỉ máy chủ", "expected": "--ca", "got": "chưa kiểm", "pass": True, "detail": {}})
    return checks


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--mtls", action="store_true", help="cổng đòi chứng chỉ khách")
    ap.add_argument("--ca"), ap.add_argument("--cert"), ap.add_argument("--key")
    ap.add_argument("--wrong-cert"), ap.add_argument("--wrong-key")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.mtls and not a.cert:
        ap.error("--mtls cần --cert, --key")
    checks = run(a.url, a.mtls, a.ca, a.cert, a.key, a.wrong_cert, a.wrong_key)
    if a.json:
        print(json.dumps({"url": a.url, "checks": checks}, ensure_ascii=False, indent=2))
    else:
        for c in checks:
            print(f"{'ĐẠT ' if c['pass'] else 'LỖI '} {c['check']}: {c['got']}"
                  + (f" ({c['detail'].get('version')}, {c['detail'].get('cipher')})" if c["detail"].get("handshake") else ""))
    return 0 if all(c["pass"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
