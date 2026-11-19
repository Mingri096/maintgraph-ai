<script setup lang="ts">
import { onMounted, ref } from "vue"
import { fmtTime, get, post } from "../api"

const runs = ref<any[]>([])
const detail = ref<any>(null)
const error = ref("")
const busy = ref(false)
const loadingDetail = ref(false)

const METRIC_LABELS: Record<string, string> = {
  recall_at_5: "Recall@5",
  top1_accuracy: "Top-1 命中率",
  top3_accuracy: "Top-3 命中率",
  evidence_support_rate: "证据支持率",
  refusal_accuracy: "拒答准确率",
  p50_ms: "P50 时延 (ms)",
  p95_ms: "P95 时延 (ms)",
}

async function loadRuns() {
  error.value = ""
  try {
    runs.value = await get("/api/v1/evaluation/runs")
  } catch (e: any) {
    error.value = e.message
  }
}

async function openRun(id: string) {
  loadingDetail.value = true
  error.value = ""
  try {
    detail.value = await get(`/api/v1/evaluation/runs/${id}`)
  } catch (e: any) {
    error.value = e.message
  } finally {
    loadingDetail.value = false
  }
}

async function runNow() {
  busy.value = true
  error.value = ""
  try {
    detail.value = await post("/api/v1/evaluation/runs", {})
    await loadRuns()
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

onMounted(loadRuns)

function mval(key: string) {
  const v = detail.value?.metrics?.[key]
  return v === null || v === undefined ? "—" : v
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>

  <div class="card">
    <div class="spread">
      <div>
        <h2>评测中心</h2>
        <p class="hint">在合成查询集上跑检索与诊断指标；结果只代表合成数据，不能当作真实设备准确率对外宣称。</p>
      </div>
      <button class="btn-primary" :disabled="busy" @click="runNow">{{ busy ? "运行中…" : "运行评测" }}</button>
    </div>
    <div class="banner warn" style="margin-top: 12px">
      注意：所有指标均为 <b>合成数据集</b> 上的测量值；项目当前没有真实设备数据，禁止把这些数字写成现场效果。
    </div>
  </div>

  <div v-if="detail" class="card">
    <div class="spread">
      <h2>评测结果 · {{ detail.id }}</h2>
      <span class="chip green">{{ detail.status }}</span>
    </div>
    <div class="small" style="margin-bottom: 10px">{{ detail.dataset }} · {{ fmtTime(detail.created_at) }} · {{ detail.metrics?.sample_count }} 条样例</div>

    <div class="grid cols-4">
      <div class="kpi" v-for="(labelText, key) in METRIC_LABELS" :key="key">
        <div class="kpi-label">{{ labelText }}</div>
        <div class="kpi-value">{{ mval(key) }}</div>
      </div>
    </div>

    <div class="banner info" style="margin-top: 12px">{{ detail.metrics?.note }}</div>

    <h2 style="margin-top: 18px">逐条明细</h2>
    <table>
      <thead><tr><th>ID</th><th>查询</th><th>状态</th><th>Top-3 候选</th><th>证据命中</th><th>耗时</th></tr></thead>
      <tbody>
        <tr v-for="d in detail.metrics?.details || []" :key="d.id">
          <td class="mono">{{ d.id }}</td>
          <td>{{ d.query }}</td>
          <td><span class="chip" :class="d.status === 'sufficient' ? 'green' : 'amber'">{{ d.status }}</span></td>
          <td class="small">{{ (d.top_candidates || []).join(" / ") }}</td>
          <td><span class="chip" :class="d.evidence_hit ? 'green' : 'gray'">{{ d.evidence_hit ? "命中" : "未命中" }}</span></td>
          <td class="small">{{ d.elapsed_ms }} ms</td>
        </tr>
      </tbody>
    </table>
  </div>

  <div class="card">
    <div class="spread">
      <h2>历史评测</h2>
      <button class="btn-ghost btn-sm" @click="loadRuns">刷新</button>
    </div>
    <table style="margin-top: 8px">
      <thead><tr><th>运行 ID</th><th>数据集</th><th>状态</th><th>时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="r in runs" :key="r.id">
          <td class="mono">{{ r.id }}</td>
          <td>{{ r.dataset }}</td>
          <td><span class="chip green">{{ r.status }}</span></td>
          <td class="small">{{ fmtTime(r.created_at) }}</td>
          <td><button class="btn-ghost btn-sm" :disabled="loadingDetail" @click="openRun(r.id)">查看</button></td>
        </tr>
        <tr v-if="!runs.length"><td colspan="5" class="empty">还没有评测记录，点「运行评测」。</td></tr>
      </tbody>
    </table>
  </div>
</template>
