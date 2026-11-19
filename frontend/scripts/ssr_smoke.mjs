// SSR 冒烟：用 Vite 的 SSR 加载器编译每个页面并渲染一次，
// 用于发现模板/运行时错误（不依赖浏览器、不请求后端）。
// 用法：node scripts/ssr_smoke.mjs
import { createServer } from "vite"
import { createSSRApp } from "vue"
import { renderToString } from "@vue/server-renderer"
import { createRouter, createMemoryHistory } from "vue-router"

const pages = [
  ["src/views/DashboardView.vue", "/"],
  ["src/views/EquipmentView.vue", "/equipment"],
  ["src/views/AssetsView.vue", "/assets"],
  ["src/views/GraphView.vue", "/graph"],
  ["src/views/DiagnosisView.vue", "/diagnosis"],
  ["src/views/ReportView.vue", "/report"],
  ["src/views/WorkOrdersView.vue", "/workorders"],
  ["src/views/KnowledgeView.vue", "/knowledge"],
  ["src/views/EvaluationView.vue", "/evaluation"],
]

const server = await createServer({ server: { middlewareMode: true }, appType: "custom", logLevel: "error" })
let failed = 0
try {
  for (const [file, path] of pages) {
    try {
      const mod = await server.ssrLoadModule(file)
      const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:rest(.*)*", component: { template: "<div/>" } }],
      })
      const app = createSSRApp(mod.default)
      app.use(router)
      await router.push(path)
      const html = await renderToString(app)
      console.log(`ok   ${file}  (${html.length} chars)`)
    } catch (e) {
      failed += 1
      console.log(`FAIL ${file}: ${e.message}`)
      if (e.stack) console.log(e.stack.split("\n").slice(0, 6).join("\n"))
    }
  }
} finally {
  await server.close()
}
process.exit(failed ? 1 : 0)
