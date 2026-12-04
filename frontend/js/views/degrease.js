/* 脱脂页（tannbark-06 主闸）：脱脂溶剂蒸汽阀位假通禁开喷淋。
 * 页面只渲染服务端读模型的闸门字段（connect_verified / spray_allowed /
 * gate_tone），开喷按钮受 spray_allowed 禁用；假通阀永远是红/禁喷。
 * 落库口径为甲路径（阀位核验与正式喷淋写入同事务），本页不提供任何
 * 影子匣/升正类混用入口。 */
const ViewDegrease = {
  props: { canWrite: Boolean },
  emits: ["msg"],
  data() {
    return {
      task: {},
      lock: { lock_key: "阀位喷淋锁", holder: null },
      valves: [],
      sprays: [],
      form: { valve_code: "", spray_code: "", note: "" },
      submitting: false,
    };
  },
  computed: {
    selectedValve() {
      return this.valves.find((v) => v.valve_code === this.form.valve_code) || null;
    },
    openDisabled() {
      return (
        !this.canWrite ||
        this.submitting ||
        !this.selectedValve ||
        !this.selectedValve.spray_allowed
      );
    },
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    toneClass(tone) {
      if (tone === "good") return "ok";
      if (tone === "warn") return "wait";
      return "bad";
    },
    toneText(v) {
      if (!v.connect_verified) return "假通·禁喷";
      if (!v.fresh) return "回执超窗·禁喷";
      return "真通·可喷";
    },
    async reload() {
      try {
        const d = await BarkApi.degreaseOverview();
        this.task = d.task || {};
        this.lock = d.lock || {};
        this.valves = d.valves || [];
        this.sprays = d.sprays || [];
        if (!this.form.valve_code && this.valves.length) {
          const ok = this.valves.find((v) => v.spray_allowed);
          this.form.valve_code = ok ? ok.valve_code : this.valves[0].valve_code;
        }
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async openSpray() {
      if (!this.form.spray_code.trim()) {
        this.$emit("msg", "请填写喷淋单号");
        return;
      }
      this.submitting = true;
      try {
        const r = await BarkApi.degreaseOpenSpray({
          spray_code: this.form.spray_code.trim(),
          valve_code: this.form.valve_code,
          note: this.form.note || "",
        });
        this.$emit(
          "msg",
          `正式喷淋已写入（甲路径同事务）：${r.item.spray_code} · 回执 ${r.item.receipt_code}`
        );
        this.form.spray_code = "";
        this.form.note = "";
        await this.reload();
      } catch (e) {
        // 服务端闸口拒绝（假通/超窗/锁占用）——原样亮出，页面不做任何放行
        this.$emit("msg", e.message);
        await this.reload();
      } finally {
        this.submitting = false;
      }
    },
  },
  template: `
  <div>
    <div class="panel f06-banner">
      <h3>脱脂溶剂蒸汽阀位 · 脱脂喷淋主闸（tannbark-06）</h3>
      <p class="f06-main-link">主链路：{{ task.main_link || '脱脂溶剂蒸汽阀位假通禁开喷淋' }}</p>
      <p style="font-size:0.82rem;color:#c4a574;line-height:1.7">
        事故夹具「{{ task.name || '阀位假通却开喷淋' }}」· 事故指纹
        「{{ task.incident_fingerprint || '己班蒸汽阀位假通却开脱脂喷淋' }}」同窗对读。
        落库口径：<b>甲路径</b>——阀位真通核验与正式喷淋写入同一数据库事务，失败则正式区不增行；
        回执与喷淋戳同窗容差 {{ task.window_seconds || 120 }} 秒；争用键「{{ lock.lock_key }}」。
      </p>
      <p v-if="lock.holder" class="msg">阀位喷淋锁当前由 {{ lock.holder }} 持有（{{ lock.acquired_at }}）</p>
      <p v-else class="flash-ok">阀位喷淋锁空闲，无持锁残行。</p>
    </div>

    <div class="panel">
      <h3>蒸汽阀位闸门（上报阀位 vs 真通核验）</h3>
      <p style="font-size:0.82rem;color:#c4a574">
        假通的迷惑性：回执上报「通」不代表真通。是否可喷只看服务端核验字段
        connect_verified / fresh / spray_allowed，页面不自行刷绿。
      </p>
      <table class="data">
        <thead>
          <tr>
            <th>阀号</th><th>名称/工位</th><th>班次</th><th>上报阀位</th>
            <th>真通核验</th><th>回执时间</th><th>同窗Δ</th><th>闸门判定</th><th>原因</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="v in valves" :key="v.valve_code">
            <td>{{ v.valve_code }}</td>
            <td>{{ v.valve_name }}<br/><span style="color:#8a9468;font-size:0.75rem">{{ v.station }} · {{ v.tank_label }}</span></td>
            <td>{{ v.shift_name }}</td>
            <td><span class="tag wait">{{ v.reported_state }}</span></td>
            <td><span class="tag" :class="v.connect_verified ? 'ok' : 'bad'">{{ v.verified_state }}</span></td>
            <td style="font-size:0.75rem">{{ v.receipted_at }}</td>
            <td>{{ v.window_delta_sec === null ? '—' : v.window_delta_sec + 's' }}</td>
            <td><span class="tag" :class="toneClass(v.gate_tone)">{{ toneText(v) }}</span></td>
            <td style="font-size:0.78rem;max-width:260px">{{ v.gate_reason }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel" v-if="canWrite">
      <h3>开脱脂喷淋（两端闸口联改：阀位服务核验 → 喷淋服务同事务写正式行）</h3>
      <div class="row">
        <label>蒸汽阀位<select v-model="form.valve_code">
          <option v-for="v in valves" :key="v.valve_code" :value="v.valve_code">
            {{ v.valve_code }} · 上报{{ v.reported_state }} / 核验{{ v.verified_state }}
          </option>
        </select></label>
        <label>喷淋单号<input v-model="form.spray_code" placeholder="如 SPY-..."/></label>
        <label>备注<input v-model="form.note" placeholder="可选"/></label>
        <button class="btn" :disabled="openDisabled" @click="openSpray">开脱脂喷淋</button>
      </div>
      <p class="msg" v-if="selectedValve && !selectedValve.spray_allowed">
        所选阀位{{ selectedValve.verified_state }}：{{ selectedValve.gate_reason }}
        ——按钮已禁用；强行请求仍由服务端事务闸口拒绝且正式区不增行。
      </p>
      <p class="flash-ok" v-else-if="selectedValve && selectedValve.spray_allowed">
        {{ selectedValve.gate_reason }}；点击后将在同一事务内写入正式喷淋行。
      </p>
    </div>
    <div class="panel" v-else>
      <h3>开脱脂喷淋</h3>
      <p style="color:#8a9468;font-size:0.85rem">只读账号仅可核读阀位与正式喷淋台账，开喷需工段长写权限。</p>
    </div>

    <div class="panel">
      <h3>正式喷淋台账（spray_records · zone=formal · 甲路径落库边界）</h3>
      <table class="data">
        <thead>
          <tr><th>喷淋单号</th><th>阀号</th><th>绑定回执</th><th>喷淋戳</th>
          <th>同窗Δ</th><th>操作人</th><th>状态</th><th>口径</th><th>备注</th></tr>
        </thead>
        <tbody>
          <tr v-for="s in sprays" :key="s.id">
            <td>{{ s.spray_code }}</td>
            <td>{{ s.valve_code }}</td>
            <td>{{ s.receipt_code }}</td>
            <td style="font-size:0.75rem">{{ s.opened_at }}</td>
            <td>{{ s.window_delta_sec }}s</td>
            <td>{{ s.operator }}</td>
            <td><span class="tag ok">{{ s.status }}</span></td>
            <td><span class="tag wait">{{ s.path_choice }}·{{ s.zone }}</span></td>
            <td style="font-size:0.78rem">{{ s.note }}</td>
          </tr>
          <tr v-if="!sprays.length"><td colspan="9" style="color:#8a9468;text-align:center">
            暂无正式喷淋行——假通事故被闸口拦截时，正式区一行都不会增加。</td></tr>
        </tbody>
      </table>
    </div>
  </div>
  `,
};
