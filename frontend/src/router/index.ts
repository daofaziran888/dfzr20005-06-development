import { createRouter, createWebHistory } from 'vue-router'

import OrganicAuditView from '@/views/OrganicAuditView.vue'
import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/organic-audit', name: 'organic-audit', component: OrganicAuditView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
