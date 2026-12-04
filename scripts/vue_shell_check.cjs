/* tb_f06 前端整壳核验：把全部视图脚本与 app.js 拼进同一 vm  Realm
 * （模拟浏览器中多个经典 <script> 共享全局词法作用域），挂到 jsdom 的 #app，
 * 桩掉 BarkApi，登录态下逐一点击导航：总览 → 脱脂页 → 阀位页 → 鞣槽页，
 * 断言页序接线与各页关键内容真实渲染。 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const { JSDOM } = require("/tmp/vuecheck/node_modules/jsdom");
const ROOT = "/workspace";

const dom = new JSDOM(
  "<!DOCTYPE html><html><body><div id='app'></div></body></html>",
  { url: "http://127.0.0.1:13240/", pretendToBeVisual: true }
);
const window = dom.window;
global.window = window;
global.document = window.document;
global.navigator = window.navigator;
global.localStorage = window.localStorage;
for (const key of ["HTMLElement","SVGElement","Element","Node","Text","Comment","Event","CustomEvent","MutationObserver","DOMParser","getComputedStyle"]) {
  if (window[key] !== undefined) global[key] = window[key];
}
global.requestAnimationFrame = (cb) => setTimeout(() => cb(Date.now()), 0);
global.cancelAnimationFrame = (id) => clearTimeout(id);

const Vue = require("/tmp/vuecheck/node_modules/vue");
const nowIso = new Date().toISOString().replace(/\.\d+Z$/, "+00:00");
const overview = {
  task: { name: "阀位假通却开喷淋", incident_fingerprint: "己班蒸汽阀位假通却开脱脂喷淋",
    main_link: "脱脂溶剂蒸汽阀位假通禁开喷淋", path_choice: "甲", window_seconds: 120 },
  lock: { lock_key: "阀位喷淋锁", holder: null, acquired_at: "" },
  valves: [
    { valve_code: "VLV-DEG-JI-06", valve_name: "脱脂溶剂蒸汽阀", station: "脱脂工段", tank_label: "脱脂槽 D-06", shift_name: "己班",
      reported_state: "通", verified_state: "假通", connect_verified: false, fresh: false,
      receipt_code: "RCP-JI06-FAKE-01", receipted_at: "2026-12-04T01:15:00+00:00", window_delta_sec: null,
      gate_tone: "bad", spray_allowed: false, gate_reason: "脱脂溶剂蒸汽阀位假通禁开喷淋：假通", verify_note: "阀杆未到位" },
    { valve_code: "VLV-DEG-JI-07", valve_name: "备用线阀", station: "脱脂工段", tank_label: "脱脂槽 D-07", shift_name: "己班",
      reported_state: "通", verified_state: "真通", connect_verified: true, fresh: true,
      receipt_code: "RCP-JI07-TRUE-01", receipted_at: nowIso, window_delta_sec: 0.3,
      gate_tone: "good", spray_allowed: true, gate_reason: "同窗允许开喷", verify_note: "一致" },
  ],
  sprays: [],
};
window.BarkApi = {
  getToken: () => "stub-token",
  me: async () => ({ user: { id: 1, username: "tanner", display_name: "鞣制工", role: "工段长" } }),
  dashboard: async () => ({ data: { hide_lots: 3, pools: 2, sealed_recipes: 2, formal_batches: 1, passed_gauge: 1, cut_orders: 1 } }),
  meta: async () => ({ name: "制革鞣制台", domain: "其它垂类", subdomain: "制革", port: 13240, invariants: ["x"] }),
  degreaseOverview: async () => overview,
  degreaseValveDetail: async () => ({ valve: overview.valves[0], receipts: [
    { id: 1, receipt_code: "RCP-JI06-FAKE-01", reported_state: "通", verified_state: "假通", verified_true: 0,
      receipted_at: "2026-12-04T01:15:00+00:00", verifier: "夹具·阀位服务", verify_note: "反馈吸合但阀杆未到位" },
  ] }),
  degreaseValveProbe: async () => ({ item: {}, valve: overview.valves[0] }),
  vats: async () => ({ items: [ { id: 1, vat_code: "V-东-01", capacity_heads: 80, status: "鞣制中", bath_temp_c: 32, note: "主鞣槽" } ] }),
};

const viewFiles = ["dashboard.js","hides.js","pickle.js","seal.js","batches.js","gauge.js",
  "degrease.js","valve.js","vats.js","bins.js","ship.js","stubs.js","handbook.js"];
let bundle = "";
for (const f of viewFiles) bundle += fs.readFileSync(path.join(ROOT, "frontend/js/views", f), "utf8") + "\n;\n";
bundle += fs.readFileSync(path.join(ROOT, "frontend/js/app.js"), "utf8");

const sandbox = { console, setTimeout, clearTimeout, Promise, URL, Vue, BarkApi: window.BarkApi, localStorage: window.localStorage };
vm.createContext(sandbox);
try {
  vm.runInContext(bundle, sandbox, { filename: "app-bundle.js" });
} catch (e) {
  console.error("整壳脚本执行失败:", e);
  process.exit(2);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
const assert = (c, m) => { console.log(c ? "  [PASS] " + m : "  [FAIL] " + m); if (!c) failures++; };

(async () => {
  await sleep(120); // tryMe -> me -> 登录态渲染
  const navBtns = Array.from(window.document.querySelectorAll("aside.step-rail nav button"));
  const navText = navBtns.map((b) => b.textContent.replace(/\s+/g, ""));
  console.log("导航项:", navText.join(" | "));
  assert(navText.some((t) => t.includes("脱脂页")), "导航含脱脂页");
  assert(navText.some((t) => t.includes("阀位页")), "导航含阀位页");
  assert(navText.some((t) => t.includes("鞣槽页")), "导航含鞣槽页");
  const idxDeg = navText.findIndex((t) => t.includes("脱脂页"));
  const idxValve = navText.findIndex((t) => t.includes("阀位页"));
  assert(idxDeg >= 0 && idxValve >= 0 && idxDeg < idxValve, "页序：脱脂页在阀位页之前");
  assert(window.document.body.innerHTML.includes("tb_f06 收工核销"), "登录后默认总览渲染收工核销面板");

  async function clickNav(label) {
    const btn = navBtns.find((b) => b.textContent.includes(label));
    assert(!!btn, `找到导航按钮「${label}」`);
    btn.click();
    await Vue.nextTick();
    await sleep(80);
  }

  await clickNav("脱脂页");
  let html = window.document.querySelector(".content").innerHTML;
  assert(html.includes("脱脂溶剂蒸汽阀位假通禁开喷淋"), "切到脱脂页：主链路渲染");
  assert(html.includes("阀位假通却开喷淋"), "切到脱脂页：夹具名渲染");
  assert(html.includes("假通·禁喷"), "切到脱脂页：假通红禁喷");
  assert(html.includes("正式喷淋台账"), "切到脱脂页：正式喷淋台账渲染");

  await clickNav("阀位页");
  html = window.document.querySelector(".content").innerHTML;
  assert(html.includes("回执台账"), "切到阀位页：回执台账渲染");
  assert(html.includes("RCP-JI06-FAKE-01"), "切到阀位页：假通回执通读可见");

  await clickNav("鞣槽页");
  html = window.document.querySelector(".content").innerHTML;
  assert(html.includes("V-东-01"), "切到鞣槽页：现网鞣槽渲染");
  assert(html.includes("脱脂槽 D-06"), "切到鞣槽页：f06 跨页核对渲染");

  await clickNav("外设空桩");
  await sleep(50);
  html = window.document.querySelector(".content").innerHTML;
  assert(html.includes("外置浸酸 pH 计"), "外设页（空桩）仍正常渲染");

  console.log("\nVUE_SHELL_CHECK:", failures === 0 ? "PASS" : `FAIL (${failures})`);
  process.exit(failures === 0 ? 0 : 1);
})().catch((e) => { console.error("SHELL HARNESS ERROR:", e); process.exit(2); });
