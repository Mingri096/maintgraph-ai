<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { get } from "../api"

const equipment = ref<any[]>([])
const eqId = ref("")
const hops = ref(2)
const graph = ref<any>(null)
const error = ref("")
const loading = ref(false)

const TYPE_COLOR: Record<string, string> = {
  Equipment: "#0ea5a4",
  Component: "#2563eb",
  Symptom: "#d97706",
  FaultMode: "#dc2626",
  Cause: "#7c3aed",
  MaintenanceAction: "#16a34a",
  Tool: "#64748b",
  SparePart: "#64748b",
  Parameter: "#0891b2",
  RepairCase: "#db2777",
  Document: "#94a3b8",
  Evidence: "#94a3b8",
  Standard: "#94a3b8",
  SkillTemplate: "#94a3b8",
}

async function load() {
  if (!eqId.value) return
  loading.value = true
  error.value = ""
  try {
    graph.value = await get(`/api/v1/graph/equipment/${encodeURIComponent(eqId.value)}?max_hops=${hops.value}`)
  } catch (e: any) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    equipment.value = await get("/api/v1/equipment")
    if (equipment.value.length) {
      eqId.value = equipment.value[0].id
      await load()
    }
  } catch (e: any) {
    error.value = e.message
  }
})

watch([eqId, hops], load)

const W = 760
const H = 440

const positioned = computed(() => {
  const nodes = graph.value?.nodes || []
  const centerIndex = nodes.findIndex((n: any) => n.type === "Equipment")
  const center = centerIndex >= 0 ? nodes[centerIndex] : null
  const others = nodes.filter((n: any) => n !== center)
  const byHop: Record<number, any[]> = {}
  for (const n of others) {
    const h = Math.max(1, Math.min(3, n.hop || 1))
    ;(byHop[h] ||= []).push(n)
  }
  const pos: Record<string, { x: number; y: number }> = {}
  if (center) pos[center.id] = { x: W / 2, y: H / 2 }
  for (const [h, list] of Object.entries(byHop)) {
    const radius = 70 + Number(h) * 78
    list.forEach((n, i) => {
      const angle = (i / list.length) * Math.PI * 2 - Math.PI / 2 + Number(h) * 0.35
      pos[n.id] = { x: W / 2 + Math.cos(angle) * radius, y: H / 2 + Math.sin(angle) * radius }
    })
  }
  return { nodes, pos, center }
})

const typesPresent = computed(() => {
  const set = new Set<string>()
  for (const n of graph.value?.nodes || []) set.add(n.type)
  return Array.from(set)
})

function color(t: string) {
  return TYPE_COLOR[t] || "#64748b"
}
</script>

<template>
  <div v-if="error" class="error">{{ error }}</div>

  <div class="card">
    <div class="spread">
      <div>
        <h2>设备知识图谱（2 跳 BFS）</h2>
        <p class="hint">实体与关系均来自本体 seed，关系带证据引用；正式区实体必须具备 SUPPORTED_BY 证据。</p>
      </div>
      <div class="row">
        <select v-model="eqId" style="width: auto; min-width: 200px">
          <option v-for="e in equipment" :key="e.id" :value="e.id">{{ e.name }}</option>
        </select>
        <select v-model.number="hops" style="width: auto">
          <option :value="1">1 跳</option>
          <option :value="2">2 跳</option>
          <option :value="3">3 跳</option>
        </select>
        <button class="btn-ghost btn-sm" :disabled="loading" @click="load">{{ loading ? "加载中…" : "刷新" }}</button>
      </div>
    </div>

    <div class="row" style="margin-top: 14px">
      <span class="chip teal">节点 {{ graph?.nodes?.length ?? 0 }}</span>
      <span class="chip blue">关系 {{ graph?.edges?.length ?? 0 }}</span>
      <span class="chip gray">最大跳数 {{ graph?.max_hops ?? hops }}</span>
    </div>

    <div class="graph-legend" style="margin-top: 12px">
      <span v-for="t in typesPresent" :key="t" class="row" style="gap: 6px">
        <i :style="{ width: '9px', height: '9px', borderRadius: '50%', background: color(t), display: 'inline-block' }"></i>{{ t }}
      </span>
    </div>

    <svg v-if="graph" class="graph-svg" :viewBox="`0 0 ${W} ${H}`" style="margin-top: 12px">
      <g>
        <line
          v-for="edge in graph.edges"
          :key="edge.id"
          :x1="positioned.pos[edge.from]?.x"
          :y1="positioned.pos[edge.from]?.y"
          :x2="positioned.pos[edge.to]?.x"
          :y2="positioned.pos[edge.to]?.y"
          stroke="#cbd5e1"
          stroke-width="1.2"
        />
      </g>
      <g v-for="n in positioned.nodes" :key="n.id">
        <circle
          :cx="positioned.pos[n.id]?.x"
          :cy="positioned.pos[n.id]?.y"
          :r="n.type === 'Equipment' ? 22 : 12"
          :fill="color(n.type)"
          fill-opacity="0.92"
          stroke="#fff"
          stroke-width="2"
        />
        <text
          :x="positioned.pos[n.id]?.x"
          :y="(positioned.pos[n.id]?.y || 0) + (n.type === 'Equipment' ? 38 : 26)"
          text-anchor="middle"
          font-size="10.5"
          fill="#334155"
        >{{ n.name }}</text>
      </g>
      <text x="14" y="24" font-size="11" fill="#94a3b8">中心：设备 → 部件/症状 → 故障模式/原因 → 措施/工具/备件</text>
    </svg>

    <div v-if="!graph" class="empty">选择设备后加载图谱</div>
  </div>

  <div class="grid cols-2">
    <div class="card">
      <h2>节点</h2>
      <table>
        <thead><tr><th>名称</th><th>类型</th><th>跳数</th><th>证据</th></tr></thead>
        <tbody>
          <tr v-for="n in graph?.nodes || []" :key="n.id">
            <td>{{ n.name }}</td>
            <td><span class="tag" :style="{ background: color(n.type) + '22', color: color(n.type) }">{{ n.type }}</span></td>
            <td class="num-cell">{{ n.hop }}</td>
            <td class="num-cell">{{ (n.evidence_ids || []).length }}</td>
          </tr>
          <tr v-if="!graph?.nodes?.length"><td colspan="4" class="empty">暂无节点</td></tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <h2>关系</h2>
      <table>
        <thead><tr><th>类型</th><th>起点</th><th>终点</th><th>证据</th></tr></thead>
        <tbody>
          <tr v-for="edge in graph?.edges || []" :key="edge.id">
            <td class="mono">{{ edge.type }}</td>
            <td class="mono">{{ edge.from }}</td>
            <td class="mono">{{ edge.to }}</td>
            <td class="num-cell">{{ (edge.evidence_ids || []).length }}</td>
          </tr>
          <tr v-if="!graph?.edges?.length"><td colspan="4" class="empty">暂无关系</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
