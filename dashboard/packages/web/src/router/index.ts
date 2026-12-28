import { createRouter, createWebHistory } from 'vue-router'
import { t } from '@/i18n'
import { refreshSession } from '@/session'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  scrollBehavior(to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    if (to.hash) return { el: to.hash, top: 88 }
    return { top: 0 }
  },
  routes: [
    {
      path: '/',
      name: 'introduction',
      component: () => import('@/views/IntroductionView.vue'),
      meta: { title: '平台介绍', hidden: true, layout: 'cover' },
    },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { title: '登录', hidden: true, layout: 'cover' },
    },
    {
      path: '/eval',
      name: 'eval',
      component: () => import('@/views/EvalView.vue'),
      meta: { title: '模型评测', icon: 'DataLine' },
    },
    {
      path: '/batch-metrics',
      name: 'batch-metrics',
      component: () => import('@/views/BatchMetricsView.vue'),
      meta: { title: '批次指标', icon: 'TrendCharts' },
    },
    {
      path: '/question-bank',
      name: 'question-bank',
      component: () => import('@/views/LabView.vue'),
      meta: { title: '题库管理', icon: 'Reading' },
    },
    {
      path: '/model-management',
      name: 'model-management',
      component: () => import('@/views/ModelManagementView.vue'),
      meta: { title: '模型管理', icon: 'Setting' },
    },
    {
      path: '/lab',
      redirect: to => to.query.qid != null
        ? { path: '/eval', query: { qid: to.query.qid } }
        : { path: to.query.tab === 'models' ? '/model-management' : '/question-bank', query: {} },
    },
    {
      // 已收藏的旧总览地址直接打开模型评测。
      path: '/dashboard',
      alias: '/legacy',
      redirect: '/eval',
    },
    {
      path: '/agreement',
      name: 'agreement',
      component: () => import('@/views/AgreementView.vue'),
      meta: { title: '一致性分析', icon: 'ScaleToOriginal', hidden: true },
    },
    {
      path: '/slots',
      name: 'slots',
      component: () => import('@/views/SlotsView.vue'),
      meta: { title: '对拍槽位', icon: 'List', hidden: true },
    },
    {
      path: '/problems',
      name: 'problems',
      component: () => import('@/views/ProblemsView.vue'),
      meta: { title: '题目与语料', icon: 'Document', hidden: true },
    },
    {
      path: '/fixes',
      name: 'fixes',
      component: () => import('@/views/FixesView.vue'),
      meta: { title: '语料修复', icon: 'Tools', hidden: true },
    },
    {
      path: '/models',
      name: 'models',
      component: () => import('@/views/ModelStatsView.vue'),
      meta: { title: '模型', icon: 'DataAnalysis', hidden: true },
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

router.beforeEach(async (to) => {
  const title = (to.meta.title as string) || '多语言代码质量评测'
  document.title = `${t(title)} - MCIBench`
  if (to.meta.layout === 'cover') return true   // public introduction and the login page
  const state = await refreshSession()
  if (state === 'denied' || (import.meta.env.VITE_SHOWCASE === '1' && state !== 'ok')) return { path: '/login', query: { next: to.fullPath } }
  return true
})

export default router
