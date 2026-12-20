<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# Phụ lục D. Quay lại video

← [Phụ lục C. Giới hạn của bản hiện tại](Phu-luc-C-Gioi-han.md) · [Mục lục](Home.md#mục-lục)

Video được quay tự động bằng `tools/tutorial/` trên bản sao số, nên quay lại được sau mỗi lần đổi giao diện:

```bash
# B1 trên CSDL mới, báo cáo lập nhanh
B1_DATABASE_URL=… B1_JWKS_FILE=.dev/jwks.json B1_OIDC_ISSUER=https://idp.b1.local/realms/b1 B1_RECORDS_SETTLE_S=5 \
  uvicorn --factory b1.app:create_app --port 8011
python tools/tutorial/world.py --base http://localhost:8011 &       # thế giới mô phỏng, máy chủ kịch bản :9100
curl localhost:9100/setup                                            # tài khoản, trạm RIS ảo, khối 2–4
node tools/tutorial/record.js http://localhost:8011 out/             # 6 tệp .webm + phụ đề (khoảng 20 phút)
python tools/tutorial/encode.py out/ docs/huong-dan-su-dung/video/   # .mp4 H.264, tua nhanh đoạn chờ, phụ đề .srt khớp
python tools/tutorial/frames.py out/ docs/huong-dan-su-dung/img      # ảnh minh hoạ cho tài liệu này
sh tools/tutorial/build_pdf.sh Huong-dan-su-dung-B1.pdf              # bản PDF (cần pandoc)
python tools/tutorial/build_wiki.py                                 # tách tài liệu này thành các trang docs/wiki/
```

---

← [Phụ lục C. Giới hạn của bản hiện tại](Phu-luc-C-Gioi-han.md) · [Mục lục](Home.md#mục-lục)
