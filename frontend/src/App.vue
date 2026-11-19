<script setup lang="ts">
import { onMounted, ref } from "vue"
import { RouterLink, RouterView, useRoute } from "vue-router"
import { get } from "./api"

const route = useRoute()
const meta = ref<any>(null)
const online = ref(true)

const nav = [
  { to: "/", label: "工作台", icon: "▣" },
  { to: "/equipment", label: "设备档案", icon: "▤" },
  { to: "/assets", label: "知识资产", icon: "▥" },
  { to: "/graph", label: "知识图谱", icon: "◎" },
  { to: "/diagnosis", label: "故障诊断", icon: "◇" },
  { to: "/report", label: "诊断报告", icon: "▦" },
  { to: "/workorders", label: "维修工单", icon: "✎" },
  { to: "/knowledge", label: "知识治理", icon: "⇄" },
  { to: "/evaluation", label: "评测中心", icon: "∑" },
]

onMounted(async () => {
  try {
    meta.value = await get("/api/v1/meta")
    online.value = true
  } catch {
    online.value = false
  }
})

function isActive(to: string) {
  if (to === "/") return route.path === "/"
  return route.path.startsWith(to)
}
</script>

<template>
  <div class="shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="logo">机</div>
        <div>
          <strong>机维智链</strong>
          <small>MaintGraph AI</small>
        </div>
      </div>

      <nav class="nav">
        <RouterLink v-for="item in nav" :key="item.to" :to="item.to" :class="{ active: isActive(item.to) }">
          <span class="ico">{{ item.icon }}</span>
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div class="sidefoot">
        <div><b>知识版本</b> {{ meta?.knowledge_version || "—" }}</div>
        <div><b>LLM 归纳</b> {{ meta?.llm_enabled ? "已启用" : "未配置（模板模式）" }}</div>
        <div style="margin-top: 8px; color: #475569">合成数据 Demo · v0.1.0</div>
      </div>
    </aside>

    <main class="main">
      <div class="topbar">
        <div>
          <h1>{{ route.meta.title }}</h1>
          <div class="sub">多模态设备资料 → 可追溯知识图谱 → 证据驱动诊断 → 人工审核知识治理</div>
        </div>
        <div class="meta-chips">
          <span class="chip" :class="online ? 'green' : 'red'">
            <i style="width: 7px; height: 7px; border-radius: 50%; background: currentColor; display: inline-block"></i>
            {{ online ? "知识服务在线" : "知识服务离线" }}
          </span>
          <span class="chip blue">AI 辅助，不替代规程</span>
        </div>
      </div>

      <RouterView />
    </main>
  </div>
</template>
