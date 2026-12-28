<script setup lang="ts">
const showcase = import.meta.env.VITE_SHOWCASE === '1'
import { t } from '@/i18n'
import ReferenceSummary from '@/components/ReferenceSummary.vue'
import * as echarts from 'echarts'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  getBatchMetrics,
  getBehaviorMatrix,
  getTransCase,
  getTransDetail,
  listBatchQids,
  listEvalBatches,
  type BatchMetrics,
  type BehaviorMatrix,
  type EvalBatchSummary,
} from '@/api/eval'

const batches = ref<EvalBatchSummary[]>([])
const current = ref('')
const metrics = ref<BatchMetrics | null>(null)
const err = ref('')
const loading = ref(false)
const activeModel = ref('')

const barEl = ref<HTMLDivElement>()
const stackEl = ref<HTMLDivElement>()
const langEl = ref<HTMLDivElement>()
const heatEl = ref<HTMLDivElement>()

// 判题器内部的 key -> 显示名（翻译语言对热力图用）
const LANG_LABEL: Record<string, string> = {
  c: 'C', cpp: 'C++', csharp: 'C#', golang: 'Golang', java: 'Java',
  javascript: 'JavaScript', python3: 'Python3', rust: 'Rust',
  cangjie: 'Cangjie', arkts: 'ArkTS',
}
const LANG_ORDER = ['C', 'C++', 'C#', 'Golang', 'Java', 'JavaScript', 'Python3', 'Rust', 'Cangjie', 'ArkTS']


// 行为相似性：选一道题，看每个模型 5 个候选之间的一致性
const qids = ref<number[]>([])
const readyQids = ref<number[]>([])
const qid = ref<number | null>(null)
const behavior = ref<BehaviorMatrix | null>(null)
const behaviorState = ref<'idle' | 'queued' | 'running' | 'done' | 'error'>('idle')
const behaviorMsg = ref('')
let pollTimer: ReturnType<typeof setTimeout> | undefined
let revision = 0
let detailRevision = 0

const activeQids = ref<number[]>([])
const runningQid = ref<number | null>(null)
const behaviorBusy = ref(false)
const progress = ref({ done: 0, total: 0, ahead: 0 })
const inQueue = computed(() => ['queued', 'running'].includes(behaviorState.value))
const recent = (batch: string) => 'matrix-qid:' + batch
let behaviorRequest = 0

function updateLists(data: { ready?: number[]; active?: number[]; running?: number | null }) {
  if (data.ready) readyQids.value = data.ready
  if (data.active) activeQids.value = data.active
  runningQid.value = data.running ?? null
}
function matrixLabel(q: number) {
  const suffix = runningQid.value === q ? ' · ' + t('正在计算') : activeQids.value.includes(q) ? ' · ' + t('排队中') : readyQids.value.includes(q) ? ' ✓' : ''
  return 'q' + q + suffix
}

async function loadQids(batch: string) {
  readyQids.value = []
  activeQids.value = []
  runningQid.value = null
  qids.value = []
  qid.value = null
  behavior.value = null
  behaviorState.value = 'idle'
  const request = revision
  try {
    const res = await listBatchQids(batch)
    if (request !== revision) return
    const verified = metrics.value?.reference_sources
    qids.value = verified ? [...new Set(verified.map(r => r.qid))] : res.data.data || []
    updateLists(res.data)
    if (!isTrans.value && (metrics.value?.samples ?? 0) > 1) {
      const target = [Number(route.query.qid), Number(sessionStorage.getItem(recent(batch))), readyQids.value[0], qids.value[0]]
        .find((q): q is number => q != null && qids.value.includes(q))
      if (target) await pickQid(target)
      if (request === revision && route.hash === '#behavior-matrix') {
        await nextTick()
        document.getElementById('behavior-matrix')?.scrollIntoView({ block: 'start' })
      }
    }
  } catch (e: any) {
    if (request === revision) err.value = e?.response?.data?.error || e?.message || String(e)
  }
}

async function fetchBehavior(action: 'read' | 'compute' | 'replay' = 'read') {
  const batch = current.value
  const question = qid.value
  if (!batch || !question) return
  const request = ++behaviorRequest
  const page = revision
  const valid = () => page === revision && request === behaviorRequest && question === qid.value
  clearTimeout(pollTimer)
  behaviorBusy.value = true
  behaviorMsg.value = ''
  try {
    const { data } = await getBehaviorMatrix(batch, question, action)
    if (!valid()) return
    updateLists(data)
    if (data.data) {
      behavior.value = data.data
      if (!readyQids.value.includes(question)) readyQids.value.push(question)
    }
    progress.value = { done: data.completed ?? 0, total: data.total ?? 0, ahead: data.ahead ?? 0 }
    behaviorState.value = data.status === 'failed' ? 'error' : data.status
    behaviorMsg.value = data.message || ''
    if (inQueue.value) pollTimer = setTimeout(() => void fetchBehavior(), 15000)
  } catch (e: any) {
    if (!valid()) return
    behaviorState.value = 'error'
    behaviorMsg.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    if (valid()) behaviorBusy.value = false
  }
}

async function pickQid(val: number) {
  clearTimeout(pollTimer)
  ++behaviorRequest
  qid.value = val
  sessionStorage.setItem(recent(current.value), String(val))
  behavior.value = null
  behaviorBusy.value = false
  behaviorState.value = 'idle'
  behaviorMsg.value = ''
  if (showcase || readyQids.value.includes(val)) await fetchBehavior()
}

const COLORS = { pass1: '#8ba0fa', passN: '#67c23a', correct: '#67c23a', wrong: '#f56c6c', unstable: '#e6a23c' }

/** 翻译批次：metrics 里是 {task:'trans', src, targets, models[m].pairs} */
const isTrans = computed(() => (metrics.value as any)?.task === 'trans')

// 翻译详情：某题的源程序 / 译文 / 判题结果
const transQid = ref<number | null>(null)
const transModel = ref('')
// 全语言对批次里，同一道题有多个源语言，详情页要能切
const transSrc = ref('')
const transDetail = ref<any>(null)
const transLoading = ref(false)
// 语言对选择：key = "<tgt>#<attempt>"，比一排标签更好点
const activeKey = ref<string>('')
// 失败用例明细（按需请求，可能要几十秒）
const caseDetail = ref<any>(null)
const caseLoading = ref(false)
const caseError = ref('')

/** 当前槽位（源/目标/候选）的失败明细 */
async function loadCaseDetail() {
  const d = transDetail.value
  const code = activeCode.value
  if (!d || !code) return
  caseLoading.value = true
  caseError.value = ''
  caseDetail.value = null
  try {
    caseDetail.value = (await getTransCase(
      current.value, d.qid, d.src, code.label, code.attempt, transModel.value || undefined,
    )).data
  } catch (e: any) {
    caseError.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    caseLoading.value = false
  }
}

/** 源码/译文行级 diff */
function lineDiff(a: string, b: string) {
  const A = a.split('\n')
  const B = b.split('\n')
  if (A.length > 1200 || B.length > 1200) return []
  const n = A.length, m = B.length
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i]![j] = A[i] === B[j] ? dp[i + 1]![j + 1]! + 1 : Math.max(dp[i + 1]![j]!, dp[i]![j + 1]!)
    }
  }
  const out: { type: 'same' | 'add' | 'del'; text: string }[] = []
  let i = 0, j = 0
  while (i < n && j < m) {
    if (A[i] === B[j]) { out.push({ type: 'same', text: A[i]! }); i++; j++ }
    else if (dp[i + 1]![j]! >= dp[i]![j + 1]!) { out.push({ type: 'del', text: A[i]! }); i++ }
    else { out.push({ type: 'add', text: B[j]! }); j++ }
  }
  while (i < n) out.push({ type: 'del', text: A[i++]! })
  while (j < m) out.push({ type: 'add', text: B[j++]! })
  return out
}

// 切换语言对时清掉上一个槽位的失败明细
watch(activeKey, () => {
  caseDetail.value = null
  caseError.value = ''
})

const codeDiff = computed(() => {
  const c = activeCode.value
  if (!c) return []
  return lineDiff(c.source_code || '', c.code || '')
})

const diffStats = computed(() => {
  let add = 0, del = 0
  for (const op of codeDiff.value) {
    if (op.type === 'add') add++
    else if (op.type === 'del') del++
  }
  return { add, del }
})

async function loadTransDetail(qid: number) {
  if (!current.value || !qid) return
  const request = ++detailRevision
  transLoading.value = true
  activeKey.value = ''
  try {
    const known = metrics.value?.reference_sources
    if (known && !known.some(r => r.qid === qid && r.src === transSrc.value)) transSrc.value = ''
    err.value = ''
    const detail = (await getTransDetail(current.value, qid, transModel.value || undefined,
      transSrc.value || undefined)).data
    if (request !== detailRevision) return
    transDetail.value = detail
    if (transDetail.value?.src) transSrc.value = transDetail.value.src
    const first = transDetail.value?.targets?.[0]?.attempts?.[0]
    if (first) activeKey.value = `${transDetail.value.targets[0].key}#${first.attempt}`
  } catch (e: any) {
    if (request !== detailRevision) return
    transDetail.value = null
    err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    if (request === detailRevision) transLoading.value = false
  }
}

/** 所有 (目标语言, 候选) 组合，给下拉框用 */
const pairOptions = computed(() => {
  const d = transDetail.value
  const out: { key: string; label: string; ok: boolean; color: string }[] = []
  if (!d) return out
  for (const tgt of d.targets || []) {
    for (const a of tgt.attempts || []) {
      const ok = a.status === 'Accepted'
      const status = a.status ? ` · ${a.status}` : ''
      out.push({
        key: `${tgt.key}#${a.attempt}`,
        label: `${d.src} → ${tgt.label} · #${a.attempt}${status}`,
        ok,
        // 绿=通过、红=没通过（编译错误/WA/TLE 都算红）
        color: ok ? '#67c23a' : '#f56c6c',
      })
    }
  }
  return out
})

const activeCode = computed(() => {
  const d = transDetail.value
  if (!d || !activeKey.value) return null
  const [key, attemptStr] = activeKey.value.split('#')
  const tgt = (d.targets || []).find((t: any) => t.key === key)
  const att = tgt?.attempts?.find((a: any) => a.attempt === Number(attemptStr))
  return att ? { ...att, label: tgt.label, tgtKey: key } : null
})

const sharedSource = computed(() => metrics.value?.source_mode === 'verified_reference')
const currentReference = computed(() => metrics.value?.reference_sources?.find(
  r => r.qid === transDetail.value?.qid && r.src === transDetail.value?.src))

const transRows = computed(() => {
  const out: any[] = []
  const m = metrics.value as any
  if (!m?.models) return out
  for (const [model, v] of Object.entries<any>(m.models)) {
    for (const [pair, row] of Object.entries<any>(v.pairs || {})) {
      out.push({ model, pair, ...row })
    }
  }
  // 按语言顺序排：先源语言、再目标语言，读表时不会跳来跳去
  const idx = (k: string) => LANG_ORDER.indexOf(LANG_LABEL[k] || k)
  return out.sort((a: any, b: any) => (idx(a.src) - idx(b.src)) || (idx(a.tgt) - idx(b.tgt)))
})

function rows() {
  if (!metrics.value) return []
  return Object.entries(metrics.value.models).map(([m, v]) => ({ model: m, ...v }))
}

/** pass@1 vs pass@N：单次能过 vs 多次总有一次能过 */
function drawBar() {
  if (!barEl.value) return
  const ch = echarts.getInstanceByDom(barEl.value) || echarts.init(barEl.value)
  const data = rows()
  ch.setOption({
    textStyle: { fontFamily: getComputedStyle(document.body).fontFamily, fontSize: 12 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v: any) => `${(Number(v) * 100).toFixed(1)}%` },
    legend: { bottom: 0, textStyle: { fontSize: 12 } },
    grid: { left: 60, right: 24, top: 24, bottom: 82 },
    xAxis: { type: 'category', data: data.map((d) => d.model), axisLabel: { fontSize: 12, rotate: 25, width: 145, overflow: 'truncate' } },
    yAxis: { type: 'value', max: 1, axisLabel: { fontSize: 12, formatter: (v: any) => `${Math.round(v * 100)}%` } },
    series: [
      { name: 'pass@1', type: 'bar', data: data.map((d) => d.pass1), itemStyle: { color: COLORS.pass1, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 40 },
      { name: `pass@${metrics.value?.samples}`, type: 'bar', data: data.map((d) => d.passN_rate), itemStyle: { color: COLORS.passN, borderRadius: [3, 3, 0, 0] }, barMaxWidth: 40 },
    ],
  }, true)
}

/** 稳定性分布：全过 / 不稳定 / 全不过 */
function drawStack() {
  if (!stackEl.value) return
  const ch = echarts.getInstanceByDom(stackEl.value) || echarts.init(stackEl.value)
  const data = rows()
  ch.setOption({
    textStyle: { fontFamily: getComputedStyle(document.body).fontFamily, fontSize: 12 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { bottom: 0, textStyle: { fontSize: 12 } },
    grid: { left: 60, right: 24, top: 24, bottom: 82 },
    xAxis: { type: 'category', data: data.map((d) => d.model), axisLabel: { fontSize: 12, rotate: 25, width: 145, overflow: 'truncate' } },
    yAxis: { type: 'value', axisLabel: { fontSize: 12 } },
    series: [
      { name: t('全过'), type: 'bar', stack: 's', data: data.map((d) => d.all_correct), itemStyle: { color: COLORS.correct } },
      { name: t('不稳定'), type: 'bar', stack: 's', data: data.map((d) => d.unstable), itemStyle: { color: COLORS.unstable } },
      { name: t('全不过'), type: 'bar', stack: 's', data: data.map((d) => d.all_wrong), itemStyle: { color: COLORS.wrong } },
    ],
  }, true)
}

/** 候选间相似度 → 颜色（1 绿色，0.5 黄色，0 红） */
function simColor(v: number) {
  const t = Math.max(0, Math.min(1, v))
  const r = Math.round(245 - 145 * t)
  const g = Math.round(108 + 110 * t)
  return `rgb(${r},${g},108)`
}

/** 选中模型的按语言 pass@1 / pass@N */
function drawLang() {
  if (!langEl.value) return
  const m = metrics.value?.models[activeModel.value]
  if (!m) return
  const ch = echarts.getInstanceByDom(langEl.value) || echarts.init(langEl.value)
  const langs = Object.entries(m.per_lang || {}).sort(([a], [b]) => a.localeCompare(b))
  ch.setOption({
    textStyle: { fontFamily: getComputedStyle(document.body).fontFamily, fontSize: 12 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v: any) => `${(Number(v) * 100).toFixed(1)}%` },
    grid: { left: 60, right: 24, top: 24, bottom: 40 },
    xAxis: { type: 'category', data: langs.map(([label]) => label), axisLabel: { fontSize: 12 } },
    yAxis: { type: 'value', max: 1, axisLabel: { fontSize: 12, formatter: (v: any) => `${Math.round(v * 100)}%` } },
    legend: { bottom: 0, textStyle: { fontSize: 12 } },
    series: [
      {
        name: 'pass@1',
        type: 'bar',
        data: langs.map(([, stats]) => stats.pass1),
        itemStyle: { color: COLORS.pass1, borderRadius: [3, 3, 0, 0] },
        barMaxWidth: 26,
      },
      {
        name: `pass@${metrics.value?.samples}`,
        type: 'bar',
        data: langs.map(([, stats]) => stats.passN_rate),
        itemStyle: { color: COLORS.passN, borderRadius: [3, 3, 0, 0] },
        barMaxWidth: 26,
      },
    ],
  }, true)
}

/** 翻译批次：源语言 × 目标语言的 pass@1 热力图（对齐原版 dashboard 的风格） */
function drawHeat() {
  if (!heatEl.value) return
  const m = metrics.value as any
  const model = transModel.value || Object.keys(m?.models || {})[0]
  const pairs = model ? (m?.models?.[model]?.pairs || {}) : {}
  const rows: string[] = []
  const cols: string[] = []
  const cell = new Map<string, number>()
  for (const [key, v] of Object.entries<any>(pairs)) {
    const s = LANG_LABEL[v.src] || v.src
    const t = LANG_LABEL[v.tgt] || v.tgt
    if (!rows.includes(s)) rows.push(s)
    if (!cols.includes(t)) cols.push(t)
    cell.set(s + '->' + t, Number(v.pass1))
  }
  const order = (list: string[]) => list.sort((a, b) => LANG_ORDER.indexOf(a) - LANG_ORDER.indexOf(b))
  order(rows); order(cols)
  const data: any[] = []
  rows.forEach((s, yi) => cols.forEach((t, xi) => {
    const v = cell.get(s + '->' + t)
    data.push({ value: [xi, yi, v == null ? null : v], itemStyle: v == null ? { color: '#f2f3f5' } : undefined })
  }))
  const ch = echarts.getInstanceByDom(heatEl.value) || echarts.init(heatEl.value)
  ch.setOption({
    textStyle: { fontFamily: getComputedStyle(document.body).fontFamily, fontSize: 12 },
    tooltip: {
      formatter: (p: any) => {
        const v = p.data.value[2]
        return `${rows[p.data.value[1]]} → ${cols[p.data.value[0]]}<br/>` +
          (v == null ? '无数据' : 'pass@1 ' + (Number(v) * 100).toFixed(1) + '%')
      },
    },
    grid: { left: 90, right: 30, top: 20, bottom: 70 },
    xAxis: { type: 'category', data: cols, splitArea: { show: true }, axisLabel: { fontSize: 12 } },
    yAxis: { type: 'category', data: rows, splitArea: { show: true }, axisLabel: { fontSize: 12 } },
    visualMap: {
      min: 0, max: 1, calculable: true, orient: 'horizontal', left: 'center', bottom: 6,
      inRange: { color: ['#f56c6c', '#fdd49e', '#faf7d0', '#cdebcd', '#67c23a'] },
      text: ['100%', '0%'], textStyle: { fontSize: 12 },
    },
    series: [{
      type: 'heatmap',
      data,
      label: {
        show: true,
        formatter: (p: any) => (p.data.value[2] == null ? '—' : (Number(p.data.value[2]) * 100).toFixed(0) + '%'),
        fontSize: 12,
      },
      emphasis: { itemStyle: { shadowBlur: 6, shadowColor: 'rgba(0,0,0,.25)' } },
    }],
  }, true)
}

function drawAll() {
  // 翻译批次的指标形状不同（按语言对）：画 pass@1 热力图，不画生成那几张图
  if (isTrans.value) {
    drawHeat()
    return
  }
  drawBar()
  drawStack()
  drawLang()
}

const charts = [barEl, stackEl, langEl, heatEl]
function onResize() {
  for (const el of charts) {
    if (el.value?.clientWidth) echarts.getInstanceByDom(el.value)?.resize()
  }
}
function releaseCharts() {
  for (const el of charts) {
    if (el.value) echarts.getInstanceByDom(el.value)?.dispose()
  }
}

async function load(batch: string) {
  const request = ++revision
  ++detailRevision
  if (pollTimer) clearTimeout(pollTimer)
  releaseCharts()
  transSrc.value = ''
  transQid.value = null
  transDetail.value = null
  transLoading.value = false
  activeKey.value = ''
  behavior.value = null
  err.value = ''
  metrics.value = null
  current.value = batch
  if (!batch) return
  loading.value = true
  try {
    const result = (await getBatchMetrics(batch)).data
    if (request !== revision) return
    metrics.value = result
    const first = Object.keys(metrics.value.models)[0]
    activeModel.value = first || ''
    if (isTrans.value) transModel.value = first || ''
    await nextTick()
    if (request !== revision) return
    drawAll()
    await loadQids(batch)
    if (request !== revision) return
    const firstQuestion = qids.value[0]
    if (isTrans.value && firstQuestion != null) {
      transQid.value = firstQuestion
      await loadTransDetail(firstQuestion)
    }
  } catch (e: any) {
    if (request === revision) err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    if (request === revision) loading.value = false
  }
}

async function pickModel(m: string) {
  activeModel.value = m
  await nextTick()
  drawLang()
}

const route = useRoute()

async function refreshBatches() {
  const request = revision
  try {
    const list = (await listEvalBatches()).data.data || []
    if (request !== revision) return
    batches.value = list
    // 从「模型评测」点进来时带 ?batch=xxx，直接选中它
    const q = current.value || String(route.query.batch || '')
    const target = batches.value.find((b) => b.batch === q) || batches.value[0]
    if (target) await load(target.batch)
  } catch (e: any) {
    err.value = e?.message || String(e)
  }
}

onMounted(() => {
  window.addEventListener('resize', onResize)
  void refreshBatches()
})
onBeforeUnmount(() => {
  ++revision
  ++detailRevision
  if (pollTimer) clearTimeout(pollTimer)
  window.removeEventListener('resize', onResize)
  releaseCharts()
})
</script>

<template>
  <div v-loading="loading">
    <el-alert v-if="err" type="error" :title="err" :closable="false" show-icon style="margin-bottom:12px" />

    <el-card shadow="never" style="margin-bottom:14px">
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
        <label class="batch-title" for="metrics-batch">{{ t('选择批次') }}</label>
        <el-select id="metrics-batch" v-model="current" style="width:min(320px,100%)" @change="load">
          <el-option v-for="b in batches" :key="b.batch"
                     :label="b.batch + (b.task === 'trans' ? ' · ' + t('翻译') : '')" :value="b.batch" />
        </el-select>
        <el-tag v-if="metrics" size="small">{{ metrics.samples }} {{ t('个候选') }}</el-tag>
        <span v-if="metrics && !isTrans" style="color:var(--text-secondary);font-size:var(--font-help)">{{ t('单次采样不展示行为矩阵，多次采样可按题查看。') }}</span>
        <el-button style="margin-left:auto" :loading="loading" @click="refreshBatches">{{ t('刷新') }}</el-button>
      </div>
    </el-card>

    <template v-if="metrics">
      <el-alert v-if="metrics.gapfill?.view_mode === 'substitute-demo'" type="warning" :closable="false" show-icon style="margin-bottom:14px"
                :title="metrics.gapfill?.note || t('含其他模型生成的示例，仅供演示')">
        <div v-if="metrics.substitute?.counts" style="font-size:12px">
          代写明细（按原模型槽位）：
          <span v-for="(n, m) in metrics.substitute.counts" :key="m" style="margin-right:10px">{{ m }} {{ n }} 条</span>
        </div>
        <div style="font-size:12px">
          judged {{ metrics.counts?.judged }} / {{ metrics.counts?.target }} · generated {{ metrics.counts?.generated }} · missing {{ metrics.counts?.missing }} · judge_failed {{ metrics.counts?.judge_failed }}
        </div>
      </el-alert>
      <el-alert v-else-if="metrics.gapfill?.view_mode === 'original-model-patched'" type="info" :closable="false" show-icon style="margin-bottom:14px"
                :title="metrics.gapfill?.note || t('按原模型统计，含补判与补样')" />
      <el-card v-if="isTrans" shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('翻译批次') }}</b>
          <el-tag size="small" class="translation-targets">
            {{ (metrics as any).src }} → {{ ((metrics as any).targets || []).join(' / ') }}
          </el-tag>
          <span style="margin-left:10px;color:var(--text-secondary);font-size:var(--font-help)">
            {{ sharedSource ? t('共用已验证的参考源码') : t('历史批次 · 未统一参考源码') }}
          </span>
          <span style="margin-left:10px;color:var(--text-secondary);font-size:var(--font-help)">
            · {{ t('共') }} {{ transRows.length }} {{ t('个语言对') }}
          </span>
        </template>
        <ReferenceSummary v-if="metrics.references" :summary="metrics.references" />
        <p class="translation-note">{{ sharedSource
          ? t('译文通过率只统计采样结果完整的题目。跳过的参考源码不计入分母。')
          : t('判定一致率统计源程序和译文同时通过或同时未通过的比例。') }}</p>
        <el-table :data="transRows" size="small" border max-height="380">
          <el-table-column prop="model" :label="t('模型')" min-width="200" />
          <el-table-column prop="pair" :label="t('语言对')" min-width="150" />
          <el-table-column prop="slots" :label="t('槽位')" width="90" />
          <el-table-column v-if="!sharedSource" :label="t('源程序 pass@1')" width="130">
            <template #default="{ row }">
              {{ row.source_pass1 == null ? '—' : (row.source_pass1 * 100).toFixed(1) + '%' }}
            </template>
          </el-table-column>
          <el-table-column :label="t('译文 pass@1')" width="120">
            <template #default="{ row }">{{ (row.pass1 * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column :label="t('pass@N')" width="100">
            <template #default="{ row }">{{ (row.passN_rate * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column :label="t('稳定性')" width="100">
            <template #default="{ row }">{{ (row.stability * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column v-if="!sharedSource" :label="t('判定一致率')" width="130">
            <template #default="{ row }">
              {{ row.preservation == null ? '—' : (row.preservation * 100).toFixed(1) + '%' }}
            </template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card v-if="isTrans && transRows.length" shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('翻译语言对 pass@k') }}</b>
          <el-select v-if="Object.keys(metrics.models).length > 1" v-model="transModel"
                     style="width:240px;margin-left:12px" @change="drawHeat(); transQid && loadTransDetail(transQid)">
            <el-option v-for="m in Object.keys(metrics.models)" :key="m" :label="m" :value="m" />
          </el-select>
          <span style="margin-left:10px;color:var(--text-secondary);font-size:var(--font-help)">
            {{ t('行=源语言，列=目标语言，格子=该语言对的 pass@1；灰色=没有数据') }}
          </span>
        </template>
        <div ref="heatEl" style="height:440px"></div>
      </el-card>

      <el-card v-if="isTrans && transRows.length" shadow="never" style="margin-bottom:14px" v-loading="transLoading">
        <template #header>
          <b>{{ t('单题对照') }}</b>
          <el-select v-model="transQid" :placeholder="t('选择题目')" style="width:180px;margin-left:12px"
                     filterable @change="loadTransDetail">
            <el-option v-for="q in qids" :key="q" :label="'q' + q" :value="q" />
          </el-select>
          <el-select v-if="Object.keys(metrics.models).length > 1" v-model="transModel"
                     style="width:220px;margin-left:8px" @change="drawHeat(); transQid && loadTransDetail(transQid)">
            <el-option v-for="m in Object.keys(metrics.models)" :key="m" :label="m" :value="m" />
          </el-select>
          <span style="margin-left:10px;color:var(--text-secondary);font-size:var(--font-help)">
            {{ t('选择语言对，左右对照源程序与译文') }}
          </span>
        </template>
        <template v-if="transDetail">
          <p v-if="currentReference" class="translation-note">
            {{ t('参考源码') }} · {{ currentReference.origin }} · SHA-256
            <code>{{ currentReference.sha256 }}</code>
          </p>
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:14px;flex-wrap:wrap">
            <template v-if="(transDetail.sources || []).length > 1">
              <span style="color:var(--text-secondary);font-size:var(--font-body)">{{ t('源语言') }}</span>
              <el-select v-model="transSrc" style="width:150px"
                         @change="transQid && loadTransDetail(transQid)">
                <el-option v-for="s in transDetail.sources" :key="s" :label="s" :value="s" />
              </el-select>
            </template>
            <span style="color:var(--text-secondary);font-size:var(--font-body)">{{ t('语言对') }}</span>
            <el-select v-model="activeKey" style="width:360px"
                       :class="activeCode ? (activeCode.status === 'Accepted' ? 'pair-ok' : 'pair-bad') : ''">
              <el-option v-for="o in pairOptions" :key="o.key" :label="o.label" :value="o.key">
                <span :style="{ color: o.color }">● {{ o.label }}</span>
              </el-option>
            </el-select>
            <el-tag v-if="activeCode" size="small"
                    :type="activeCode.status === 'Accepted' ? 'success' : 'danger'">
              {{ activeCode.status || t('未判') }}
              <template v-if="activeCode.total">（{{ activeCode.correct }}/{{ activeCode.total }}）</template>
            </el-tag>
            <el-button v-if="activeCode && activeCode.status && activeCode.status !== 'Accepted'"
                       size="small" :loading="caseLoading" :disabled="showcase" @click="loadCaseDetail">
              {{ t('查看失败用例') }}
            </el-button>
          </div>

          <div v-if="activeCode" class="code-grid">
            <div>
              <div class="code-title">{{ t('源程序') }} · {{ transDetail.src }}
                <el-tag v-if="activeCode.source_substitute_generator" size="small" type="warning" style="margin-left:6px">{{ activeCode.source_substitute_generator }} 代写</el-tag>
              </div>
              <pre class="code-pane">{{ activeCode.source_code }}</pre>
            </div>
            <div>
              <div class="code-title">{{ t('译文') }} · {{ activeCode.label }}
                <el-tag v-if="activeCode.substitute_generator" size="small" type="warning" style="margin-left:6px">{{ activeCode.substitute_generator }} 代写</el-tag>
              </div>
              <pre class="code-pane">{{ activeCode.code }}</pre>
            </div>
          </div>
          <el-empty v-else :description="t('没有可显示的译文')" :image-size="60" />

          <el-alert v-if="caseError" type="error" :title="caseError" :closable="false" show-icon
                    style="margin-top:12px" />
          <div v-if="caseDetail" style="margin-top:12px">
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item :label="t('判题结果')">
                {{ caseDetail.status }}（{{ caseDetail.correct }}/{{ caseDetail.total }}）
              </el-descriptions-item>
              <el-descriptions-item v-if="caseDetail.compile_error" :label="t('编译错误')">
                <pre class="code-pane" style="max-height:220px">{{ caseDetail.compile_error }}</pre>
              </el-descriptions-item>
              <template v-if="caseDetail.first_fail">
                <el-descriptions-item :label="t('首个失败用例')">
                  #{{ caseDetail.first_fail.index }} · {{ caseDetail.first_fail.status }}
                  <span v-if="caseDetail.first_fail.kind">（{{ caseDetail.first_fail.kind }}）</span>
                </el-descriptions-item>
                <el-descriptions-item :label="t('输入')">
                  <code>{{ JSON.stringify(caseDetail.first_fail.args) }}</code>
                </el-descriptions-item>
                <el-descriptions-item :label="t('期望输出')">
                  <code>{{ JSON.stringify(caseDetail.first_fail.expected) }}</code>
                </el-descriptions-item>
                <el-descriptions-item :label="t('实际输出')">
                  <code>{{ JSON.stringify(caseDetail.first_fail.actual) }}</code>
                </el-descriptions-item>
              </template>
              <el-descriptions-item v-else-if="!caseDetail.compile_error" :label="t('首个失败用例')">
                {{ t('未定位到（可能是超时或运行错误）') }}
              </el-descriptions-item>
            </el-descriptions>
          </div>

          <details v-if="codeDiff.length" style="margin-top:14px">
            <summary style="cursor:pointer;color:#409eff;font-size:var(--font-help)">
              {{ t('源码 / 译文 diff') }}
              <span style="color:#67c23a">+{{ diffStats.add }}</span>
              <span style="color:#f56c6c;margin-left:6px">-{{ diffStats.del }}</span>
            </summary>
            <pre class="code-pane" style="max-height:360px"><template v-for="(op, i) in codeDiff" :key="i"><span :class="'diff-' + op.type">{{ op.type === 'add' ? '+ ' : op.type === 'del' ? '- ' : '  ' }}{{ op.text }}
</span></template></pre>
          </details>
        </template>
      </el-card>

      <el-card v-if="!isTrans" shadow="never" style="margin-bottom:14px">
        <template #header><b>{{ t('单次通过 vs 多候选通过') }}</b></template>
        <div ref="barEl" style="height:300px"></div>
      </el-card>

      <el-card v-if="!isTrans" shadow="never" style="margin-bottom:14px">
        <template #header><b>{{ t('稳定性分布') }}</b></template>
        <div ref="stackEl" style="height:280px"></div>
      </el-card>

      <el-card v-if="!isTrans && (metrics?.samples ?? 0) > 1 && qids.length > 0" id="behavior-matrix" shadow="never" style="margin-bottom:14px">
        <template #header>
          <div class="matrix-head">
            <b>{{ t('行为相似性矩阵') }}</b>
            <span class="matrix-count">{{ t('已生成 {0} / {1} 题', [readyQids.length, qids.length]) }}</span>
            <el-button v-if="runningQid && runningQid !== qid" link type="primary" @click="pickQid(runningQid)">
              {{ t('查看 q{0} 进度', [runningQid]) }}
            </el-button>
            <el-select v-model="qid" :placeholder="t('选择题目')" style="width:200px" aria-label="选择矩阵题目"
                       filterable @change="pickQid">
              <el-option v-for="q in qids" :key="q" :label="matrixLabel(q)" :value="q" />
            </el-select>
            <el-button v-if="qid && !inQueue" type="primary" :plain="!!behavior" :loading="behaviorBusy"
                       :title="t('复用已保存的代码，不调用模型。')"
                       @click="fetchBehavior(behavior ? 'replay' : 'compute')">
              {{ behavior ? t('重算') : t('计算本题矩阵') }}
            </el-button>
            <el-button v-if="showcase" link type="primary" :disabled="behaviorBusy" @click="fetchBehavior()">{{ t('刷新状态') }}</el-button>
          </div>
        </template>
        <p class="matrix-caption">{{ t('比较候选代码在 {0} 个测试输入上的实际输出，数值为语义一致的比例。', [behavior?.cases ?? 5]) }} {{ t('编译失败的候选与其他候选的相似度为 0。仓颉编译失败较多，解读时请同时查看编译通过率。') }}</p>
        <div v-if="inQueue" class="matrix-notice" role="status">
          <b>q{{ qid }} · {{ behaviorState === 'queued' ? t('排队中，前面还有 {0} 题', [progress.ahead]) : t('正在计算') }}</b>
          <span v-if="progress.total">{{ t('已执行 {0} / {1} 份候选代码', [progress.done, progress.total]) }}</span>
          <el-progress v-if="progress.total" :percentage="Math.floor(100 * progress.done / progress.total)" :stroke-width="6" />
          <div>{{ t('可离开页面，任务会在后台继续。') }}{{ behavior ? t('下方保留上一次的矩阵。') : '' }}</div>
        </div>
        <el-alert v-else-if="behaviorState === 'error'" type="warning" :title="behaviorMsg" :closable="false" show-icon />
        <div v-else-if="!behavior" class="matrix-notice">
          {{ behaviorBusy ? t('正在查询矩阵…') : t('此题尚未计算。使用本批次保存的候选代码在沙箱中运行，不调用模型。') }}
        </div>
        <template v-if="behavior">
          <div v-for="(langs, model) in behavior.models" :key="model" class="behavior-model">
            <div class="behavior-model-name">{{ model }}</div>
            <div class="behavior-grid">
              <div v-for="(cell, lang) in langs" :key="lang" class="behavior-card">
                <div class="behavior-card-title">
                  <b>{{ lang }}</b>
                  <span v-if="cell.uncertainty != null">
                    · {{ t('谱熵 U') }}={{ Number(cell.uncertainty).toFixed(2) }}
                  </span>
                  <span v-if="cell.mean_pairwise_agreement != null">
                    · {{ t('平均一致') }}={{ Number(cell.mean_pairwise_agreement).toFixed(2) }}
                  </span>
                  <span v-if="cell.behavior_groups != null">
                    · {{ t('行为簇') }}={{ cell.behavior_groups }}
                  </span>
                </div>
                <div v-if="!cell.matrix?.length" class="matrix-empty">{{ cell.reason || t('暂无可用的行为矩阵') }}</div>
                <table v-else class="behavior-table">
                  <tr>
                    <td class="behavior-axis"></td>
                    <td v-for="(l, k) in cell.labels" :key="k" class="behavior-axis">{{ l }}</td>
                  </tr>
                  <tr v-for="(row, i) in cell.matrix" :key="i">
                    <td class="behavior-axis">{{ cell.labels[i] }}</td>
                    <td v-for="(v, j) in row" :key="j" class="behavior-cell"
                        :style="{ background: simColor(v), color: v > 0.6 ? '#fff' : '#333' }">
                      {{ Number(v).toFixed(2) }}
                    </td>
                  </tr>
                </table>
              </div>
            </div>
          </div>
        </template>
      </el-card>

      <el-card v-if="!isTrans" shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('按语言 pass@1 / pass@N') }}</b>
          <el-radio-group v-model="activeModel" size="small" style="margin-left:12px" @change="pickModel">
            <el-radio-button v-for="m in Object.keys(metrics.models)" :key="m" :value="m">{{ m }}</el-radio-button>
          </el-radio-group>
        </template>
        <div ref="langEl" style="height:280px"></div>
      </el-card>

      <el-card v-if="!isTrans" shadow="never">
        <template #header><b>{{ t('明细') }}</b></template>
        <el-table :data="rows()" size="small" border>
          <el-table-column prop="model" :label="t('模型')" min-width="220" />
          <el-table-column prop="slots" :label="t('槽位')" width="90" />
          <el-table-column :label="t('pass@1')" width="100">
            <template #default="{ row }">{{ (row.pass1 * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column :label="t('pass@N')" width="100">
            <template #default="{ row }">{{ (row.passN_rate * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column prop="all_correct" :label="t('全过')" width="90" />
          <el-table-column prop="all_wrong" :label="t('全不过')" width="90" />
          <el-table-column prop="unstable" :label="t('不稳定')" width="90" />
          <el-table-column :label="t('不确定性')" width="110">
            <template #default="{ row }">{{ (row.instability * 100).toFixed(1) }}%</template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>
  </div>
</template>

<style scoped>
#behavior-matrix { scroll-margin-top: 80px; }
.matrix-head { display:flex; align-items:center; gap:12px; flex-wrap:wrap; }
.matrix-head .el-button { margin:0; }
.matrix-count, .matrix-caption { color:var(--text-secondary); font-size:var(--font-help); }
.matrix-count { font-variant-numeric:tabular-nums; }
.matrix-caption { margin:0 0 14px; line-height:1.6; }
.matrix-notice { padding:14px 16px; background:var(--el-fill-color-light); color:var(--el-text-color-regular); border-radius:8px; line-height:1.9; font-size:14px; }
.matrix-notice b { margin-right:16px; }
.matrix-notice .el-progress { max-width:620px; margin:6px 0; }

.translation-targets {margin-left:8px; max-width:100%; height:auto; line-height:1.6; white-space:normal}
.translation-targets :deep(.el-tag__content) {white-space:normal}
@media(max-width:720px) {
  :deep(.el-card__header) {display:flex; align-items:center; flex-wrap:wrap; gap:8px}
  :deep(.el-card__header > *) {margin-left:0 !important; max-width:100%}
}
.translation-note { font-size: var(--font-help); color: var(--text-secondary); overflow-wrap: anywhere; margin: 0 0 12px }
.batch-title { font-size: var(--font-section); font-weight: 600 }
.matrix-empty { font-size: var(--font-help); color: var(--text-secondary) }
.code-grid > div { min-width: 0 }
/* 行为矩阵：卡片式排布，格子之间留足呼吸感 */
.behavior-model {
  margin-bottom: 34px;
  padding-bottom: 26px;
  border-bottom: 1px solid #f0f2f5;
}
.behavior-model:last-child {
  margin-bottom: 8px;
  padding-bottom: 0;
  border-bottom: 0;
}
.behavior-model-name {
  font-weight: 600;
  font-size: var(--font-section);
  color: #1f2733;
  margin-bottom: 16px;
}
.behavior-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(278px, 100%), 1fr));
  gap: 26px 30px;
}
.behavior-card {
  background: #fbfcfe;
  border: 1px solid #edf0f5;
  border-radius: 10px;
  padding: 14px 16px 12px;
}
.behavior-card-title {
  color: #8a93a3;
  font-size: var(--font-help);
  line-height: 1.7;
  margin-bottom: 10px;
}
.behavior-card-title b {
  color: #2b3444;
  font-size: var(--font-body);
  margin-right: 2px;
}
.behavior-table {
  border-collapse: separate;
  border-spacing: 3px;
}
.behavior-axis {
  padding: 2px 4px;
  color: #9aa3b2;
  font-size: var(--font-caption);
  text-align: center;
}
/* 选中的语言对也按状态着色（下拉项在 JS 里用行内色） */
.pair-ok :deep(.el-select__selected-item) {
  color: #67c23a;
}
.pair-bad :deep(.el-select__selected-item) {
  color: #f56c6c;
}
.diff-add { background: #eaf7ee; color: #1f7a34; }
.diff-del { background: #fdeceb; color: #a8322b; }
.diff-same { color: #666; }
.code-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.code-title {
  color: #4a5568;
  font-size: var(--font-help);
  margin-bottom: 6px;
  font-weight: 600;
}
.code-pane {
  margin: 0;
  padding: 10px 12px;
  background: #f7f9fc;
  border: 1px solid #edf0f5;
  border-radius: 8px;
  font-size: var(--font-help);
  line-height: 1.55;
  max-height: 460px;
  overflow: auto;
  white-space: pre;
  font-family: ui-monospace, Consolas, monospace;
}
.behavior-cell {
  padding: 7px 4px;
  font-size: var(--font-caption);
  text-align: center;
  border-radius: 5px;
  min-width: 36px;
}
</style>

