<script setup lang="ts">
import { t } from '@/i18n'
import * as echarts from 'echarts'
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  getBatchMetrics,
  getBehaviorMatrix,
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

async function fetchBehavior() {
  if (!current.value || !qid.value) return
  try {
    const res = await getBehaviorMatrix(current.value, qid.value)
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
  behaviorState.value = 'running'
  await fetchBehavior()
}

const COLORS = { pass1: '#8ba0fa', passN: '#67c23a', correct: '#67c23a', wrong: '#f56c6c', unstable: '#e6a23c' }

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

function drawAll() {
  drawBar()
  drawStack()
  drawLang()
}

function onResize() {
  ;[barEl, stackEl, langEl].forEach((el) => el.value && echarts.getInstanceByDom(el.value)?.resize())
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
    await nextTick()
    drawAll()
    await loadQids(batch)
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
          <el-option v-for="b in batches" :key="b.batch" :label="b.batch" :value="b.batch" />
        </el-select>
        <el-tag v-if="metrics" size="small">{{ metrics.samples }} {{ t('个候选') }}</el-tag>
        <span style="color:#888;font-size:12px">{{ t('只有多候选（samples>1）的批次才有指标') }}</span>
      </div>
    </el-card>

    <template v-if="metrics">
      <el-card shadow="never" style="margin-bottom:14px">
        <template #header><b>{{ t('单次通过 vs 多候选通过') }}</b></template>
        <div ref="barEl" style="height:300px"></div>
      </el-card>

      <el-card shadow="never" style="margin-bottom:14px">
        <template #header><b>{{ t('稳定性分布') }}</b></template>
        <div ref="stackEl" style="height:280px"></div>
      </el-card>

      <el-card shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('行为相似性矩阵') }}</b>
          <el-select v-model="qid" :placeholder="t('选择题目')" style="width:180px;margin-left:12px"
                     filterable @change="pickQid">
            <el-option v-for="q in qids" :key="q"
                       :label="'q' + q + (readyQids.includes(q) ? ' ✓' : '')" :value="q" />
          </el-select>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('同一模型、同一道题的多个候选之间的一致性（5×5）') }}
          </span>
        </template>
        <div v-if="behaviorState === 'running'" style="color:#888;font-size:13px">
          {{ t('正在逐个用例重跑候选，约 5–10 分钟…') }}
        </div>
        <el-alert v-else-if="behaviorState === 'error'" type="error" :title="behaviorMsg" :closable="false" show-icon />
        <div v-else-if="behaviorState === 'idle'" style="color:#888;font-size:13px">
          {{ t('先选一道题') }}
        </div>
        <template v-else-if="behavior">
          <div v-for="(langs, model) in behavior.models" :key="model" style="margin-bottom:18px">
            <div style="font-weight:600;margin-bottom:8px">{{ model }}</div>
            <div style="display:flex;flex-wrap:wrap;gap:14px">
              <div v-for="lang in Object.keys(langs)" :key="lang" style="font-size:12px">
                <div style="color:#666;margin-bottom:4px">{{ lang }}</div>
                <table style="border-collapse:collapse">
                  <tr>
                    <td></td>
                    <td v-for="(l, k) in langs[lang].labels" :key="k"
                        style="padding:2px 4px;color:#999;font-size:10px">{{ k + 1 }}</td>
                  </tr>
                  <tr v-for="(row, i) in matrixRows(model, lang)" :key="i">
                    <td style="padding:2px 6px;color:#999;font-size:10px">{{ i + 1 }}</td>
                    <td v-for="(v, j) in row.cells" :key="j"
                        :style="{ background: simColor(v), color: v > 0.6 ? '#fff' : '#333',
                                  padding: '6px 8px', fontSize: '10px', textAlign: 'center' }">
                      {{ Math.round(v * 100) }}
                    </td>
                  </tr>
                </table>
              </div>
            </div>
          </div>
        </template>
      </el-card>

      <el-card shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('按语言 pass@1 / pass@N') }}</b>
          <el-radio-group v-model="activeModel" size="small" style="margin-left:12px" @change="pickModel">
            <el-radio-button v-for="m in Object.keys(metrics.models)" :key="m" :value="m">{{ m }}</el-radio-button>
          </el-radio-group>
        </template>
        <div ref="langEl" style="height:280px"></div>
      </el-card>

      <el-card shadow="never">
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