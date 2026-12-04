/* 鞣槽页（tannbark-06 五页核对之一）：现网鞣槽台账（/api/vats）
 * 外加脱脂溶剂蒸汽阀位—喷淋闸口的跨页核对摘要。
 * 本页只读核对，主闸仍在脱脂页，阀位通读在阀位页。 */
const ViewVats = {
  emits: ["msg"],
  data() {
    return { vats: [], valves: [], lock: null };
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
    async reload() {
      try {
        const [v, d] = await Promise.all([BarkApi.vats(), BarkApi.degreaseOverview()]);
        this.vats = v.items || [];
        this.valves = d.valves || [];
        this.lock = d.lock || null;
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel">
      <h3>鞣槽台账</h3>
      <p style="font-size:0.82rem;color:#c4a574">现网鞣槽/浸泡槽基础库卷，工号口令与库卷按现网不动。</p>
      <table class="data">
        <thead><tr><th>槽号</th><th>容量(头)</th><th>状态</th><th>浴温℃</th><th>备注</th></tr></thead>
        <tbody>
          <tr v-for="v in vats" :key="v.id">
            <td>{{ v.vat_code }}</td>
            <td>{{ v.capacity_heads }}</td>
            <td><span class="tag" :class="v.status === '空闲' ? '' : 'wait'">{{ v.status }}</span></td>
            <td>{{ v.bath_temp_c }}</td>
            <td>{{ v.note }}</td>
          </tr>
        </tbody>
      </table>
      <button class="btn" style="margin-top:12px" @click="reload">刷新鞣槽</button>
    </div>

    <div class="panel">
      <h3>鞣槽关联 · 脱脂溶剂蒸汽阀位/喷淋核对（tannbark-06）</h3>
      <p style="font-size:0.82rem;color:#c4a574">
        关联槽位：{{ valves.length }} 台脱脂蒸汽阀；争用键「阀位喷淋锁」当前：{{ lock && lock.holder ? lock.holder : '空闲' }}。
        假通阀必须在脱脂页禁开喷淋、在阀位页留回执台账；本页只作跨页核对。
      </p>
      <table class="data">
        <thead><tr><th>关联槽位</th><th>阀号</th><th>上报</th><th>真通核验</th><th>闸门</th></tr></thead>
        <tbody>
          <tr v-for="v in valves" :key="v.valve_code">
            <td>{{ v.tank_label }}</td>
            <td>{{ v.valve_code }}</td>
            <td><span class="tag wait">{{ v.reported_state }}</span></td>
            <td><span class="tag" :class="v.connect_verified ? 'ok' : 'bad'">{{ v.verified_state }}</span></td>
            <td><span class="tag" :class="toneClass(v.gate_tone)">{{ v.spray_allowed ? '可喷' : '禁喷' }}</span></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
  `,
};
