<script setup lang="ts">
import { t } from '@/i18n'
import * as echarts from 'echarts'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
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
const behaviorState = ref<'idle' | 'running' | 'done' | 'error'>('idle')
const behaviorMsg = ref('')
let pollTimer: ReturnType<typeof setTimeout> | undefined

function langsOf(model: string) {
  const m = behavior.value?.models?.[model] || {}
  return Object.keys(m)
}

async function loadQids(batch: string) {
  qids.value = []
  qid.value = null
  behavior.value = null
  behaviorState.value = 'idle'
  try {
    const res = await listBatchQids(batch)
    qids.value = res.data.data || []
    readyQids.value = res.data.ready || []
    // 有预算好的题就直接打开第一道，点击即看
    if (readyQids.value.length) {
      qid.value = readyQids.value[0]
      await fetchBehavior()
    }
  } catch {
    /* 批次库还没生成 */
  }
}

async function fetchBehavior(force = false) {
  if (!current.value || !qid.value) return
  try {
    const res = await getBehaviorMatrix(current.value, qid.value, force)
    if (res.status === 200 && (res.data as any).status === 'done') {
      behavior.value = (res.data as any).data
      behaviorState.value = 'done'
    } else {
      behaviorState.value = 'running'
      pollTimer = setTimeout(fetchBehavior, 15000)
    }
  } catch (e: any) {
    const st = e?.response?.status
    if (st === 202) {
      behaviorState.value = 'running'
      pollTimer = setTimeout(fetchBehavior, 15000)
    } else {
      behaviorState.value = 'error'
      behaviorMsg.value = e?.response?.data?.error || e?.message || String(e)
    }
  }
}

async function pickQid(val: number) {
  if (pollTimer) clearTimeout(pollTimer)
  qid.value = val
  behavior.value = null
  // 已预算的题直接读缓存；没预算的不要自动开算（一次要几分钟），等用户点按钮
  if (readyQids.value.includes(val)) {
    behaviorState.value = 'running'
    await fetchBehavior()
  } else {
    behaviorState.value = 'idle'
  }
}

/** 用户显式要求计算某题的矩阵（未预算时） */
async function computeBehavior() {
  if (!current.value || !qid.value) return
  behaviorState.value = 'running'
  await fetchBehavior()
}

/** 强制用 Code-MUE 口径重算当前题（旧缓存是"通过/不通过"口径） */
async function recomputeBehavior() {
  if (!current.value || !qid.value) return
  if (pollTimer) clearTimeout(pollTimer)
  behavior.value = null
  behaviorState.value = 'running'
  await fetchBehavior(true)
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
      dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
    }
  }
  const out: { type: 'same' | 'add' | 'del'; text: string }[] = []
  let i = 0, j = 0
  while (i < n && j < m) {
    if (A[i] === B[j]) { out.push({ type: 'same', text: A[i] }); i++; j++ }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push({ type: 'del', text: A[i] }); i++ }
    else { out.push({ type: 'add', text: B[j] }); j++ }
  }
  while (i < n) out.push({ type: 'del', text: A[i++] })
  while (j < m) out.push({ type: 'add', text: B[j++] })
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
  transLoading.value = true
  activeKey.value = ''
  try {
    transDetail.value = (await getTransDetail(current.value, qid, transModel.value || undefined,
      transSrc.value || undefined)).data
    if (transDetail.value?.src) transSrc.value = transDetail.value.src
    const first = transDetail.value?.targets?.[0]?.attempts?.[0]
    if (first) activeKey.value = `${transDetail.value.targets[0].key}#${first.attempt}`
  } catch (e: any) {
    transDetail.value = null
    err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    transLoading.value = false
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
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v: any) => `${(Number(v) * 100).toFixed(1)}%` },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    grid: { left: 60, right: 24, top: 24, bottom: 52 },
    xAxis: { type: 'category', data: data.map((d) => d.model), axisLabel: { fontSize: 10, rotate: 20 } },
    yAxis: { type: 'value', max: 1, axisLabel: { fontSize: 10, formatter: (v: any) => `${Math.round(v * 100)}%` } },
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
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    grid: { left: 60, right: 24, top: 24, bottom: 52 },
    xAxis: { type: 'category', data: data.map((d) => d.model), axisLabel: { fontSize: 10, rotate: 20 } },
    yAxis: { type: 'value', axisLabel: { fontSize: 10 } },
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

function matrixRows(model: string, lang: string) {
  const cell = behavior.value?.models?.[model]?.[lang]
  if (!cell) return []
  return cell.matrix.map((row, i) => ({ label: cell.labels[i], cells: row }))
}

/** 选中模型的按语言 pass@1 / pass@N */
function drawLang() {
  if (!langEl.value) return
  const m = metrics.value?.models[activeModel.value]
  if (!m) return
  const ch = echarts.getInstanceByDom(langEl.value) || echarts.init(langEl.value)
  const langs = Object.keys(m.per_lang).sort()
  ch.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v: any) => `${(Number(v) * 100).toFixed(1)}%` },
    grid: { left: 60, right: 24, top: 24, bottom: 40 },
    xAxis: { type: 'category', data: langs, axisLabel: { fontSize: 10 } },
    yAxis: { type: 'value', max: 1, axisLabel: { fontSize: 10, formatter: (v: any) => `${Math.round(v * 100)}%` } },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    series: [
      {
        name: 'pass@1',
        type: 'bar',
        data: langs.map((l) => m.per_lang[l].pass1),
        itemStyle: { color: COLORS.pass1, borderRadius: [3, 3, 0, 0] },
        barMaxWidth: 26,
      },
      {
        name: `pass@${metrics.value?.samples}`,
        type: 'bar',
        data: langs.map((l) => m.per_lang[l].passN_rate),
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
  const pairs = m?.models?.[model]?.pairs || {}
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
    tooltip: {
      formatter: (p: any) => {
        const v = p.data.value[2]
        return `${rows[p.data.value[1]]} → ${cols[p.data.value[0]]}<br/>` +
          (v == null ? '无数据' : 'pass@1 ' + (Number(v) * 100).toFixed(1) + '%')
      },
    },
    grid: { left: 90, right: 30, top: 20, bottom: 70 },
    xAxis: { type: 'category', data: cols, splitArea: { show: true }, axisLabel: { fontSize: 11 } },
    yAxis: { type: 'category', data: rows, splitArea: { show: true }, axisLabel: { fontSize: 11 } },
    visualMap: {
      min: 0, max: 1, calculable: true, orient: 'horizontal', left: 'center', bottom: 6,
      inRange: { color: ['#f56c6c', '#fdd49e', '#faf7d0', '#cdebcd', '#67c23a'] },
      text: ['100%', '0%'], textStyle: { fontSize: 10 },
    },
    series: [{
      type: 'heatmap',
      data,
      label: {
        show: true,
        formatter: (p: any) => (p.data.value[2] == null ? '—' : (Number(p.data.value[2]) * 100).toFixed(0) + '%'),
        fontSize: 11,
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

function onResize() {
  ;[barEl, stackEl, langEl, heatEl].forEach((el) => el.value && echarts.getInstanceByDom(el.value)?.resize())
}

async function load(batch: string) {
  err.value = ''
  metrics.value = null
  current.value = batch
  if (!batch) return
  loading.value = true
  try {
    metrics.value = (await getBatchMetrics(batch)).data
    const first = Object.keys(metrics.value.models)[0]
    activeModel.value = first || ''
    if (isTrans.value) transModel.value = first || ''
    await nextTick()
    drawAll()
    await loadQids(batch)
    if (isTrans.value && qids.value.length) {
      transQid.value = qids.value[0]
      await loadTransDetail(transQid.value)
    }
  } catch (e: any) {
    err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    loading.value = false
  }
}

async function pickModel(m: string) {
  activeModel.value = m
  await nextTick()
  drawLang()
}

const route = useRoute()

onMounted(async () => {
  window.addEventListener('resize', onResize)
  try {
    batches.value = (await listEvalBatches()).data.data
    // 从「模型评测」点进来时带 ?batch=xxx，直接选中它
    const q = String(route.query.batch || '')
    const target = batches.value.find((b) => b.batch === q) || batches.value[0]
    if (target) await load(target.batch)
  } catch (e: any) {
    err.value = e?.message || String(e)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  ;[barEl, stackEl, langEl].forEach((el) => el.value && echarts.getInstanceByDom(el.value)?.dispose())
})
</script>

<template>
  <div v-loading="loading">
    <el-alert v-if="err" type="error" :title="err" :closable="false" show-icon style="margin-bottom:12px" />

    <el-card shadow="never" style="margin-bottom:14px">
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
        <b>{{ t('批次指标') }}</b>
        <el-select v-model="current" style="width:320px" @change="load">
          <el-option v-for="b in batches" :key="b.batch"
                     :label="b.batch + (b.task === 'trans' ? ' （翻译）' : '')" :value="b.batch" />
        </el-select>
        <el-tag v-if="metrics" size="small">{{ metrics.samples }} {{ t('个候选') }}</el-tag>
        <span style="color:#888;font-size:12px">{{ t('只有多候选（samples>1）的批次才有指标') }}</span>
      </div>
    </el-card>

    <template v-if="metrics">
      <el-card v-if="isTrans" shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('翻译批次') }}</b>
          <el-tag size="small" style="margin-left:8px">
            {{ (metrics as any).src }} → {{ ((metrics as any).targets || []).join(' / ') }}
          </el-tag>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('行为保持率 = 译文与源程序在同一批用例上判定一致的比例') }}
          </span>
          <span style="margin-left:10px;color:#888;font-size:12px">
            · {{ t('共') }} {{ transRows.length }} {{ t('个语言对') }}
          </span>
        </template>
        <el-table :data="transRows" size="small" border max-height="380">
          <el-table-column prop="model" :label="t('模型')" min-width="200" />
          <el-table-column prop="pair" :label="t('语言对')" min-width="150" />
          <el-table-column prop="slots" :label="t('槽位')" width="90" />
          <el-table-column :label="t('源程序 pass@1')" width="130">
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
          <el-table-column :label="t('行为保持率')" width="130">
            <template #default="{ row }">
              {{ row.preservation == null ? '—' : (row.preservation * 100).toFixed(1) + '%' }}
            </template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card v-if="isTrans" shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('翻译语言对 pass@k') }}</b>
          <el-select v-if="Object.keys(metrics.models).length > 1" v-model="transModel"
                     style="width:240px;margin-left:12px" @change="drawHeat">
            <el-option v-for="m in Object.keys(metrics.models)" :key="m" :label="m" :value="m" />
          </el-select>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('行=源语言，列=目标语言，格子=该语言对的 pass@1；灰色=没有数据') }}
          </span>
        </template>
        <div ref="heatEl" style="height:440px"></div>
      </el-card>

      <el-card v-if="isTrans" shadow="never" style="margin-bottom:14px" v-loading="transLoading">
        <template #header>
          <b>{{ t('单题对照') }}</b>
          <el-select v-model="transQid" :placeholder="t('选择题目')" style="width:180px;margin-left:12px"
                     filterable @change="loadTransDetail">
            <el-option v-for="q in qids" :key="q" :label="'q' + q" :value="q" />
          </el-select>
          <el-select v-if="Object.keys(metrics.models).length > 1" v-model="transModel"
                     style="width:220px;margin-left:8px" @change="transQid && loadTransDetail(transQid)">
            <el-option v-for="m in Object.keys(metrics.models)" :key="m" :label="m" :value="m" />
          </el-select>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('选择语言对，左右对照源程序与译文') }}
          </span>
        </template>
        <template v-if="transDetail">
          <div style="display:flex;align-items:center;gap:10px;margin-bottom:14px;flex-wrap:wrap">
            <template v-if="(transDetail.sources || []).length > 1">
              <span style="color:#666;font-size:13px">{{ t('源语言') }}</span>
              <el-select v-model="transSrc" style="width:150px"
                         @change="transQid && loadTransDetail(transQid)">
                <el-option v-for="s in transDetail.sources" :key="s" :label="s" :value="s" />
              </el-select>
            </template>
            <span style="color:#666;font-size:13px">{{ t('语言对') }}</span>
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
                       size="small" :loading="caseLoading" @click="loadCaseDetail">
              {{ t('查看失败用例') }}
            </el-button>
          </div>

          <div v-if="activeCode" class="code-grid">
            <div>
              <div class="code-title">{{ t('源程序') }} · {{ transDetail.src }}</div>
              <pre class="code-pane">{{ activeCode.source_code }}</pre>
            </div>
            <div>
              <div class="code-title">{{ t('译文') }} · {{ activeCode.label }}</div>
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
            <summary style="cursor:pointer;color:#409eff;font-size:13px">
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

      <el-card v-if="!isTrans" shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('行为相似性矩阵') }}</b>
          <el-select v-model="qid" :placeholder="t('选择题目')" style="width:180px;margin-left:12px"
                     filterable @change="pickQid">
            <el-option v-for="q in qids" :key="q"
                       :label="'q' + q + (readyQids.includes(q) ? ' ✓' : '')" :value="q" />
          </el-select>
          <el-button size="small" style="margin-left:8px" :loading="behaviorState === 'running'"
                     @click="recomputeBehavior">{{ t('重算') }}</el-button>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ isTrans
              ? t('翻译批次：源程序 + 各目标语言译文放在同一张矩阵，1.00 = 输出完全一致')
              : t('Code-MUE：按输出语义 token 比较候选，值 = 5 个 probe 中输出相同的比例') }}
          </span>
        </template>
        <div v-if="behaviorState === 'running'" style="color:#888;font-size:13px">
          {{ t('正在逐个用例重跑候选，约 5–10 分钟…') }}
        </div>
        <el-alert v-else-if="behaviorState === 'error'" type="error" :title="behaviorMsg" :closable="false" show-icon />
        <div v-else-if="behaviorState === 'idle'" style="color:#888;font-size:13px">
          <template v-if="qid">
            {{ t('这道题还没有预算矩阵。') }}
            <el-button size="small" type="primary" plain style="margin-left:8px" @click="computeBehavior">
              {{ t('计算本题矩阵') }}
            </el-button>
            <span style="margin-left:8px">{{ t('（约 1–5 分钟）') }}</span>
          </template>
          <template v-else>{{ t('先选一道题') }}</template>
        </div>
        <template v-else-if="behavior">
          <div v-for="(langs, model) in behavior.models" :key="model" class="behavior-model">
            <div class="behavior-model-name">{{ model }}</div>
            <div class="behavior-grid">
              <div v-for="lang in Object.keys(langs)" :key="lang" class="behavior-card">
                <div class="behavior-card-title">
                  <b>{{ lang }}</b>
                  <span v-if="langs[lang].uncertainty != null">
                    · {{ t('谱熵 U') }}={{ Number(langs[lang].uncertainty).toFixed(2) }}
                  </span>
                  <span v-if="langs[lang].mean_pairwise_agreement != null">
                    · {{ t('平均一致') }}={{ Number(langs[lang].mean_pairwise_agreement).toFixed(2) }}
                  </span>
                  <span v-if="langs[lang].behavior_groups != null">
                    · {{ t('行为簇') }}={{ langs[lang].behavior_groups }}
                  </span>
                </div>
                <table class="behavior-table">
                  <tr>
                    <td class="behavior-axis"></td>
                    <td v-for="(l, k) in langs[lang].labels" :key="k" class="behavior-axis">{{ k + 1 }}</td>
                  </tr>
                  <tr v-for="(row, i) in matrixRows(model, lang)" :key="i">
                    <td class="behavior-axis">{{ i + 1 }}</td>
                    <td v-for="(v, j) in row.cells" :key="j" class="behavior-cell"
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
  font-size: 15px;
  color: #1f2733;
  margin-bottom: 16px;
}
.behavior-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(208px, 1fr));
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
  font-size: 11px;
  line-height: 1.7;
  margin-bottom: 10px;
}
.behavior-card-title b {
  color: #2b3444;
  font-size: 13px;
  margin-right: 2px;
}
.behavior-table {
  border-collapse: separate;
  border-spacing: 3px;
}
.behavior-axis {
  padding: 2px 4px;
  color: #9aa3b2;
  font-size: 10px;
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
  font-size: 12px;
  margin-bottom: 6px;
  font-weight: 600;
}
.code-pane {
  margin: 0;
  padding: 10px 12px;
  background: #f7f9fc;
  border: 1px solid #edf0f5;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.55;
  max-height: 460px;
  overflow: auto;
  white-space: pre;
  font-family: ui-monospace, Consolas, monospace;
}
.behavior-cell {
  padding: 8px 9px;
  font-size: 10.5px;
  text-align: center;
  border-radius: 5px;
  min-width: 36px;
}
</style>

