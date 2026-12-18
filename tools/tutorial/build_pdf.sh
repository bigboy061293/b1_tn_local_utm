#!/bin/sh
# Dựng PDF của docs/huong-dan-su-dung/README.md (cần pandoc và Playwright cho Node).
#   sh tools/tutorial/build_pdf.sh <tệp pdf ra>
set -e
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=$(realpath -m "${1:-huong-dan-su-dung-B1.pdf}")
TMP=$(mktemp -d)
cd "$ROOT/docs/huong-dan-su-dung"
pandoc README.md -f markdown-yaml_metadata_block -t html5 --standalone --embed-resources \
  --css "$ROOT/tools/tutorial/pdf.css" --metadata title="Hướng dẫn sử dụng B1" -o "$TMP/hd.html"
node "$ROOT/tools/tutorial/pdf.js" "$TMP/hd.html" "$OUT"
rm -rf "$TMP"
echo "$OUT"
