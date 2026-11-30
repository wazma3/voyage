// Mermaid 渲染脚本（本地离线，等价于 mermaid MCP 的 renderMermaid 流程）
// 用法: node render.mjs <input.mmd> <output.png> [theme] [width]
// 说明: MCP 自带 Chromium 在本机报 ICU 错误无法启动，改用系统 Chrome。
import { createRequire } from "node:module";
const require = createRequire("D:/Codes-Develop/mcp/mermaid-mcp-server/package.json");
const puppeteer = require("puppeteer");
import fs from "node:fs";

const [, , inFile, outFile, theme = "default"] = process.argv;
const mermaidPath = "D:/Codes-Develop/mcp/mermaid-mcp-server/node_modules/mermaid/dist/mermaid.min.js";

const code = fs.readFileSync(inFile, "utf-8");
const mermaidSrc = fs.readFileSync(mermaidPath, "utf-8");

const browser = await puppeteer.launch({
  headless: true,
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage();
await page.setViewport({ width: 2200, height: 1400, deviceScaleFactor: 2 });
await page.setContent(`<!DOCTYPE html><html><head><style>
  html, body { margin: 0; padding: 0; background: #ffffff !important; }
  #c { background: #ffffff !important; }
</style></head><body><div id="c"></div></body></html>`);
await page.addScriptTag({ content: mermaidSrc });
await page.evaluate((t) => window.mermaid.initialize({ startOnLoad: false, theme: t, flowchart: { htmlLabels: true, useMaxWidth: false }, sequence: { useMaxWidth: false } }), theme);
const res = await page.evaluate(async (c) => {
  const { svg } = await window.mermaid.render("d" + Date.now(), c);
  document.getElementById("c").innerHTML = svg;
  return svg;
}, code);
await new Promise((r) => setTimeout(r, 300));
const box = await page.evaluate(() => {
  const el = document.querySelector("#c svg");
  const r = el.getBoundingClientRect();
  return { w: Math.ceil(r.width) + 40, h: Math.ceil(r.height) + 40 };
});
await page.setViewport({ width: box.w, height: box.h, deviceScaleFactor: 2 });
await page.screenshot({ path: outFile, fullPage: true, omitBackground: false });
await browser.close();
console.log("OK", outFile, box.w + "x" + box.h, "svg-bytes=" + res.length);
