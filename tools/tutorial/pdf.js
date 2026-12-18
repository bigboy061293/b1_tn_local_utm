// In tài liệu HTML (pandoc) ra PDF A4 bằng Chromium, có số trang ở chân trang.
//   node tools/tutorial/pdf.js <tệp html> <tệp pdf>
const { chromium } = require("playwright");
const path = require("path");
(async () => {
  const [src, out] = process.argv.slice(2);
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto(`file://${path.resolve(src)}`, { waitUntil: "load" });
  await p.pdf({ path: out, format: "A4", printBackground: true, displayHeaderFooter: true,
    headerTemplate: "<span></span>",
    footerTemplate: `<div style="font-family:DejaVu Sans,sans-serif;font-size:7pt;color:#667;width:100%;padding:0 14mm;display:flex;justify-content:space-between">
      <span>Hướng dẫn sử dụng B1 · v1.0</span><span><span class="pageNumber"></span>/<span class="totalPages"></span></span></div>`,
    margin: { top: "14mm", bottom: "16mm", left: "0", right: "0" } });
  await b.close();
})();
