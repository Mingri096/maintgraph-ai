import { createRouter, createWebHistory } from "vue-router"

import DashboardView from "./views/DashboardView.vue"
import EquipmentView from "./views/EquipmentView.vue"
import AssetsView from "./views/AssetsView.vue"
import GraphView from "./views/GraphView.vue"
import DiagnosisView from "./views/DiagnosisView.vue"
import ReportView from "./views/ReportView.vue"
import WorkOrdersView from "./views/WorkOrdersView.vue"
import KnowledgeView from "./views/KnowledgeView.vue"
import EvaluationView from "./views/EvaluationView.vue"

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "dashboard", component: DashboardView, meta: { title: "工作台" } },
    { path: "/equipment", name: "equipment", component: EquipmentView, meta: { title: "设备档案" } },
    { path: "/assets", name: "assets", component: AssetsView, meta: { title: "知识资产管理" } },
    { path: "/graph", name: "graph", component: GraphView, meta: { title: "知识图谱" } },
    { path: "/diagnosis", name: "diagnosis", component: DiagnosisView, meta: { title: "故障诊断" } },
    { path: "/report/:runId?", name: "report", component: ReportView, meta: { title: "诊断报告" } },
    { path: "/workorders", name: "workorders", component: WorkOrdersView, meta: { title: "维修工单" } },
    { path: "/knowledge", name: "knowledge", component: KnowledgeView, meta: { title: "知识治理" } },
    { path: "/evaluation", name: "evaluation", component: EvaluationView, meta: { title: "评测中心" } },
  ],
})

router.afterEach((to) => {
  const title = (to.meta.title as string) || "机维智链"
  document.title = `${title} · 机维智链 MaintGraph AI`
})

export default router
