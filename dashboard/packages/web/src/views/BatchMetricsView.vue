<script setup lang="ts">
import { t } from '@/i18n'
import * as echarts from 'echarts'
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getBatchMetrics, listEvalBatches, type BatchMetrics, type EvalBatchSummary } from '@/api/eval'

const batches = ref<EvalBatchSummary[]>([])
const current = ref('')
const metrics = ref<BatchMetrics | null>(null)
const err = ref('')
const loading = ref(false)
const activeModel = ref('')

const barEl = ref<HTMLDivElement>()
const stackEl = ref<HTMLDivElement>()
const langEl = ref<HTMLDivElement>()
const matrixEl = ref<HTMLDivElement>()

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

/** 行为相似性矩阵：两模型在同一槽位的通过率越接近越相似 */
function drawMatrix() {
  if (!matrixEl.value) return
  const sim = metrics.value?.similarity
  if (!sim || sim.models.length < 2) return
  const ch = echarts.getInstanceByDom(matrixEl.value) || echarts.init(matrixEl.value)
  const names = sim.models
  const data: any[] = []
  for (let i = 0; i < names.length; i++) {
    for (let j = 0; j < names.length; j++) {
      const v = sim.matrix[i]?.[j]
      const vd = sim.verdict?.[i]?.[j]
      data.push([j, i, v, vd])
    }
  }
  ch.setOption({
    tooltip: {
      formatter: (p: any) =>
        `${names[p.data[1]]} ↔ ${names[p.data[0]]}<br/>相似度 ${(p.data[2] * 100).toFixed(1)}%<br/>判定一致 ${(p.data[3] * 100).toFixed(1)}%`,
    },
    grid: { left: 180, right: 90, top: 20, bottom: 60 },
    xAxis: { type: 'category', data: names, axisLabel: { fontSize: 10, rotate: 18 } },
    yAxis: { type: 'category', data: names, axisLabel: { fontSize: 10 } },
    visualMap: {
      min: 0.4, max: 1, calculable: true, orient: 'vertical', right: 0, top: 'middle',
      textStyle: { fontSize: 10 }, formatter: (v: any) => `${Math.round(v * 100)}%`,
      inRange: { color: ['#f56c6c', '#e6a23c', '#f7e08a', '#a3d977', '#67c23a'] },
    },
    series: [{
      type: 'heatmap',
      data,
      label: { show: true, fontSize: 11, formatter: (p: any) => `${(p.data[2] * 100).toFixed(1)}%` },
      emphasis: { itemStyle: { shadowBlur: 6, shadowColor: 'rgba(0,0,0,0.3)' } },
    }],
  }, true)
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
  drawMatrix()
  drawLang()
}

function onResize() {
  ;[barEl, stackEl, langEl, matrixEl].forEach((el) => el.value && echarts.getInstanceByDom(el.value)?.resize())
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
  ;[barEl, stackEl, langEl, matrixEl].forEach((el) => el.value && echarts.getInstanceByDom(el.value)?.dispose())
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

      <el-card v-if="metrics.similarity && metrics.similarity.models.length > 1"
               shadow="never" style="margin-bottom:14px">
        <template #header>
          <b>{{ t('行为相似性矩阵') }}</b>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('同一槽位两模型通过率越接近越相似；对角线为自己') }}
          </span>
        </template>
        <div ref="matrixEl" style="height:320px"></div>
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
