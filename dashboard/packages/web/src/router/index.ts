import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'dashboard',
      component: () => import('@/views/DashboardView.vue'),
      meta: { title: '总览', icon: 'Odometer' },
    },
    {
      path: '/agreement',
      name: 'agreement',
      component: () => import('@/views/AgreementView.vue'),
      meta: { title: '一致性分析', icon: 'ScaleToOriginal' },
    },
    {
      path: '/slots',
      name: 'slots',
      component: () => import('@/views/SlotsView.vue'),
      meta: { title: '对拍槽位', icon: 'List' },
    },
    {
      path: '/problems',
      name: 'problems',
      component: () => import('@/views/ProblemsView.vue'),
      meta: { title: '题目与语料', icon: 'Document' },
    },
    {
      path: '/fixes',
      name: 'fixes',
      component: () => import('@/views/FixesView.vue'),
      meta: { title: '语料修复', icon: 'Tools' },
    },
    {
      path: '/models',
      name: 'models',
      component: () => import('@/views/ModelStatsView.vue'),
      meta: { title: '模型', icon: 'DataAnalysis' },
    },
    {
      path: '/problems/:qid',
      name: 'detail',
      component: () => import('@/views/DetailView.vue'),
      meta: { title: '题目详情', hidden: true },
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
      meta: { hidden: true },
    },
  ],
})

router.beforeEach((to) => {
  const title = (to.meta.title as string) || '本地判题'
  document.title = `${title} - MCIBench 本地判题`
})

export default router
