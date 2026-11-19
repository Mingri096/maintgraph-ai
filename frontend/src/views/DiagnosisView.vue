<script setup lang="ts">
import { onMounted, reactive, ref } from "vue"
import { useRouter } from "vue-router"
import { fmtTime, get, post } from "../api"

const router = useRouter()
const equipment = ref<any[]>([])
const runs = ref<any[]>([])
const error = ref("")
const busy = ref(false)

const form = reactive({
  equipment_id: "",
  symptom_text: "",
  alarm_code: "",
  vibration: "",
  temperature: "",
  context: "",
})

onMounted(async () => {
  try {
    const [eq, rs] = await Promise.all([get("/api/v1/equipment"), get("/api/v1/diagnosis/runs")])
    equipment.value = eq || []
    runs.value = rs || []
    if (equipment.value.length) form.equipment_id = equipment.value[0].code || equipment.value[0].id
  } catch (e: any) {
    error.value = e.message
  }
})

function fillExample() {
  form.symptom_text = "加工时主轴异响，转速 1500 r/min 以上振动明显增大，振动 5.2 mm/s，出现 ALM-21 报警"
  form.alarm_code = "ALM-21"
  form.vibration = "5.2"
  form.temperature = "68"
  form.context = "连续车削 2 小时后出现，负载越大越明显"
}

function fillRefusalExample() {
  form.symptom_text = "设备刚开机有异响，运行几分钟后消失，没有报警和测量数据"
  form.alarm_code = ""
  form.vibration = ""
  form.temperature = ""
  form.context = ""
}

async function submit() {
  if (!form.equipment_id || !form.symptom_text.trim()) {
    error.value = "请选择设备并描述故障现象"
    return
  }
  busy.value = true
  error.value = ""
  try {
    const measurements: Record<string, string> = {}
    if (form.vibration.trim()) measurements["振动速度 mm/s"] = form.vibration.trim()
    if (form.temperature.trim()) measurements["温度 ℃"] = form.temperature.trim()
    const report = await post("/api/v1/diagnosis/runs", {
      equipment_id: form.equipment_id,
      symptom_text: form.symptom_text.trim(),
      alarm_code: form.alarm_code.trim() || null,
      measurements,
      operating_context: form.context.trim() || null,
    })
    router.push(`/report/${report.run_id}`)
  } catch (e: any) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

function statusChip(s: string) {
  return s === "sufficient" ? "green" : "amber"
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>

  <div class="grid cols-2">
    <div class="card">
      <h2>输入故障现象</h2>
      <p class="hint">系统只基于已入库证据推理；证据不足时会拒答并列出需要补充的信息。</p>
      <div class="stack">
        <div class="field">
          <label>设备</label>
          <select v-model="form.equipment_id">
            <option v-for="e in equipment" :key="e.id" :value="e.code || e.id">{{ e.name }}（{{ e.code }}）</option>
          </select>
        </div>
        <div class="field">
          <label>现象描述 *</label>
          <textarea v-model="form.symptom_text" placeholder="例如：加工时主轴异响，转速 1500 r/min 以上振动明显增大，振动 5.2 mm/s，出现 ALM-21 报警"></textarea>
          <div class="row">
            <button class="btn-ghost btn-sm" @click="fillExample">填入充分证据示例</button>
            <button class="btn-ghost btn-sm" @click="fillRefusalExample">填入证据不足示例</button>
          </div>
        </div>
        <div class="grid cols-3">
          <div class="field">
            <label>报警代码</label>
            <input v-model.trim="form.alarm_code" placeholder="ALM-21" />
          </div>
          <div class="field">
            <label>振动速度 (mm/s)</label>
            <input v-model.trim="form.vibration" placeholder="5.2" />
          </div>
          <div class="field">
            <label>温度 (℃)</label>
            <input v-model.trim="form.temperature" placeholder="68" />
          </div>
        </div>
        <div class="field">
          <label>工况补充</label>
          <input v-model.trim="form.context" placeholder="如：连续车削 2 小时后出现，负载越大越明显" />
        </div>
        <div class="row">
          <button class="btn-primary" :disabled="busy" @click="submit">{{ busy ? "推理中…" : "开始诊断" }}</button>
          <span class="small">四通道检索 + 加权评分 + Top-3 候选</span>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="spread">
        <h2>最近诊断</h2>
        <span class="chip gray">共 {{ runs.length }} 次</span>
      </div>
      <table>
        <thead><tr><th>运行</th><th>状态</th><th>时间</th><th></th></tr></thead>
        <tbody>
          <tr v-for="r in runs.slice(0, 12)" :key="r.id">
            <td class="mono">{{ r.id }}</td>
            <td><span class="chip" :class="statusChip(r.status)">{{ r.status }}</span></td>
            <td class="small">{{ fmtTime(r.created_at) }}</td>
            <td><RouterLink :to="`/report/${r.id}`" class="chip blue">查看</RouterLink></td>
          </tr>
          <tr v-if="!runs.length">
            <td colspan="4" class="empty">还没有诊断记录</td>
          </tr>
        </tbody>
      </table>
      <div class="banner info" style="margin-top: 14px">
        评分权重来自设计说明书 8.4：文本 0.30、案例 0.25、图谱 0.20、证据 0.25，并叠加风险惩罚 0.30。
      </div>
    </div>
  </div>
</template>
