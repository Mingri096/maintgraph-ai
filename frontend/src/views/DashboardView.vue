<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { RouterLink } from "vue-router"
import { get } from "../api"

const meta = ref<any>(null)
const equipment = ref<any[]>([])
const error = ref("")
const loading = ref(true)

onMounted(async () => {
  try {
    const [m, eq] = await Promise.all([get("/api/v1/meta"), get("/api/v1/equipment")])
    meta.value = m
    equipment.value = eq || []
  } catch (e: any) {
    error.value = e.message
  } finally {
    loading.value = false
  }
})

const counts = computed<any>(() => meta.value?.counts || {})
const kpis = computed(() => [
  { label: "设备档案", value: counts.value.equipment, hint: "已登记设备" },
  { label: "知识文档", value: counts.value.documents, hint: "手册 / 规程" },
  { label: "证据切片", value: counts.value.chunks, hint: "可追溯文本块" },
  { label: "维修案例", value: counts.value.cases, hint: "合成案例" },
  { label: "图谱实体 / 关系", value: `${counts.value.entities ?? "—"} / ${counts.value.relations ?? "—"}`, hint: "本体实例" },
  { label: "诊断运行", value: counts.value.diagnosis_runs, hint: "累计次数" },
])

const flow = [
  { to: "/equipment", n: "1", title: "设备档案", desc: "登记 CK-6150 与基础参数" },
  { to: "/assets", n: "2", title: "上传资料", desc: "手册入库，切分为证据片段" },
  { to: "/graph", n: "3", title: "知识图谱", desc: "部件—症状—故障模式关系" },
  { to: "/diagnosis", n: "4", title: "故障诊断", desc: "填写现象，四通道检索" },
  { to: "/report", n: "5", title: "诊断报告", desc: "Top-3 候选 + 支持/反证/缺失" },
  { to: "/workorders", n: "6", title: "工单审批", desc: "草稿 → 人工确认 → 派工" },
  { to: "/workorders", n: "7", title: "维修反馈", desc: "回填确认原因与处置" },
  { to: "/knowledge", n: "8", title: "知识发布", desc: "审核后 SUPERSEDES 升版" },
  { to: "/evaluation", n: "9", title: "评测回看", desc: "Top-1/3、Recall、P95" },
]
</script>

<template>
  <div v-if="error" class="error">无法连接知识服务：{{ error }}。请先启动后端（uvicorn app.main:app --port 8000）。</div>

  <div class="grid cols-3">
    <div v-for="k in kpis" :key="k.label" class="card kpi">
      <div class="num" :class="{ accent: true }">{{ loading ? "…" : (k.value ?? "—") }}</div>
      <div class="label">{{ k.label }} · {{ k.hint }}</div>
    </div>
  </div>

  <div class="card" style="margin-top: 18px">
    <div class="spread">
      <div>
        <h2>最小闭环：从资料到可审核的知识</h2>
        <p class="hint">当前演示使用合成数据（数控车床 CK-6150），指标仅代表链路是否跑通，不代表真实设备效果。</p>
      </div>
      <span class="chip teal">知识版本 {{ meta?.knowledge_version || "—" }}</span>
    </div>
    <div class="flow" style="margin-top: 8px">
      <RouterLink v-for="f in flow" :key="f.n + f.title" :to="f.to">
        <b>{{ f.n }}. {{ f.title }}</b>
        <span>{{ f.desc }}</span>
      </RouterLink>
    </div>
  </div>

  <div class="card">
    <div class="spread">
      <h2>已登记设备</h2>
      <RouterLink to="/equipment" class="chip blue">管理设备 →</RouterLink>
    </div>
    <table style="margin-top: 10px">
      <thead>
        <tr><th>设备编号</th><th>名称</th><th>型号</th><th>位置</th><th>状态</th></tr>
      </thead>
      <tbody>
        <tr v-for="e in equipment" :key="e.id">
          <td class="mono">{{ e.code }}</td>
          <td>{{ e.name }}</td>
          <td>{{ e.model || "—" }}</td>
          <td>{{ e.location || "—" }}</td>
          <td><span class="chip green">{{ e.status || "active" }}</span></td>
        </tr>
        <tr v-if="!equipment.length">
          <td colspan="5" class="empty">暂无设备，去「设备档案」登记第一台设备。</td>
        </tr>
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>使用边界与安全提示</h2>
    <div class="banner info" style="margin-top: 10px">
      <b>AI 辅助，不替代规程。</b> 诊断结论必须结合设备手册、报警代码与人工检查确认；系统不控制设备、不下发危险参数。
      合成数据已显式标记，禁止将演示指标（Top-1 50%、Top-3 70%、P95 140ms）当作真实产线准确率。
    </div>
  </div>
</template>
