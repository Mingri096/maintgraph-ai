<script setup lang="ts">
import { onMounted, ref } from "vue"
import { fmtTime, get, post, uploadAsset } from "../api"

const equipment = ref<any[]>([])
const assets = ref<any[]>([])
const eqId = ref("")
const fileInput = ref<HTMLInputElement | null>(null)
const title = ref("")
const busy = ref(false)
const error = ref("")
const msg = ref("")
const detail = ref<any>(null)
const loading = ref(true)
const reviewer = ref("maintenance.lead")

async function loadAssets() {
  loading.value = true
  try {
    assets.value = await get("/api/v1/assets")
  } catch (e: any) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    equipment.value = await get("/api/v1/equipment")
    if (equipment.value.length) eqId.value = equipment.value[0].id
  } catch (e: any) {
    error.value = e.message
  }
  await loadAssets()
})

async function upload() {
  const file = fileInput.value?.files?.[0]
  if (!eqId.value || !file) {
    error.value = "请选择设备并选择要上传的资料文件（PDF/Word/Excel/CSV/文本/图片）"
    return
  }
  busy.value = true
  error.value = ""
  msg.value = ""
  try {
    const result = await uploadAsset(eqId.value, file, title.value || undefined)
    msg.value = `入库成功：${result.title || file.name}，parser=${result.parser || "—"}，切分 ${result.chunks ?? "—"} 个证据片段（doc ${result.document_id || result.id || "—"}）`
    title.value = ""
    if (fileInput.value) fileInput.value.value = ""
    await loadAssets()
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function showDetail(a: any) {
  error.value = ""
  try {
    detail.value = await get(`/api/v1/assets/${a.id}`)
  } catch (e: any) {
    error.value = e.message
  }
}

async function review(approve: boolean) {
  if (!detail.value) return
  try {
    await post(`/api/v1/assets/${detail.value.id}/review`, {
      reviewer: reviewer.value, approve, note: approve ? "人工核验通过" : "退回补录",
    })
    msg.value = approve ? "已标记核验通过" : "已标记退回，需补录资料"
    await showDetail({ id: detail.value.id })
    await loadAssets()
  } catch (e: any) {
    error.value = e.message
  }
}

function statusChip(s: string) {
  return s === "indexed" ? "green" : s === "needs_review" ? "amber" : ""
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>
  <div v-if="msg" class="banner ok" style="margin-bottom: 14px">{{ msg }}</div>

  <div class="grid cols-2">
    <div class="card">
      <h2>上传资料 · 入库</h2>
      <p class="hint">
        支持 PDF / Word(.docx) / Excel(.xlsx) / CSV / 文本(.txt,.md) / 图片(.png,.jpg)；按 sha256 幂等去重。
        自动解析、按页/小节/表格行切分并建立四通道索引；扫描件与无文本图片会标记“需人工核验”。
      </p>
      <div class="stack">
        <div class="field">
          <label>归属设备</label>
          <select v-model="eqId">
            <option value="" disabled>选择设备</option>
            <option v-for="e in equipment" :key="e.id" :value="e.id">{{ e.name }}（{{ e.code }}）</option>
          </select>
        </div>
        <div class="field">
          <label>文档标题（可选）</label>
          <input v-model.trim="title" placeholder="如 CK-6150 数控车床维护手册" />
        </div>
        <div class="field">
          <label>文件</label>
          <input ref="fileInput" type="file" accept=".txt,.md,.pdf,.docx,.xlsx,.csv,.png,.jpg,.jpeg" />
        </div>
        <div class="row">
          <button class="btn-primary" :disabled="busy" @click="upload">{{ busy ? "上传中…" : "上传并入库" }}</button>
          <span class="small">演示资料在 data/synthetic/docs/</span>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="spread">
        <h2>已入库文档</h2>
        <button class="btn-ghost btn-sm" @click="loadAssets">刷新</button>
      </div>
      <div v-if="loading" class="empty">加载中…</div>
      <table v-else style="margin-top: 8px">
        <thead>
          <tr><th>标题</th><th>解析器</th><th>状态</th><th>页</th><th>切片</th><th>覆盖度</th><th></th></tr>
        </thead>
        <tbody>
          <tr v-for="a in assets" :key="a.id">
            <td>{{ a.title || a.filename || a.id }}</td>
            <td class="small">{{ a.parser || "—" }}</td>
            <td>
              <span class="chip" :class="statusChip(a.status)">{{ a.status }}</span>
              <span v-if="a.needs_review" class="chip amber" style="margin-left: 4px">待核验</span>
            </td>
            <td class="small">{{ a.page_count ?? "—" }}</td>
            <td class="small">{{ a.quality?.chunk_count ?? "—" }}</td>
            <td class="small">{{ a.quality?.coverage != null ? (a.quality.coverage * 100).toFixed(0) + "%" : "—" }}</td>
            <td><button class="btn-ghost btn-sm" @click="showDetail(a)">详情</button></td>
          </tr>
          <tr v-if="!assets.length">
            <td colspan="7" class="empty">暂无文档</td>
          </tr>
        </tbody>
      </table>
      <p class="hint" style="margin-top: 8px">
        parser 表示实际使用的解析器：pdf-native / python-docx / openpyxl / python-csv / text-native / pil-meta。
      </p>
    </div>
  </div>

  <div v-if="detail" class="card">
    <div class="spread">
      <h2>文档详情 · {{ detail.title }}</h2>
      <div class="row">
        <span class="small">核验人</span>
        <input v-model.trim="reviewer" style="width: 150px" />
        <button class="btn-ghost btn-sm" @click="review(true)">核验通过</button>
        <button class="btn-ghost btn-sm" @click="review(false)">退回补录</button>
      </div>
    </div>
    <div class="grid cols-4" style="margin-top: 10px">
      <div class="kpi"><div class="num accent">{{ detail.chunk_count }}</div><div class="label">证据切片</div></div>
      <div class="kpi"><div class="num accent">{{ detail.evidence_count }}</div><div class="label">证据记录</div></div>
      <div class="kpi"><div class="num" style="font-size: 16px">{{ detail.parser || "—" }}</div><div class="label">解析器</div></div>
      <div class="kpi">
        <div class="num" style="font-size: 16px">{{ detail.quality?.coverage != null ? (detail.quality.coverage * 100).toFixed(0) + "%" : "—" }}</div>
        <div class="label">文本覆盖度 · {{ detail.page_count ?? "—" }} 页</div>
      </div>
    </div>
    <p v-if="detail.parse_warnings?.length" class="hint" style="color: #b45309">
      解析告警：{{ detail.parse_warnings.join("；") }}
    </p>
    <table style="margin-top: 10px">
      <thead>
        <tr><th>#</th><th>类型</th><th>页/行</th><th>小节</th><th>定位</th><th>核验</th><th>内容预览</th></tr>
      </thead>
      <tbody>
        <tr v-for="c in detail.chunks" :key="c.id">
          <td class="small">{{ c.id.slice(-4) }}</td>
          <td class="small">{{ c.chunk_type }}</td>
          <td class="small">{{ c.page_no ?? c.locator?.sheet ?? "—" }}</td>
          <td class="small">{{ c.heading || "—" }}</td>
          <td class="small">{{ c.locator?.sheet ? `工作表「${c.locator.sheet}」第${c.locator.table_row_start}-${c.locator.table_row_end}行` : c.locator?.page ? `第${c.locator.page}页` : `第${c.locator?.line ?? "?"}行` }}</td>
          <td class="small">{{ c.review_status }}</td>
          <td class="small">{{ c.preview }}</td>
        </tr>
      </tbody>
    </table>
  </div>

  <div class="card">
    <h2>切片与证据说明</h2>
    <p class="hint">
      每个 chunk 都带 locator（文档标题 · 第 N 页 · 小节 / 工作表+行号），诊断报告与 MCP 检索结果中的每条证据都能回溯到原始位置；
      表格按“表头 + 每 5 行”切片，图片以图表说明字段作为可检索文本。当前为合成资料，页码与章节均为演示数据。
    </p>
  </div>
</template>
