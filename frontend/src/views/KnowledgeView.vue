<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue"
import { fmtTime, get, post } from "../api"

const changes = ref<any[]>([])
const error = ref("")
const msg = ref("")
const busy = ref("")
const filter = ref<"all" | "pending" | "published" | "rejected">("all")
const comment = reactive<Record<string, string>>({})
const reviewer = ref("knowledge.curator")

const shown = computed(() =>
  filter.value === "all" ? changes.value : changes.value.filter((c) => c.status === filter.value),
)

async function load() {
  error.value = ""
  try {
    changes.value = await get("/api/v1/knowledge-changes")
  } catch (e: any) {
    error.value = e.message
  }
}

onMounted(load)

async function decide(c: any, approve: boolean) {
  busy.value = c.id
  error.value = ""
  msg.value = ""
  try {
    const res = await post(`/api/v1/knowledge-changes/${c.id}/approve`, {
      reviewer: reviewer.value || "knowledge.curator",
      approve,
      comment: comment[c.id] || "",
    })
    if (approve) {
      msg.value = `已发布：案例 ${res.case_no}，知识版本 ${res.knowledge_version}；原版本保留为回滚点。`
    } else {
      msg.value = `已驳回 ${c.id}（留痕不删除），可继续补充证据后重新提交。`
    }
    await load()
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = ""
  }
}

function chipClass(s: string) {
  if (s === "published") return "green"
  if (s === "pending") return "amber"
  if (s === "rejected") return "red"
  return "gray"
}

function label(s: string) {
  return s === "published" ? "已发布" : s === "pending" ? "待审核" : s === "rejected" ? "已驳回" : s
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>
  <div v-if="msg" class="banner ok" style="margin-bottom: 14px">{{ msg }}</div>

  <div class="card">
    <div class="spread">
      <div>
        <h2>知识治理 · 变更审核</h2>
        <p class="hint">维修反馈生成 pending 变更；人工审核通过后才升版发布并生成 SUPERSEDES 回滚点。系统绝不自动改知识库。</p>
      </div>
      <div class="row">
        <select v-model="filter" style="width: 140px">
          <option value="all">全部</option>
          <option value="pending">待审核</option>
          <option value="published">已发布</option>
          <option value="rejected">已驳回</option>
        </select>
        <button class="btn-ghost btn-sm" @click="load">刷新</button>
      </div>
    </div>

    <div class="grid cols-2" style="margin-top: 10px">
      <div class="banner info">
        <b>审核人</b> <input v-model.trim="reviewer" style="max-width: 220px" />
      </div>
      <div class="banner warn">
        发布后写入新维修案例、知识版本 +1；旧版本保留，可回滚。
      </div>
    </div>

    <table style="margin-top: 10px">
      <thead>
        <tr><th>变更 ID</th><th>来源反馈</th><th>确认原因</th><th>处置动作</th><th>状态</th><th>时间</th><th>审核</th></tr>
      </thead>
      <tbody>
        <tr v-for="c in shown" :key="c.id">
          <td class="mono">{{ c.id }}</td>
          <td class="mono">{{ c.source_feedback_id || c.payload?.feedback_id || "—" }}</td>
          <td>{{ c.payload?.confirmed_cause || "—" }}</td>
          <td class="small">{{ c.payload?.action_taken || "—" }}</td>
          <td><span class="chip" :class="chipClass(c.status)">{{ label(c.status) }}</span></td>
          <td class="small">{{ fmtTime(c.created_at) }}</td>
          <td style="min-width: 260px">
            <div v-if="c.status === 'pending'" class="stack">
              <input v-model.trim="comment[c.id]" placeholder="审核意见（可选）" />
              <div class="row">
                <button class="btn-blue btn-sm" :disabled="busy === c.id" @click="decide(c, true)">通过并发布</button>
                <button class="btn-danger btn-sm" :disabled="busy === c.id" @click="decide(c, false)">驳回</button>
              </div>
            </div>
            <span v-else class="small">{{ c.reviewer || "—" }}{{ c.comment ? ` · ${c.comment}` : "" }}</span>
          </td>
        </tr>
        <tr v-if="!shown.length"><td colspan="7" class="empty">暂无知识变更。去「维修工单」提交一条维修反馈。</td></tr>
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>治理规则（来自设计说明书 7.8）</h2>
    <div class="grid cols-4" style="margin-top: 8px">
      <div><div class="small">1. 规范化</div><div class="small">统一字段、来源、证据</div></div>
      <div><div class="small">2. 查重与冲突检测</div><div class="small">原因冲突 / 互斥关系 / 安全规则</div></div>
      <div><div class="small">3. 人工审批</div><div class="small">通过才发布，驳回留痕</div></div>
      <div><div class="small">4. 发布与回滚</div><div class="small">SUPERSEDES + 版本 +1 + 重建索引</div></div>
    </div>
  </div>
</template>
