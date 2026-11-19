<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRoute } from "vue-router"
import { fmtTime, get, post } from "../api"

const route = useRoute()
const report = ref<any>(null)
const error = ref("")
const loading = ref(false)
const draftMsg = ref("")
const draftBusy = ref(false)
const recent = ref<any[]>([])
const pickedRank = ref(1)

const runId = computed(() => (route.params.runId as string) || "")

async function load(id: string) {
  if (!id) return
  loading.value = true
  error.value = ""
  draftMsg.value = ""
  try {
    report.value = await get(`/api/v1/diagnosis/runs/${encodeURIComponent(id)}`)
    pickedRank.value = report.value?.candidates?.[0]?.rank || 1
  } catch (e: any) {
    error.value = e.message
    report.value = null
  } finally {
    loading.value = false
  }
}

async function loadRecent() {
  try {
    recent.value = await get("/api/v1/diagnosis/runs")
    if (!runId.value && recent.value.length) {
      await load(recent.value[0].id)
    }
  } catch (e: any) {
    error.value = e.message
  }
}

loadRecent()
watch(runId, (id) => { if (id) load(id) })

async function createDraft() {
  if (!report.value) return
  draftBusy.value = true
  draftMsg.value = ""
  error.value = ""
  try {
    const wo = await post("/api/v1/work-orders/drafts", {
      run_id: report.value.run_id,
      rank: pickedRank.value,
      created_by: "engineer",
    })
    draftMsg.value = `已生成工单草稿 ${wo.code || wo.id}（状态 ${wo.status || "draft"}），请到「维修工单」人工审批。`
  } catch (e: any) {
    error.value = e.message
  } finally {
    draftBusy.value = false
  }
}

function safetyChip(s: string) {
  return s === "high" ? "red" : s === "medium" ? "amber" : "gray"
}

function pct(v: number) {
  return Math.round((v || 0) * 100)
}

const evidenceById = computed(() => {
  const map: Record<string, any> = {}
  for (const ev of report.value?.retrieval?.top_evidence || []) {
    if (ev.evidence_id) map[ev.evidence_id] = ev
  }
  for (const c of report.value?.candidates || []) {
    for (const s of c.supporting_evidence || []) {
      if (s.evidence_id && !map[s.evidence_id]) map[s.evidence_id] = s
    }
  }
  return map
})
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>

  <div class="card" v-if="!runId && !report">
    <h2>选择诊断报告</h2>
    <p class="hint">还没有从诊断页发起运行，或运行列表为空。</p>
    <div class="row">
      <RouterLink to="/diagnosis" class="btn-primary">去发起诊断</RouterLink>
    </div>
    <table v-if="recent.length" style="margin-top: 14px">
      <thead><tr><th>运行 ID</th><th>状态</th><th>知识版本</th><th>时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="r in recent" :key="r.id">
          <td class="mono">{{ r.id }}</td>
          <td><span class="chip" :class="r.status === 'sufficient' ? 'green' : 'amber'">{{ r.status }}</span></td>
          <td class="mono">{{ r.knowledge_version }}</td>
          <td class="small">{{ fmtTime(r.created_at) }}</td>
          <td><RouterLink :to="`/report/${r.id}`" class="chip blue">打开</RouterLink></td>
        </tr>
      </tbody>
    </table>
  </div>

  <div v-if="loading" class="empty">加载报告…</div>

  <template v-if="report">
    <div class="report-head">
      <div class="rid">诊断报告 · {{ report.run_id }}</div>
      <h2>{{ report.equipment?.name }} <span class="chip" :class="report.status === 'sufficient' ? 'green' : 'amber'" style="margin-left: 8px">{{ report.status === 'sufficient' ? '证据充分' : '证据不足 / 需追问' }}</span></h2>
      <div class="meta">
        <span>设备编号 <b>{{ report.equipment?.code || "—" }}</b></span>
        <span>知识版本 <b>{{ report.knowledge_version }}</b></span>
        <span>代理版本 <b>{{ report.agent_version }}</b></span>
        <span>耗时 <b>{{ report.elapsed_ms }} ms</b></span>
        <span>生成时间 <b>{{ fmtTime(report.created_at) }}</b></span>
        <span>综合风险 <b>{{ report.safety_level }}</b></span>
      </div>
    </div>

    <div v-if="report.status !== 'sufficient'" class="banner warn" style="margin-top: 16px">
      <b>拒答 / 追问：</b>{{ report.refusal_reason || "证据不足，请补充报警代码、测量值与保养记录。" }}
    </div>

    <div class="card" style="margin-top: 16px">
      <h2>输入</h2>
      <div class="grid cols-3" style="margin-top: 8px">
        <div><div class="small">现象描述</div><div>{{ report.input?.symptom_text }}</div></div>
        <div><div class="small">报警代码</div><div class="mono">{{ report.input?.alarm_code || "—" }}</div></div>
        <div><div class="small">测量值</div><div>{{ report.input?.measurements && Object.keys(report.input.measurements).length ? JSON.stringify(report.input.measurements) : "—" }}</div></div>
      </div>
      <div v-if="report.input?.operating_context" class="small" style="margin-top: 8px">工况：{{ report.input.operating_context }}</div>
    </div>

    <div class="card">
      <h2>Top-3 候选故障模式</h2>
      <p class="hint">每张卡都包含推理摘要、证据编号、缺失信息与下一步检查；评分明细可展开对照。</p>
      <div class="grid cols-3" style="margin-top: 6px">
        <div v-for="c in report.candidates" :key="c.rank" class="cand" :class="{ top: c.rank === 1 }">
          <div class="spread">
            <span class="rank">RANK {{ c.rank }}</span>
            <span class="chip" :class="safetyChip(c.safety_level)">风险 {{ c.safety_level }}</span>
          </div>
          <div class="fm">{{ c.fault_mode }}</div>
          <div class="small">综合评分 {{ (c.score * 100).toFixed(1) }} / 100</div>
          <div class="scorebar"><i :style="{ width: Math.min(100, pct(c.score) * 1.6) + '%' }"></i></div>
          <div class="small" style="line-height: 1.6">{{ c.reasoning_summary }}</div>

          <div class="divider"></div>
          <div class="small"><b>支持证据</b> {{ (c.supporting_evidence_ids || []).length }} 条 · <b>反证</b> {{ (c.contradicting_evidence_ids || []).length }} 条</div>
          <div class="row" style="margin-top: 6px">
            <button v-if="c.rank === 1" class="btn-ghost btn-sm" :disabled="draftBusy" @click="pickedRank = c.rank; createDraft()">生成工单草稿</button>
            <button v-else class="btn-ghost btn-sm" :disabled="draftBusy" @click="pickedRank = c.rank; createDraft()">选此项建草稿</button>
          </div>
          <details style="margin-top: 8px">
            <summary class="small" style="cursor: pointer">评分明细</summary>
            <div class="small" style="margin-top: 6px; line-height: 1.8">
              <div>文本相关度 {{ (c.scores_detail?.sim_text ?? 0).toFixed(3) }}</div>
              <div>案例相关度 {{ (c.scores_detail?.sim_case ?? 0).toFixed(3) }}</div>
              <div>图谱接近度 {{ (c.scores_detail?.graph_prox ?? 0).toFixed(3) }}</div>
              <div>证据强度 {{ (c.scores_detail?.evidence_strength ?? 0).toFixed(3) }}</div>
              <div>风险惩罚 {{ (c.scores_detail?.risk_penalty ?? 0).toFixed(3) }}</div>
            </div>
          </details>
        </div>
      </div>
      <div v-if="draftMsg" class="banner ok" style="margin-top: 12px">{{ draftMsg }} <RouterLink to="/workorders">去审批 →</RouterLink></div>
    </div>

    <div class="grid cols-2">
      <div class="card">
        <h2>证据列表（可回溯）</h2>
        <p class="hint">locator 指向原文位置：文档 · 页码 · 小节。</p>
        <div v-for="ev in report.retrieval?.top_evidence || []" :key="ev.chunk_id" class="evidence">
          <div class="loc">{{ ev.locator || "未标注位置" }} · {{ ev.evidence_id || "—" }}</div>
          <div class="snip">{{ ev.snippet }}</div>
        </div>
        <div v-if="!(report.retrieval?.top_evidence || []).length" class="empty">无检索证据</div>
      </div>

      <div class="card">
        <h2>缺失信息与下一步检查</h2>
        <div class="stack" style="margin-top: 4px">
          <div>
            <div class="small" style="margin-bottom: 6px"><b>缺失信息</b></div>
            <div v-for="m in report.candidates?.[0]?.missing_information || []" :key="m"><span class="tag">{{ m }}</span></div>
          </div>
          <div>
            <div class="small" style="margin-bottom: 6px"><b>建议检查</b></div>
            <ol style="margin: 0; padding-left: 18px; line-height: 1.9; font-size: 13px">
              <li v-for="n in report.next_checks || []" :key="n">{{ n }}</li>
            </ol>
            <div v-if="!(report.next_checks || []).length" class="small">—</div>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <h2>局限与安全声明</h2>
      <ul style="margin: 6px 0 0; padding-left: 18px; line-height: 1.9; font-size: 13px">
        <li v-for="l in report.limitations || []" :key="l">{{ l }}</li>
      </ul>
      <div class="banner danger" style="margin-top: 12px">
        AI 辅助，不替代规程。任何处置动作必须由具备资质的人员按设备手册与安全规范确认；系统不控制设备。
      </div>
    </div>
  </template>
</template>
