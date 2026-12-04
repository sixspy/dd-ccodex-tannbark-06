# 鞣槽交接簿 · 第二联（tannbark-06）

- 编号：**tannbark-06**
- 主链路：**脱脂溶剂蒸汽阀位假通禁开喷淋**
- 事故指纹（交接簿念词）：**「己班蒸汽阀位假通却开脱脂喷淋」**
- 唯一认可夹具：**「阀位假通却开喷淋」**（`fixtures/tb_f06_valve_spray.json`，夹具号 `TB-F06-FIXTURE-01`，事故阀 `VLV-DEG-JI-06`）
- 对读要求已执行：事故指纹与夹具在同一工作窗内逐字对读（见 `tests/tb_f06_valve_spray.py::test_f06_fixture_name_and_fingerprint_read_together`），未以邻题夹具代过，未只改脱脂页角标。
- 工号口令（`tanner/bark-demo`、`viewer/bark-demo`）与现网库卷 `data/tannbark.db` **按现网不动**：全部测试/脚本使用临时库；收尾核验原库仍为 18 张原表、mtime/size 未变。

---

## 一、取舍段（落库正确性口径，择一写死，不混用）

**本案择甲路径，全链路只走甲；乙路径（影子喷淋匣 + 正式栏升正 + 服务端原子迁入）不启用、不建表、不设接口。**

甲路径落点（可断言的落库边界）：

1. `backend/spray_control_flow.py::open_spray` 先取争用锁，随后在**同一数据库事务**内执行
   `BEGIN IMMEDIATE` → `degrease_valve_flow.verify_true_connect(...)`（阀位真通核验 + 回执/喷淋戳同窗 ≤120s）
   → `INSERT INTO spray_records (... zone='formal' ...)` → 审计同连接提交。
2. 任一闸口失败（假通 / 超窗 / 单号冲突）均 `conn.rollback()` 后抛出：
   - `policy.RuleError` → HTTP 400（文案逐字含主链路「…假通禁开喷淋」）；
   - 事务回滚保证**正式喷淋区 `spray_records` 不增行**——由
     `test_f06_jia_false_connect_must_not_add_formal_spray_row`（服务层断言行数前后均为 0、事故单号无行、锁残行为空）
     与 `test_f06_jia_false_connect_via_http_returns_400_and_no_row`（HTTP 400 + 台账无事故行）双重钉死。
3. 取舍本身有回归锁：`test_f06_choice_locked_to_path_jia_no_shadow_box` 断言 `PATH_CHOICE == "甲"`、
   存在 `spray_records`、不存在 `spray_shadow_box`/`shadow_spray` 表。

> 联改两端闸口（题面强制）：**脱脂阀位服务** `backend/degrease_valve_flow.py` 负责阀台账、
> 回执台账（上报 `reported_*` 与核验 `verified_*` 分列，「假通」=上报『通』而 `verified_true=0`）、
> 同窗核验与页面读模型；**喷淋控制服务** `backend/spray_control_flow.py` 消费真通回执并在甲事务内写正式行。
> 两端缺一不可：阀位端不给真通回执，喷淋端事务即回滚。

## 二、争用段（另起；争用键「阀位喷淋锁」）

- 争用键常量：`policy.VALVE_SPRAY_LOCK_KEY = "阀位喷淋锁"`；锁表 `named_locks(lock_key TEXT PRIMARY KEY, holder, acquired_at)`。
- 锁服务扩展于既有 `backend/mutex.py`（锁争用服务）：`acquire_named / release_named / get_named_lock / list_named_locks`，
  争用异常 `mutex.LockBusyError` → app 异常处理器映射 **HTTP 409**。
- 关键实现口径：认领语句**快速失败**（认领瞬间临时 `PRAGMA busy_timeout=0`，结束恢复）。
  并发认领者要么撞 `lock_key` 主键（`IntegrityError`），要么在持有者临界区写锁上立即 `OperationalError`，
  二者统一转 `LockBusyError`。若在此等待 busy_timeout，排队者会拖到持有者 `finally` 删行释放之后才拿到写锁，
  主键冲突不再触发，退化为「排队双成」——该缺陷在红→绿调试中被并发测试实测捕获并修复（见第四节）。
- **三面假绿分治，禁止单点救齐三红**，三个红面各有专属测试与修复落点：

| 面 | 红测文件 | 钉住的抄录串 | 修复落点 | 绿证据 |
|---|---|---|---|---|
| 落库边界（甲） | `tests/tb_f06_valve_spray.py`（8 测） | 甲侧「假通仍增正式喷淋行」 | `degrease_valve_flow` + `spray_control_flow` 同事务闸口 | 8/8 PASSED |
| 页面幻影（乙面） | `tests/tb_f06_mirage_spray.py`（14 测，含 6 个 node 语法参数） | 乙侧「脱脂页把假通刷成可喷假绿」 | 读模型闸门字段 + `degrease.js`/`valve.js` 服务端绑定 + 壳接线 | 14/14 PASSED |
| 争用 | `tests/tb_f06_race_valve.py`（5 测） | 争用「阀位喷淋锁双成」 | `mutex.acquire_named` 原子快失败锁 + 双请求脚本 | 5/5 PASSED，连跑 10 轮组合套件 0 失败 |

## 三、TDD 顺序留痕（pytest 先红，见红后才动源码）

1. 先建夹具 `fixtures/tb_f06_valve_spray.json`、支撑 `tests/tb_f06_support.py`、`tests/conftest.py`
   与三个规定测试文件、根目录并发脚本 `race_tb_f06_valve.py`；`pytest.ini` 增补 `python_files` 以收录 `tb_f06_*.py` 并注册 marker。
2. 红证（日志存 `docs/tb_f06/red-*.log`）：
   - `pytest tests/tb_f06_valve_spray.py` → collection error：`ImportError: cannot import name 'spray_control_flow'`（exit 2）；
   - `pytest tests/tb_f06_mirage_spray.py` → **8 failed, 4 passed, 2 errors**（`degrease.js/valve.js/vats.js` 缺失、`/api/degrease/overview` 404 致夹具建库失败）；
   - `pytest tests/tb_f06_race_valve.py` → collection error：缺 `spray_control_flow`（exit 2）；
   - `python race_tb_f06_valve.py` → `ImportError: cannot import name 'degrease_valve_flow'`（exit 1，`red-race-script.log`）。
3. **见红之后**才新增/修改服务与页面（顺序：`policy.py` 口径常量 → `store.py` 表结构/统计/busy_timeout →
   `mutex.py` 命名锁 → `degrease_valve_flow.py` → `spray_control_flow.py` → `app.py` 路由/409/线程专属连接 →
   `api.js` → 三个新页 + `dashboard.js` 核销面板 + `index.html`/`app.js`/CSS）。
4. 绿后调试中实测并修掉四处真实缺陷（非改测试迁就）：
   - 甲读模型 `gate_reason` 用词「禁开脱脂喷淋」打断了主链路连续子串「禁开喷淋」→ 改为逐字嵌入 `policy.F06_MAIN_LINK`；
   - 并发突发在 `busy_timeout=5000` 下出现排队双成 → 锁认领改**快速失败**（认领瞬间 `busy_timeout=0`，唯一键冲突/写锁忙统一转 `LockBusyError`）；测试侧在**锁认领入口**加 `Barrier(2)`（仅同步线程，真实主键/写锁裁决仍走生产代码），并把同单号双请求改为同一协调助手；组合 f06 套件连跑 10 轮全绿、race 单文件连跑 5 次全绿；
   - Node+jsdom+Vue3 真实挂载核验（`scripts/vue_render_check.cjs`、`scripts/vue_shell_check.cjs`，
     依赖装在 `/tmp/vuecheck`，不入仓库）捕获 `valve.js` 模板引用 `receipts` 未在实例上定义的真 bug
     （数据在 `detail.receipts`）→ 增 `computed receipts()`，修复后组件级 24 项、整壳 17 项 DOM 断言全 PASS；
   - 用**系统 Python**（`/usr/bin/python3`，直接 `python3 race_tb_f06_valve.py`）跑 HTTP 脚本时首轮出现一次双 200：
     定位到线程专属连接 `conn()` 对每个新工作线程都跑一遍 `bootstrap()`（executescript 建表 DDL），
     两个冷请求线程并发 DDL 造成入口串行；改为**建表/种子只在 startup 执行一次**，`conn()` 只开连接。
     同时把脚本争用段硬化为「屏障突发逐轮分类（锁仲裁 / 调度错位）+ 凑满 3 轮真实 1成1败409 +
     确定性持锁 HTTP 409 严格裁决 + 正式行与成功数对账」。硬化后 venv 连跑 3 次、系统 Python 连跑 6 次均
     `RACE_TB_F06_VALVE: PASS`，每轮锁仲裁 3 组、调度错位 0、对账一致、锁无残留。

## 四、五页通读与核对记录（页序：脱脂页起手 → 阀位页 → 鞣槽页 → 外设页 → 总览页）

改前已逐文件通读既有同名/同构文件：锁争用服务 `backend/mutex.py`、策略闸服务 `backend/policy.py`、
与页面同构的 `frontend/js/views/gauge.js`、`stubs.js`（外设空桩）、`batches.js`（鞣槽）、`dashboard.js`（总览）、
`app.js`、`api.js`、`index.html`、`css/tannbark.css`，以及 `app.py`、`store.py`、`identity.py`、`gauge_flow.py`、`tan_batch_flow.py`。

| 序 | 页 | 文件 | 核对结论 |
|---|---|---|---|
| 1 | **脱脂页**（主闸，起手） | `frontend/js/views/degrease.js`（新） | 顶部红框主链路+夹具/指纹对读；阀表分列上报/核验，假通行 `tag bad`；开喷按钮 `:disabled="!selectedValve.spray_allowed"`，选假通必禁用且服务端再拒；正式喷淋台账 `spray_records` 全字段；无 shadow/升正 UI。Vue 挂载 10 项 DOM 断言 PASS（含切假通按钮 disabled）。 |
| 2 | **阀位页** | `frontend/js/views/valve.js`（新） | 回执台账逐行通读（回执号/上报/核验/时间/核验人/说明），默认起手选首个假通阀；展示「阀位喷淋锁」持有者与同窗判定；「现场核验阀位」按钮走 `/probe`，事故阀探针恒结论假通。修复 `receipts` computed 后 6 项 DOM 断言 PASS。 |
| 3 | **鞣槽页** | `frontend/js/views/vats.js`（新） | 读现网 `/api/vats` 鞣槽台账（V-东-01 等，口令库卷不动），并跨页核对三阀闸门与锁状态；2 项 DOM 断言 PASS。 |
| 4 | **外设页** | `frontend/js/views/stubs.js`（既有，未改语义） | pH 计/浴温探头仍为具名空桩；整壳导航点击「外设空桩」仍正常渲染。 |
| 5 | **总览页**（仅收工核销） | `frontend/js/views/dashboard.js`（增补面板） | 新增「tb_f06 收工核销」面板：阀数/假通数（红）/正式甲行数/锁状态 + 阀闸门表，明示「总览只作收工核销，主闸仍是脱脂页，夜班核阀位须进阀位页通读，不得以总览步进代替」；不含 `degreaseOpenSpray`（不承载开喷动作）。4 项 DOM 断言 + 整壳默认渲染断言 PASS。 |

整壳 `scripts/vue_shell_check.cjs` 断言导航顺序为
`总览 | F06．脱脂页 | F06．阀位页 | F06．鞣槽页 | 1．生皮入池 … 8．外设空桩 | 9．工艺手册`，
且 `脱脂页` 下标 < `阀位页`；逐一点击四页内容均正确渲染（17/17 PASS）。

## 五、收工对照（题面指定两件并读）

- `tests/tb_f06_valve_spray.py`（27 绿中的 8 测）证明**脱脂阀位服务 + 喷淋控制服务两端闸口**在甲事务下
  「假通不增正式行、真通同窗增一行、超窗/重号拒绝、只读无权」；
- `race_tb_f06_valve.py`（根目录并发双请求脚本，自起 uvicorn + 隔离临时库）证明 HTTP 端到端争用：
  硬化后的屏障突发凑满 3 轮真实仲裁，每轮 `status=[200,409]`/`[409,200]`、败者文案含「阀位喷淋锁」，
  另有确定性持锁复核（脚本进程持锁期间 HTTP 开喷必 409，是「双成禁止」的严格全链路裁决）与正式行/成功数对账；
  脚本在 venv 与系统 Python 下分别连跑稳定通过（最终日志 `docs/tb_f06/final-race-script.log`、
  `docs/tb_f06/final-race-script-system-python.log`）。
- 两题并读确认：**脱脂阀位服务与喷淋控制服务分属救绿**——阀位服务的核验读模型被 `tb_f06_mirage_spray.py` 与脚本乙侧打绿，
  喷淋服务的甲事务边界被 `tb_f06_valve_spray.py` 打绿，锁争用服务被 `tb_f06_race_valve.py` 与脚本打绿；
  联改落点之后已再核锁争用服务（`mutex.acquire_named`）与阀位页（回执/锁渲染），非一处绿灯收口。

## 六、最终验证命令与结果

```bash
# 全量 pytest（venv 与系统 python 均跑过，日志 final-pytest-venv.log / final-pytest-system.log）
.venv/bin/python -m pytest -q          # 33 passed（27 tb_f06 + 6 母仓冒烟）
python3 -m pytest -q                  # 33 passed

# 三个规定文件显式：27 passed（8 甲侧 + 14 乙面含 6 个 node 语法参数 + 5 争用）
pytest tests/tb_f06_valve_spray.py tests/tb_f06_mirage_spray.py tests/tb_f06_race_valve.py

# 并发双请求脚本（venv 与系统 python 均稳定 PASS；日志 final-race-script*.log）
python race_tb_f06_valve.py           # RACE_TB_F06_VALVE: PASS（exit 0）

# 前端真实挂载（需 /tmp/vuecheck 的 vue@3.5.13 + jsdom@25，仅核验工具，不入仓库）
node scripts/vue_render_check.cjs     # VUE_RENDER_CHECK: PASS（24 断言，final-vue-render.log）
node scripts/vue_shell_check.cjs      # VUE_SHELL_CHECK: PASS（17 断言，final-vue-shell.log）
```

稳定性抽测：f06 三件套组合连跑 10 轮全绿（此前含 1 次调度抖动，已用锁认领屏障+快失败消除）；
`tb_f06_race_valve.py` 单文件连跑 5 次全绿；硬化后的 `race_tb_f06_valve.py` 在 venv 连跑 3 次、
系统 Python 连跑 6 次全部 PASS（每轮 3 组锁仲裁、0 调度错位）。

另：在**原库副本** `/tmp/livecopy_*/tannbark.db` 上以真实 app（不打桩）验证现网库升级：
新表幂等迁移、3 阀夹具装载（假通 1）、健康统计新键、假通 400 且零正式行、meta 新增第三条不变量；
原 `/workspace/data/tannbark.db` 仍为 18 张原表、mtime/size 未变。

---

## 交接第二联 · 分屏抄录（逐字）

| 分屏 | 抄录串（题面原文） | 收工判定 |
|---|---|---|
| 甲侧 | **假通仍增正式喷淋行** | 拦截成立——假通开喷 400 且 `spray_records` 正式区 0 增（服务层 + HTTP 双断言） |
| 乙侧 | **脱脂页把假通刷成可喷假绿** | 拦截成立——读模型 `connect_verified=false / spray_allowed=false / gate_tone=bad`，脱脂页/阀位页由服务端字段驱动，DOM 实测假通红标、按钮禁用 |
| 争用 | **阀位喷淋锁双成** | 拦截成立——pytest 屏障突发 8 轮双成为 0（含同单号唯一约束）；HTTP 脚本 3 组真实 1成1败409 + 确定性持锁 409，正式行与成功数对账一致、锁无残留 |

**本班（tannbark-06）独核收束：脱脂溶剂蒸汽阀位假通不得借邻题夹具代过——本事故只认夹具「阀位假通却开喷淋」，已同窗对读、先红后改、两端联改、三面分治、五页按序核毕、总览仅作核销。准予交下一班。**
