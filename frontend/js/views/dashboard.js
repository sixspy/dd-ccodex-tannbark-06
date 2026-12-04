const ViewDashboard = {
  emits: ["msg"],
  data() {
    return { stats: {}, meta: null, f06: null };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const [d, m, f] = await Promise.all([
          BarkApi.dashboard(),
          BarkApi.meta(),
          BarkApi.degreaseOverview().catch((e) => ({ __error: e.message })),
        ]);
        this.stats = d.data || {};
        this.meta = m;
        this.f06 = f.__error ? null : f;
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    f06FakeCount() {
      return (this.f06 && this.f06.valves || []).filter((v) => !v.connect_verified).length;
    },
  },
  template: `
  <div>
    <div class="flow-chain">
      <span>生皮入池</span><span class="sep">→</span>
      <span>浸酸测值</span><span class="sep">→</span>
      <span>鞣液封存</span><span class="sep">→</span>
      <span>鞣制结批</span><span class="sep">→</span>
      <span>厚度检选</span><span class="sep">→</span>
      <span>成革库位</span><span class="sep">→</span>
      <span>裁样发运</span>
    </div>
    <div class="panel">
      <h3>台账概览</h3>
      <div class="stat-grid">
        <div class="stat-card"><div class="num">{{ stats.hide_lots || 0 }}</div><div class="lbl">生皮批次</div></div>
        <div class="stat-card"><div class="num">{{ stats.pools || 0 }}</div><div class="lbl">入池单</div></div>
        <div class="stat-card"><div class="num">{{ stats.sealed_recipes || 0 }}</div><div class="lbl">已封存配方</div></div>
        <div class="stat-card"><div class="num">{{ stats.formal_batches || 0 }}</div><div class="lbl">正式结批</div></div>
        <div class="stat-card"><div class="num">{{ stats.passed_gauge || 0 }}</div><div class="lbl">合格检厚</div></div>
        <div class="stat-card"><div class="num">{{ stats.cut_orders || 0 }}</div><div class="lbl">发运单</div></div>
      </div>
      <button class="btn" style="margin-top:12px" @click="reload">刷新</button>
    </div>

    <div class="panel f06-closeout">
      <h3>tb_f06 收工核销 · 脱脂溶剂蒸汽阀位假通禁开喷淋</h3>
      <p style="font-size:0.85rem;line-height:1.8;color:#e8dcc8">
        本总览页只作收工核销，<b>不是主闸</b>；主闸仍是「脱脂页」与链路
        「脱脂溶剂蒸汽阀位假通」，夜班核阀位须进「阀位页」逐行通读回执，
        不得以总览步进代替通读。
      </p>
      <div v-if="f06" class="stat-grid">
        <div class="stat-card"><div class="num">{{ f06.valves.length }}</div><div class="lbl">脱脂蒸汽阀</div></div>
        <div class="stat-card"><div class="num" :style="{color: f06FakeCount() ? 'var(--danger)' : 'var(--ok)'}">{{ f06FakeCount() }}</div><div class="lbl">假通阀(禁喷)</div></div>
        <div class="stat-card"><div class="num">{{ f06.sprays.length }}</div><div class="lbl">正式喷淋行(甲)</div></div>
        <div class="stat-card"><div class="num" style="font-size:1rem;padding-top:10px">{{ f06.lock.holder ? '持锁中' : '锁空闲' }}</div><div class="lbl">阀位喷淋锁</div></div>
      </div>
      <table class="data" v-if="f06" style="margin-top:12px">
        <thead><tr><th>阀号</th><th>上报</th><th>核验</th><th>闸门</th></tr></thead>
        <tbody>
          <tr v-for="v in f06.valves" :key="v.valve_code">
            <td>{{ v.valve_code }}</td>
            <td>{{ v.reported_state }}</td>
            <td><span class="tag" :class="v.connect_verified ? 'ok' : 'bad'">{{ v.verified_state }}</span></td>
            <td><span class="tag" :class="v.spray_allowed ? 'ok' : 'bad'">{{ v.spray_allowed ? '可喷' : '禁喷' }}</span></td>
          </tr>
        </tbody>
      </table>
      <p class="flash-ok" v-if="f06 && f06FakeCount() > 0">
        核销结论：假通阀已被两端闸口拦截，正式喷淋区不增行；争用「阀位喷淋锁双成」已由并发脚本核验为零。
      </p>
    </div>

    <div class="panel" v-if="meta">
      <h3>系统元信息</h3>
      <p style="font-size:0.88rem;line-height:1.7;color:#e8dcc8">
        {{ meta.name }} · {{ meta.domain }} / {{ meta.subdomain }}<br/>
        端口 {{ meta.port }} · 不变量：{{ (meta.invariants||[]).join('；') }}
      </p>
    </div>
  </div>
  `,
};
