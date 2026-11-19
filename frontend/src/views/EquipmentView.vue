<script setup lang="ts">
import { onMounted, reactive, ref } from "vue"
import { get, post, fmtTime } from "../api"

const rows = ref<any[]>([])
const error = ref("")
const loading = ref(true)
const saving = ref(false)
const selected = ref<any>(null)
const assetCount = ref<number | null>(null)

const form = reactive({
  code: "",
  name: "",
  model: "",
  manufacturer: "",
  location: "",
})

async function load() {
  loading.value = true
  error.value = ""
  try {
    rows.value = await get("/api/v1/equipment")
  } catch (e: any) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(load)

async function create() {
  if (!form.code || !form.name) {
    error.value = "设备编号与名称为必填项"
    return
  }
  saving.value = true
  error.value = ""
  try {
    await post("/api/v1/equipment", { ...form })
    form.code = ""
    form.name = ""
    form.model = ""
    form.manufacturer = ""
    form.location = ""
    await load()
  } catch (e: any) {
    error.value = e.message
  } finally {
    saving.value = false
  }
}

async function inspect(row: any) {
  selected.value = row
  assetCount.value = null
  try {
    const assets = await get(`/api/v1/assets?equipment_id=${encodeURIComponent(row.id)}`)
    assetCount.value = (assets || []).length
  } catch {
    assetCount.value = null
  }
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>

  <div class="grid cols-2">
    <div class="card">
      <h2>设备档案</h2>
      <p class="hint">MVP 只维护基础字段；真实项目应接入设备台账、位号与点检标准。</p>
      <div v-if="loading" class="empty">加载中…</div>
      <table v-else>
        <thead>
          <tr><th>编号</th><th>名称</th><th>型号</th><th>状态</th><th></th></tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.id">
            <td class="mono">{{ row.code }}</td>
            <td>{{ row.name }}</td>
            <td>{{ row.model || "—" }}</td>
            <td><span class="chip green">{{ row.status || "active" }}</span></td>
            <td><button class="btn-ghost btn-sm" @click="inspect(row)">查看</button></td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="5" class="empty">暂无设备</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <h2>新增设备</h2>
      <p class="hint">演示用合成设备：编号 EQ-CK6150，名称「数控车床 CK-6150（合成）」。</p>
      <div class="stack">
        <div class="grid cols-2">
          <div class="field">
            <label>设备编号 *</label>
            <input v-model.trim="form.code" placeholder="如 EQ-CK6150" />
          </div>
          <div class="field">
            <label>设备名称 *</label>
            <input v-model.trim="form.name" placeholder="如 数控车床 CK-6150（合成）" />
          </div>
          <div class="field">
            <label>型号</label>
            <input v-model.trim="form.model" placeholder="CK-6150" />
          </div>
          <div class="field">
            <label>制造厂商</label>
            <input v-model.trim="form.manufacturer" placeholder="—" />
          </div>
          <div class="field">
            <label>安装位置</label>
            <input v-model.trim="form.location" placeholder="如 一号车间 A-03" />
          </div>
        </div>
        <div class="row">
          <button class="btn-primary" :disabled="saving" @click="create">{{ saving ? "保存中…" : "保存设备" }}</button>
          <button class="btn-ghost" :disabled="loading" @click="load">刷新</button>
        </div>
      </div>
    </div>
  </div>

  <div v-if="selected" class="card">
    <div class="spread">
      <h2>设备详情 · {{ selected.name }}</h2>
      <button class="btn-ghost btn-sm" @click="selected = null">收起</button>
    </div>
    <div class="grid cols-3" style="margin-top: 12px">
      <div><div class="small">设备 ID</div><div class="mono">{{ selected.id }}</div></div>
      <div><div class="small">编号</div><div class="mono">{{ selected.code }}</div></div>
      <div><div class="small">型号</div><div>{{ selected.model || "—" }}</div></div>
      <div><div class="small">位置</div><div>{{ selected.location || "—" }}</div></div>
      <div><div class="small">关联文档</div><div>{{ assetCount ?? "—" }} 份</div></div>
      <div><div class="small">登记时间</div><div>{{ fmtTime(selected.created_at) }}</div></div>
    </div>
    <pre v-if="selected.props && Object.keys(selected.props).length" class="mono" style="background: #f8fafc; border: 1px solid var(--line); border-radius: 10px; padding: 12px; overflow: auto; margin-top: 12px">{{ JSON.stringify(selected.props, null, 2) }}</pre>
  </div>
</template>
