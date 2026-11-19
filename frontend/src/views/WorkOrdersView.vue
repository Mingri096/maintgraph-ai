<script setup lang="ts">
import { onMounted, reactive, ref } from "vue"
import { fmtTime, get, post } from "../api"

const orders = ref<any[]>([])
const error = ref("")
const msg = ref("")
const selected = ref<any>(null)
const busy = ref(false)

const feedback = reactive({
  confirmed_cause: "",
  action_taken: "",
  parts_used: "",
  outcome: "",
  duration_minutes: "",
  submitter: "technician.zhang",
})

async function load() {
  error.value = ""
  try {
    orders.value = await get("/api/v1/work-orders")
  } catch (e: any) {
    error.value = e.message
  }
}

onMounted(load)

function open(row: any) {
  selected.value = row
  feedback.confirmed_cause = row.confirmed_cause || ""
  feedback.action_taken = row.action_taken || ""
  msg.value = ""
}

async function approve() {
  if (!selected.value) return
  busy.value = true
  error.value = ""
  try {
    await post(`/api/v1/work-orders/${selected.value.id}/approve`, { approver: "maintenance.lead" })
    msg.value = "工单已审批通过，可继续回填维修反馈。"
    await load()
    selected.value = orders.value.find((o) => o.id === selected.value.id) || selected.value
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function submitFeedback() {
  if (!selected.value) return
  if (!feedback.confirmed_cause.trim()) {
    error.value = "请填写确认原因（confirmed_cause）"
    return
  }
  busy.value = true
  error.value = ""
  try {
    const res = await post("/api/v1/repair-feedback", {
      work_order_id: selected.value.id,
      submitter: feedback.submitter,
      confirmed_cause: feedback.confirmed_cause.trim(),
      action_taken: feedback.action_taken.trim() || null,
      parts_used: feedback.parts_used ? feedback.parts_used.split(/[,，]/).map((s) => s.trim()).filter(Boolean) : [],
      outcome: feedback.outcome.trim() || null,
      duration_minutes: feedback.duration_minutes ? Number(feedback.duration_minutes) : null,
      symptom_original: selected.value.title || null,
    })
    msg.value = `反馈已提交（${res.feedback_id}），生成待审核知识变更 ${res.knowledge_change_id}。到「知识治理」审核发布。`
    await load()
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

function chipClass(s: string) {
  if (s === "approved") return "green"
  if (s === "draft") return "amber"
  if (s === "rejected") return "red"
  return "gray"
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>
  <div v-if="msg" class="banner ok" style="margin-bottom: 14px">{{ msg }} <RouterLink to="/knowledge">去知识治理 →</RouterLink></div>

  <div class="card">
    <div class="spread">
      <div>
        <h2>维修工单</h2>
        <p class="hint">草稿由诊断报告生成，必须人工审批；工单不直接控制设备，只作为处置任务载体。</p>
      </div>
      <button class="btn-ghost btn-sm" @click="load">刷新</button>
    </div>
    <table style="margin-top: 8px">
      <thead><tr><th>工单号</th><th>标题</th><th>状态</th><th>来源诊断</th><th>创建时间</th><th></th></tr></thead>
      <tbody>
        <tr v-for="o in orders" :key="o.id">
          <td class="mono">{{ o.code || o.id }}</td>
          <td>{{ o.title }}</td>
          <td><span class="chip" :class="chipClass(o.status)">{{ o.status }}</span></td>
          <td class="mono">{{ o.run_id || "—" }}</td>
          <td class="small">{{ fmtTime(o.created_at) }}</td>
          <td><button class="btn-ghost btn-sm" @click="open(o)">处理</button></td>
        </tr>
        <tr v-if="!orders.length"><td colspan="6" class="empty">暂无工单，去诊断报告生成草稿。</td></tr>
      </tbody>
    </table>
  </div>

  <div v-if="selected" class="grid cols-2">
    <div class="card">
      <div class="spread">
        <h2>工单详情 · {{ selected.code || selected.id }}</h2>
        <button class="btn-ghost btn-sm" @click="selected = null">收起</button>
      </div>
      <div class="grid cols-2" style="margin-top: 10px">
        <div><div class="small">标题</div><div>{{ selected.title }}</div></div>
        <div><div class="small">状态</div><div><span class="chip" :class="chipClass(selected.status)">{{ selected.status }}</span></div></div>
        <div><div class="small">来源诊断</div><div class="mono">{{ selected.run_id || "—" }}</div></div>
        <div><div class="small">审批人</div><div>{{ selected.approved_by || "—" }}</div></div>
      </div>
      <div class="row" style="margin-top: 14px">
        <button class="btn-blue" :disabled="busy || selected.status === 'approved'" @click="approve">
          {{ selected.status === 'approved' ? "已审批" : "人工审批通过" }}
        </button>
      </div>
      <div class="banner info" style="margin-top: 12px">
        写操作必须显式确认：审批通过后才会允许回填维修反馈并进入知识变更流程。
      </div>
    </div>

    <div class="card">
      <h2>回填维修反馈</h2>
      <p class="hint">反馈会生成 pending 知识变更；只有审核通过才会升版并发布为新案例。</p>
      <div class="stack">
        <div class="field">
          <label>确认原因 *</label>
          <input v-model.trim="feedback.confirmed_cause" placeholder="如 主轴前轴承磨损" />
        </div>
        <div class="field">
          <label>处置动作</label>
          <input v-model.trim="feedback.action_taken" placeholder="如 更换前轴承并重新预紧" />
        </div>
        <div class="grid cols-2">
          <div class="field">
            <label>使用备件（逗号分隔）</label>
            <input v-model.trim="feedback.parts_used" placeholder="轴承 7014C, 润滑脂" />
          </div>
          <div class="field">
            <label>用时（分钟）</label>
            <input v-model.trim="feedback.duration_minutes" placeholder="90" />
          </div>
          <div class="field">
            <label>结果</label>
            <input v-model.trim="feedback.outcome" placeholder="如 振动恢复 2.1 mm/s" />
          </div>
          <div class="field">
            <label>提交人</label>
            <input v-model.trim="feedback.submitter" />
          </div>
        </div>
        <div class="row">
          <button class="btn-primary" :disabled="busy || selected.status !== 'approved'" @click="submitFeedback">提交反馈</button>
          <span v-if="selected.status !== 'approved'" class="small">需先审批通过</span>
        </div>
      </div>
    </div>
  </div>
</template>
