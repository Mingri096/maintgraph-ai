<script setup lang="ts">
import { onMounted, ref } from "vue"
import { fmtTime, get, uploadAsset } from "../api"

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
    error.value = "请选择设备并选择要上传的手册文件（.txt/.md/.docx）"
    return
  }
  busy.value = true
  error.value = ""
  msg.value = ""
  try {
    const result = await uploadAsset(eqId.value, file, title.value || undefined)
    msg.value = `入库成功：${result.title || file.name}，切分 ${result.chunks ?? "—"} 个证据片段（doc ${result.document_id || result.id || "—"}）`
    title.value = ""
    if (fileInput.value) fileInput.value.value = ""
    await loadAssets()
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function showStatus(a: any) {
  try {
    detail.value = await get(`/api/v1/assets/${a.id}/status`)
  } catch (e: any) {
    error.value = e.message
  }
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>
  <div v-if="msg" class="banner ok" style="margin-bottom: 14px">{{ msg }}</div>

  <div class="grid cols-2">
    <div class="card">
      <h2>上传资料 · 入库</h2>
      <p class="hint">支持 txt / md / docx；按 sha256 幂等去重。上传后自动切分、建 FTS5 索引并生成 evidence 锚点。</p>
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
          <input v-model.trim="title" placeholder="如 CK-6150 合成操作与维护手册" />
        </div>
        <div class="field">
          <label>文件</label>
          <input ref="fileInput" type="file" accept=".txt,.md,.docx" />
        </div>
        <div class="row">
          <button class="btn-primary" :disabled="busy" @click="upload">{{ busy ? "上传中…" : "上传并入库" }}</button>
          <span class="small">演示可用 data/synthetic/manual_ck6150.txt</span>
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
          <tr><th>标题</th><th>状态</th><th>上传时间</th><th></th></tr>
        </thead>
        <tbody>
          <tr v-for="a in assets" :key="a.id">
            <td>{{ a.title || a.filename || a.id }}</td>
            <td><span class="chip green">{{ a.status || "ready" }}</span></td>
            <td class="small">{{ fmtTime(a.uploaded_at) }}</td>
            <td><button class="btn-ghost btn-sm" @click="showStatus(a)">状态</button></td>
          </tr>
          <tr v-if="!assets.length">
            <td colspan="4" class="empty">暂无文档</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>

  <div v-if="detail" class="card">
    <h2>文档状态 · {{ detail.title }}</h2>
    <div class="grid cols-4" style="margin-top: 10px">
      <div class="kpi"><div class="num accent">{{ detail.chunks }}</div><div class="label">证据切片</div></div>
      <div class="kpi"><div class="num accent">{{ detail.evidence }}</div><div class="label">证据记录</div></div>
      <div class="kpi"><div class="num" style="font-size: 16px">{{ detail.status }}</div><div class="label">处理状态</div></div>
      <div class="kpi"><div class="num" style="font-size: 16px">{{ fmtTime(detail.uploaded_at) }}</div><div class="label">上传时间</div></div>
    </div>
  </div>

  <div class="card">
    <h2>切片与证据说明</h2>
    <p class="hint">
      每个 chunk 都带 locator（文档标题 · 第 N 页 · 小节），诊断报告中的每条支持证据都能回溯到原始文档位置。
      当前为合成手册，页码与章节均为演示数据。
    </p>
  </div>
</template>
