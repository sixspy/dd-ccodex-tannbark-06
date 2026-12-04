/* tb_f06 前端渲染核验（Node + jsdom + Vue3 全量构建）。
 * 不依赖浏览器/CDN：用 /tmp/vuecheck 下安装的 vue 与 jsdom，
 * 在同一 window  Realm 中依次 eval 各视图脚本（模拟经典 script 共享全局），
 * 用夹具同构数据桩替换 BarkApi，真实挂载 ViewDegrease / ViewValve /
 * ViewVats / ViewDashboard，断言渲染 DOM 中假通为红/禁喷、按钮禁用、
 * 回执台账与收工核销面板存在。
 * 运行：node scripts/vue_render_check.cjs
 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const { JSDOM } = require("/tmp/vuecheck/node_modules/jsdom");

const ROOT = "/workspace";
const dom = new JSDOM("<!DOCTYPE html><html><body><div id='host'></div></body></html>", {
  url: "http://127.0.0.1:13240/",
  pretendToBeVisual: true,
});
const window = dom.window;
global.window = window;
global.document = window.document;
global.navigator = window.navigator;
global.localStorage = window.localStorage;
for (const key of [
  "HTMLElement", "SVGElement", "Element", "Node", "Text", "Comment",
  "Event", "CustomEvent", "MutationObserver", "DOMParser", "XMLSerializer",
  "getComputedStyle", "requestAnimationFrame", "cancelAnimationFrame",
]) {
  if (window[key] !== undefined) global[key] = window[key];
}
global.requestAnimationFrame = (cb) => setTimeout(() => cb(Date.now()), 0);
global.cancelAnimationFrame = (id) => clearTimeout(id);

// 使用 CJS 全量构建（含模板编译器），DOM 走上面的 jsdom 全局
const Vue = require("/tmp/vuecheck/node_modules/vue");
if (!Vue || !Vue.createApp || typeof Vue.compile !== "function") {
  throw new Error("Vue 全量构建未就绪");
}

const nowIso = new Date().toISOString().replace(/\.\d+Z$/, "+00:00");
const overview = {
  task: {
    task_id: "tannbark-06",
    name: "阀位假通却开喷淋",
    incident_fingerprint: "己班蒸汽阀位假通却开脱脂喷淋",
    main_link: "脱脂溶剂蒸汽阀位假通禁开喷淋",
    path_choice: "甲",
    window_seconds: 120,
  },
  lock: { lock_key: "阀位喷淋锁", holder: null, acquired_at: "" },
  valves: [
    {
      valve_code: "VLV-DEG-JI-06", valve_name: "脱脂溶剂蒸汽阀",
      station: "脱脂工段·己班喷淋位", tank_label: "脱脂槽 D-06", shift_name: "己班",
      lock_key: "阀位喷淋锁", window_seconds: 120, receipt_code: "RCP-JI06-FAKE-01",
      reported_state: "通", reported_open: 1, verified_state: "假通",
      connect_verified: false, fresh: false, receipted_at: "2026-12-04T01:15:00+00:00",
      window_delta_sec: null, gate_tone: "bad", spray_allowed: false,
      gate_reason: "脱脂溶剂蒸汽阀位假通禁开喷淋：回执上报『通』，真通核验为『假通』",
      verify_note: "反馈触点吸合但阀杆未到位，蒸汽压力为0",
    },
    {
      valve_code: "VLV-DEG-JI-07", valve_name: "脱脂溶剂蒸汽阀（备用线）",
      station: "脱脂工段·己班喷淋位", tank_label: "脱脂槽 D-07", shift_name: "己班",
      lock_key: "阀位喷淋锁", window_seconds: 120, receipt_code: "RCP-JI07-TRUE-01",
      reported_state: "通", reported_open: 1, verified_state: "真通",
      connect_verified: true, fresh: true, receipted_at: nowIso, window_delta_sec: 0.4,
      gate_tone: "good", spray_allowed: true,
      gate_reason: "阀位真通回执与喷淋戳同窗，允许开脱脂喷淋",
      verify_note: "三方一致真通",
    },
  ],
  sprays: [],
};

const receiptsFake = [
  {
    id: 1, receipt_code: "RCP-JI06-FAKE-01", valve_code: "VLV-DEG-JI-06",
    reported_state: "通", reported_open: 1, feedback_source: "限位开关",
    verified_state: "假通", verified_true: 0,
    verify_note: "反馈触点吸合，阀杆行程未到位、蒸汽管路压力为0",
    receipted_at: "2026-12-04T01:15:00+00:00", verifier: "夹具·阀位服务", fixture_code: "TB-F06-FIXTURE-01",
  },
];

window.BarkApi = {
  degreaseOverview: async () => overview,
  degreaseValveDetail: async (code) =>
    code === "VLV-DEG-JI-06"
      ? { valve: overview.valves[0], receipts: receiptsFake }
      : { valve: overview.valves[1], receipts: [{ ...receiptsFake[0], receipt_code: "RCP-JI07-TRUE-01", verified_state: "真通", verified_true: 1 }] },
  degreaseValveProbe: async () => ({ item: receiptsFake[0], valve: overview.valves[0] }),
  degreaseOpenSpray: async (body) => ({ ok: true, item: { spray_code: body.spray_code, zone: "formal", status: "已开", receipt_code: "RCP-JI07-TRUE-01", opened_at: nowIso } }),
  dashboard: async () => ({ ok: true, data: { hide_lots: 3, pools: 2, sealed_recipes: 2, formal_batches: 1, passed_gauge: 1, cut_orders: 1 } }),
  meta: async () => ({ ok: true, name: "制革鞣制台", domain: "其它垂类", subdomain: "制革", port: 13240, invariants: ["脱脂溶剂蒸汽阀位假通禁开喷淋"] }),
  vats: async () => ({ ok: true, items: [
    { id: 1, vat_code: "V-东-01", capacity_heads: 80, status: "鞣制中", bath_temp_c: 32.0, note: "主鞣槽" },
    { id: 2, vat_code: "V-东-02", capacity_heads: 60, status: "浸泡中", bath_temp_c: 22.0, note: "浸酸槽" },
  ] }),
};

function loadView(file, name) {
  const src = fs.readFileSync(path.join(ROOT, "frontend/js/views", file), "utf8");
  const sandbox = {
    console,
    setTimeout,
    clearTimeout,
    URL,
    BarkApi: window.BarkApi,
  };
  vm.createContext(sandbox);
  vm.runInContext(`${src}\n;globalThis.__loadedView = ${name};`, sandbox, { filename: file });
  return sandbox.__loadedView;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let failures = 0;
function assert(cond, msg) {
  if (cond) {
    console.log("  [PASS]", msg);
  } else {
    failures += 1;
    console.error("  [FAIL]", msg);
  }
}

async function mount(Component, props = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const app = Vue.createApp(Component, props);
  const vm = app.mount(host);
  await Vue.nextTick();
  await sleep(60); // 等待 mounted 中的 async reload
  await Vue.nextTick();
  return { app, vm, host, html: () => host.innerHTML };
}

(async () => {
  console.log("== 脱脂页 ViewDegrease ==");
  const ViewDegrease = loadView("degrease.js", "ViewDegrease");
  const d = await mount(ViewDegrease, { canWrite: true });
  let h = d.html();
  assert(h.includes("阀位假通却开喷淋"), "脱脂页渲染夹具名");
  assert(h.includes("己班蒸汽阀位假通却开脱脂喷淋"), "脱脂页渲染事故指纹");
  assert(h.includes("脱脂溶剂蒸汽阀位假通禁开喷淋"), "脱脂页渲染主链路");
  assert(h.includes("假通·禁喷"), "假通阀闸门文案为假通·禁喷");
  assert(h.includes("真通·可喷"), "真通阀闸门文案为真通·可喷");
  // 假通行的核验标签必须是 bad 红色 class
  const fakeRow = d.host.querySelectorAll("tbody tr")[0];
  assert(!!fakeRow && fakeRow.innerHTML.includes("tag bad"), "假通核验标签绑定 tag bad（非写死 ok 绿）");
  // 默认选中第一个可喷阀 → 按钮可用；切到假通阀 → 按钮禁用
  const btn = d.host.querySelector("button.btn");
  assert(btn && btn.disabled === false, "选中真通阀时开喷按钮可用");
  d.vm.form.valve_code = "VLV-DEG-JI-06";
  await Vue.nextTick();
  assert(btn.disabled === true, "选中假通阀时开喷按钮被禁用");
  assert(d.vm.openDisabled === true, "openDisabled 计算属性对假通为 true");
  // 实际点击真通阀开喷走桩，不抛错
  d.vm.form.valve_code = "VLV-DEG-JI-07";
  d.vm.form.spray_code = "SPY-RENDER-CHECK-1";
  await d.vm.openSpray();
  await Vue.nextTick();
  assert(true, "真通阀开喷交互链路执行无异常");
  d.app.unmount();

  console.log("== 阀位页 ViewValve ==");
  const ViewValve = loadView("valve.js", "ViewValve");
  const v = await mount(ViewValve, { canWrite: true });
  h = v.html();
  assert(h.includes("回执台账"), "阀位页渲染回执台账");
  assert(h.includes("RCP-JI06-FAKE-01"), "阀位页渲染假通回执号");
  assert(h.includes("反馈触点吸合"), "阀位页逐行渲染核验说明");
  assert(h.includes("阀位喷淋锁"), "阀位页展示争用键");
  assert(v.vm.selectedCode === "VLV-DEG-JI-06", "阀位页默认起手核假通阀");
  const receiptBadge = v.host.querySelector("tbody tr .tag.bad");
  assert(!!receiptBadge && receiptBadge.textContent.includes("假通"), "回执行假通为红标");
  v.app.unmount();

  console.log("== 鞣槽页 ViewVats ==");
  const ViewVats = loadView("vats.js", "ViewVats");
  const t = await mount(ViewVats);
  h = t.html();
  assert(h.includes("V-东-01") && h.includes("主鞣槽"), "鞣槽页渲染现网鞣槽台账");
  assert(h.includes("脱脂槽 D-06") && h.includes("禁喷"), "鞣槽页跨页核对阀位闸门");
  t.app.unmount();

  console.log("== 总览页 ViewDashboard（仅收工核销） ==");
  const ViewDashboard = loadView("dashboard.js", "ViewDashboard");
  const db2 = await mount(ViewDashboard);
  h = db2.html();
  assert(h.includes("收工核销"), "总览页含 tb_f06 收工核销面板");
  assert(h.includes("假通阀(禁喷)"), "总览核销展示假通阀计数");
  assert(h.includes("主闸仍是「脱脂页」"), "总览明示主闸在脱脂页");
  db2.app.unmount();

  console.log("\nVUE_RENDER_CHECK:", failures === 0 ? "PASS" : `FAIL (${failures})`);
  process.exit(failures === 0 ? 0 : 1);
})().catch((e) => {
  console.error("HARNESS ERROR:", e);
  process.exit(2);
});
