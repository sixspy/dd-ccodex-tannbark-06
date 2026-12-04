/* 阀位页（tannbark-06）：脱脂溶剂蒸汽阀位回执台账通读。
 * 夜班核「脱脂溶剂蒸汽阀位」必须在本页逐行读回执（上报 vs 真通核验、
 * 回执时间与同窗判定），不得用总览步进代替通读。 */
const ViewValve = {
  props: { canWrite: Boolean },
  emits: ["msg"],
  data() {
    return {
      valves: [],
      lock: { lock_key: "阀位喷淋锁", holder: null },
      selectedCode: "",
      detail: { valve: null, receipts: [] },
      probing: false,
    };
  },
  async mounted() {
    await this.reload();
  },
  computed: {
    receipts() {
      return (this.detail && this.detail.receipts) || [];
    },
  },
  methods: {
    toneClass(tone) {
      if (tone === "good") return "ok";
      if (tone === "warn") return "wait";
      return "bad";
    },
    async reload() {
      try {
        const d = await BarkApi.degreaseOverview();
        this.valves = d.valves || [];
        this.lock = d.lock || { lock_key: "阀位喷淋锁", holder: null };
        if (!this.selectedCode) {
          // 起手先核假通阀（事故阀），再核真通阀
          const fake = this.valves.find((v) => !v.connect_verified);
          this.selectedCode = (fake || this.valves[0] || {}).valve_code || "";
        }
        if (this.selectedCode) await this.loadDetail();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async loadDetail() {
      if (!this.selectedCode) return;
      try {
        this.detail = await BarkApi.degreaseValveDetail(this.selectedCode);
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async probe() {
      this.probing = true;
      try {
        const r = await BarkApi.degreaseValveProbe(this.selectedCode);
        this.$emit("msg", `阀位核验完成：新回执 ${r.item.receipt_code} 结论『${r.item.verified_state}』`);
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      } finally {
        this.probing = false;
      }
    },
  },
  template: `
  <div>
    <div class="panel f06-banner">
      <h3>脱脂溶剂蒸汽阀位 · 回执台账（阀位页）</h3>
      <p class="f06-main-link">脱脂溶剂蒸汽阀位假通禁开喷淋</p>
      <p style="font-size:0.82rem;color:#c4a574;line-height:1.7">
        通读口径：逐条核对「上报阀位」与「真通核验结论」是否背离——
        上报『通』而核验『假通』即为事故指纹「己班蒸汽阀位假通却开脱脂喷淋」；
        开喷还要求真通回执与喷淋戳落在同一同窗（120 秒）。
        争用键「{{ lock.lock_key }}」当前持有者：{{ lock.holder || '空闲' }}。
      </p>
    </div>

    <div class="panel">
      <h3>阀位列表（点击通读回执）</h3>
      <table class="data">
        <thead><tr><th>阀号</th><th>名称</th><th>上报</th><th>核验</th><th>同窗</th><th>闸门</th><th></th></tr></thead>
        <tbody>
          <tr v-for="v in valves" :key="v.valve_code"
              :style="{ background: selectedCode === v.valve_code ? 'rgba(196,165,116,0.10)' : '' }">
            <td>{{ v.valve_code }}</td>
            <td>{{ v.valve_name }}</td>
            <td><span class="tag wait">{{ v.reported_state }}</span></td>
            <td><span class="tag" :class="v.connect_verified ? 'ok' : 'bad'">{{ v.verified_state }}</span></td>
            <td>{{ v.fresh ? '在窗' : (v.connect_verified ? '超窗' : '—') }}</td>
            <td><span class="tag" :class="toneClass(v.gate_tone)">{{ v.spray_allowed ? '可喷' : '禁喷' }}</span></td>
            <td><button class="btn btn-ghost" @click="selectedCode=v.valve_code; loadDetail()">通读</button></td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="panel" v-if="detail.valve">
      <h3>{{ detail.valve.valve_code }} · 阀位核验详情</h3>
      <div class="row">
        <label>上报阀位<input :value="detail.valve.reported_state" disabled/></label>
        <label>真通核验<input :value="detail.valve.verified_state" disabled/></label>
        <label>回执号<input :value="detail.valve.receipt_code" disabled/></label>
        <label>回执时间<input :value="detail.valve.receipted_at" disabled/></label>
        <label>同窗Δ<input :value="detail.valve.window_delta_sec === null ? '—' : detail.valve.window_delta_sec + 's'" disabled/></label>
        <button class="btn" v-if="canWrite" :disabled="probing" @click="probe">现场核验阀位</button>
      </div>
      <p :class="detail.valve.connect_verified ? 'flash-ok' : 'msg'">{{ detail.valve.gate_reason }}</p>

      <h3 style="margin-top:16px">回执台账（逐行通读，最新在前）</h3>
      <table class="data">
        <thead>
          <tr><th>回执号</th><th>上报</th><th>核验结论</th><th>核验通过</th><th>回执时间</th><th>核验人/来源</th><th>核验说明</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in receipts" :key="r.id">
            <td>{{ r.receipt_code }}</td>
            <td><span class="tag wait">{{ r.reported_state }}</span></td>
            <td><span class="tag" :class="r.verified_true ? 'ok' : 'bad'">{{ r.verified_state }}</span></td>
            <td>{{ r.verified_true ? '是' : '否' }}</td>
            <td style="font-size:0.75rem">{{ r.receipted_at }}</td>
            <td style="font-size:0.78rem">{{ r.verifier }}</td>
            <td style="font-size:0.78rem;max-width:320px">{{ r.verify_note }}</td>
          </tr>
          <tr v-if="!receipts.length"><td colspan="7" style="color:#8a9468;text-align:center">该阀暂无回执台账。</td></tr>
        </tbody>
      </table>
    </div>
  </div>
  `,
};
