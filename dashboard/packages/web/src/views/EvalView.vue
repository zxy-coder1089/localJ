<script setup lang="ts">
import { t } from '@/i18n'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  getEvalStatus,
  listEvalBatches,
  listEvalModels,
  startEval,
  type EvalBatchSummary,
  type EvalStatus,
} from '@/api/eval'

const router = useRouter()

const LANGS = ['C', 'C++', 'C#', 'Golang', 'Java', 'JavaScript', 'Python3', 'Rust', 'Cangjie', 'ArkTS']
// 标签 -> 判题器内部 key（run_batch 的 --src-lang 收 key）
const LANG_KEY: Record<string, string> = {
  C: 'c', 'C++': 'cpp', 'C#': 'csharp', Golang: 'golang', Java: 'java',
  JavaScript: 'javascript', Python3: 'python3', Rust: 'rust', Cangjie: 'cangjie', ArkTS: 'arkts',
}

// 任务类型：gen=代码生成，trans=代码翻译
const task = ref<'gen' | 'trans'>('gen')
// 翻译的源语言（单选）
const srcLang = ref('Python3')
// 翻译源码来源：existing=复用已有生成结果；generate=缺失时现场生成
const sourceMode = ref<'existing' | 'generate'>('existing')
// 全语言对：每个语言都当一次源语言（10×9=90 对）
const allPairs = ref(false)

const models = ref<{ id: string; name: string }[]>([])
const selected = ref<string[]>([])
const langs = ref<string[]>([...LANGS])
const workers = ref(4)
// 题量：只跑题库前 N 题（500 = 整库）
const limit = ref(500)
// 采样次数：pass@k 的 k；行为矩阵需要 >=2 次采样才有意义
const samples = ref(5)
// 批次结束时为前 N 题预算行为矩阵（0 = 不算）
const behavior = ref(5)
// 指定题号（逗号分隔）；非空时优先于「题量」
const qidList = ref('')
const batchName = ref('')
function defaultBatchName() {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `eval_${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}`
}
batchName.value = defaultBatchName()
const starting = ref(false)
const err = ref('')
const batch = ref('')
const status = ref<EvalStatus | null>(null)
const batches = ref<EvalBatchSummary[]>([])
const loading = ref(true)
let timer: ReturnType<typeof setTimeout> | undefined
let disposed = false

const running = computed(() => {
  const s = status.value?.state
  return s === 'running' || s === 'pending'
})

const total = computed(() => {
  if (!status.value) return 0
  return Object.values(status.value.models || {}).reduce((n, m) => n + (m.judged || 0), 0)
})

/** 翻译时目标语言要排除源语言本身 */
const targetLangs = computed(() => langs.value.filter((l) => l !== srcLang.value))

// 选中/切换源语言时，直接从目标语言里摘掉它（否则标签上会残留源语言）
watch([srcLang, task], () => {
  if (task.value !== 'trans') return
  if (langs.value.includes(srcLang.value)) {
    langs.value = langs.value.filter((l) => l !== srcLang.value)
  }
})

const generatedTotal = computed(() =>
  Object.values(status.value?.models || {}).reduce((n, m) => n + (m.generated || 0), 0))

/** 期望总槽位 = 每模型槽位 × 模型数；老批次没有这个字段时为 0 */
const slotTotal = computed(() => {
  const per = Number(status.value?.slots_expected || 0)
  return per * Object.keys(status.value?.models || {}).length
})

/** 阶段权重：没有精确计数时至少让进度条动起来 */
const STAGE_PERCENT: Record<string, number> = {
  prepare: 4, generate: 20, translate: 20, judge: 55, metrics: 70, behavior: 85, import: 97, done: 100,
}

const progress = computed(() => {
  const s = status.value
  if (!s) return { percent: 0, label: '', tip: '' }
  const stage = String(s.stage || '')
  const key = Object.keys(STAGE_PERCENT).find((k) => stage.startsWith(k)) || ''
  const expected = slotTotal.value
  if ((key === 'generate' || key === 'translate') && expected) {
    const verb = key === 'translate' ? t('翻译') : t('生成')
    return {
      percent: Math.min(20, 4 + (16 * generatedTotal.value) / expected),
      label: `${verb} ${generatedTotal.value}/${expected}`,
      tip: key === 'translate' ? t('翻译阶段：把源语言代码翻成目标语言') : t('生成阶段：向模型发起请求'),
    }
  }
  if (key === 'judge' && expected) {
    return {
      percent: Math.min(55, 20 + (35 * total.value) / expected),
      label: `判题 ${total.value}/${expected}`,
      tip: t('判题阶段：容器内编译并逐用例执行'),
    }
  }
  if (key === 'behavior' && s.behavior_total) {
    const done = Number(s.behavior_done || 0)
    return {
      percent: Math.min(97, 85 + (12 * done) / Number(s.behavior_total)),
      label: `${t('行为矩阵')} ${done}/${s.behavior_total}`,
      tip: s.message || t('计算行为相似矩阵'),
    }
  }
  const label = key === 'behavior' ? t('计算行为相似矩阵') : stage || s.state
  return { percent: STAGE_PERCENT[key] ?? 0, label, tip: s.message || '' }
})

/** 已用时（跟 updated_at 取较大值，跑动时用当前时间） */
const elapsed = computed(() => {
  const s = status.value
  if (!s?.started_at) return ''
  const start = new Date(s.started_at).getTime()
  if (!Number.isFinite(start)) return ''
  const end = running.value ? Date.now() : new Date(s.updated_at || s.started_at).getTime()
  const sec = Math.max(0, Math.round((end - start) / 1000))
  const mm = Math.floor(sec / 60)
  const ss = sec % 60
  return mm ? `${mm} 分 ${ss} 秒` : `${ss} 秒`
})

async function loadBatches() {
  try {
    batches.value = (await listEvalBatches()).data.data
  } catch {
    /* 后端老版本可能没有这个接口 */
  }
}

async function poll() {
  if (disposed) return
  if (!batch.value) {
    timer = setTimeout(poll, 3000)
    return
  }
  try {
    status.value = (await getEvalStatus(batch.value)).data
  } catch {
    /* 状态文件尚未生成 */
  }
  if (status.value && !running.value) {
    await loadBatches()
  }
  timer = setTimeout(poll, running.value ? 1500 : 4000)
}

async function start() {
  err.value = ''
  if (!selected.value.length) {
    err.value = t('请至少选择一个模型')
    return
  }
  if (task.value === 'trans' && !allPairs.value && !targetLangs.value.length) {
    err.value = t('代码翻译至少选择一个目标语言（不能只有源语言）')
    return
  }
  starting.value = true
  try {
    const res = await startEval({
      models: selected.value,
      task: task.value,
      src_lang: task.value === 'trans'
        ? (allPairs.value ? 'all' : LANG_KEY[srcLang.value]) : undefined,
      source_mode: task.value === 'trans' ? sourceMode.value : undefined,
      languages: task.value === 'trans'
        ? (allPairs.value ? LANGS : targetLangs.value) : langs.value,
      workers: workers.value,
      limit: limit.value > 0 ? limit.value : undefined,
      samples: samples.value,
      behavior: behavior.value,
      qids: qidList.value.trim() || undefined,
      batch: batchName.value.trim() || undefined,
    })
    batch.value = res.data.batch
    await poll()
  } catch (e: any) {
    err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    starting.value = false
  }
}

// 查看批次：直接跳到「批次指标」页并选中它（弹窗已废弃）
function open(name: string) {
  router.push({ path: '/batch-metrics', query: { batch: name } })
}

onMounted(async () => {
  try {
    const res = await listEvalModels()
    models.value = (res.data.data || []).map((m: any) => ({ id: m.id, name: m.name }))
  } catch (e: any) {
    err.value = e?.message || String(e)
  }
  await loadBatches()
  loading.value = false
  poll()
})

onBeforeUnmount(() => {
  disposed = true
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div v-loading="loading">
    <el-alert v-if="err" type="error" :title="err" :closable="false" show-icon style="margin-bottom:12px" />

    <el-card shadow="never" style="margin-bottom:14px">
      <template #header><b>{{ t('发起一次评测') }}</b></template>
      <el-form label-width="96px">
        <el-form-item :label="t('任务类型')">
          <el-radio-group v-model="task">
            <el-radio-button value="gen">{{ t('代码生成') }}</el-radio-button>
            <el-radio-button value="trans">{{ t('代码翻译') }}</el-radio-button>
          </el-radio-group>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ task === 'trans'
              ? t('源语言代码复用该模型已有的生成结果；译文按目标语言判题')
              : t('直接为每道题生成代码并判题') }}
          </span>
        </el-form-item>
        <el-form-item :label="t('模型')">
          <el-select v-model="selected" multiple filterable :placeholder="t('选择要评测的模型')" style="width:100%">
            <el-option v-for="m in models" :key="m.name" :label="m.name" :value="m.name" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="task === 'trans'" :label="t('源语言')">
          <el-select v-model="srcLang" style="width:220px" :disabled="allPairs">
            <el-option v-for="l in LANGS" :key="l" :label="l" :value="l" />
          </el-select>
          <el-checkbox v-model="allPairs" style="margin-left:14px">{{ t('全语言对') }}</el-checkbox>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ allPairs
              ? t('每个语言都当一次源语言，目标为其余全部语言（10×9=90 对）')
              : t('源语言代码取自该模型已有的生成结果；缺代码的题会被跳过并在进度里提示') }}
          </span>
        </el-form-item>
        <el-form-item v-if="task === 'trans'" :label="t('源代码来源')">
          <el-radio-group v-model="sourceMode">
            <el-radio-button value="existing">{{ t('复用已有生成结果') }}</el-radio-button>
            <el-radio-button value="generate">{{ t('缺失时现场生成') }}</el-radio-button>
          </el-radio-group>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ sourceMode === 'generate'
              ? t('源语言没有生成结果的模型也能直接评翻译，代价是多一次生成')
              : t('只用库里已有的源语言代码，不额外消耗生成额度') }}
          </span>
        </el-form-item>
        <el-form-item v-if="!(task === 'trans' && allPairs)" :label="task === 'trans' ? t('目标语言') : t('语言')">
          <el-select v-model="langs" multiple style="width:100%">
            <el-option v-for="l in LANGS" :key="l" :label="l" :value="l" :disabled="task === 'trans' && l === srcLang" />
          </el-select>
        </el-form-item>
        <el-form-item :label="t('题量')">
          <el-input-number v-model="limit" :min="1" :max="500" :step="1" style="width:120px"
                           :disabled="!!qidList.trim()" />
          <el-button size="small" style="margin-left:8px" @click="limit = 1">1</el-button>
          <el-button size="small" @click="limit = 5">5</el-button>
          <el-button size="small" @click="limit = 10">10</el-button>
          <el-button size="small" @click="limit = 50">50</el-button>
          <el-button size="small" @click="limit = 500">{{ t('全部') }}</el-button>
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('取当前评测题库的前 N 题（共 500 题）') }}
          </span>
        </el-form-item>
        <el-form-item :label="t('指定题号')">
          <el-input v-model="qidList" style="width:320px" :placeholder="t('例如 40,120,134')"
                    :disabled="limit !== 500 && limit > 0 && !!qidList.trim()" />
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('留空则按「题量」取前 N 题；填了就只跑这些题号') }}
          </span>
        </el-form-item>
        <el-form-item :label="t('采样次数')">
          <el-input-number v-model="samples" :min="1" :max="5" style="width:120px" />
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('pass@k 的 k；行为矩阵需要 ≥2 次采样') }}
          </span>
        </el-form-item>
        <el-form-item v-if="task !== 'trans'" :label="t('行为矩阵')">
          <el-input-number v-model="behavior" :min="0" :max="20" style="width:120px" />
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('批次结束时为前 N 题预算行为相似矩阵；0 = 不算') }}
          </span>
        </el-form-item>
        <el-form-item :label="t('批次名称')">
          <el-input v-model="batchName" style="width:320px" :placeholder="t('例如 eval_20261116_2130')" />
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('只允许字母、数字、下划线和短横线') }}
          </span>
        </el-form-item>
        <el-form-item :label="t('并发')">
          <el-input-number v-model="workers" :min="1" :max="8" />
          <span style="margin-left:10px;color:#888;font-size:12px">
            {{ t('同时向模型发起的生成请求数') }}
          </span>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="starting" :disabled="running" @click="start">
            {{ running ? t('评测进行中…') : t('开始评测') }}
          </el-button>
          <span v-if="batch" style="margin-left:12px;color:#888;font-size:12px">
            {{ t('批次') }}：{{ batch }}
          </span>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card v-if="status" shadow="never" style="margin-bottom:14px">
      <template #header>
        <b>{{ t('本批进度') }}</b>
        <el-tag size="small" :type="running ? 'warning' : status.state === 'done' ? 'success' : 'danger'"
                style="margin-left:10px">
          {{ status.state }} / {{ status.stage }}
        </el-tag>
      </template>
      <div style="margin-bottom:10px">
        <el-progress :percentage="Math.round(progress.percent)" :stroke-width="16"
                     :status="status.state === 'done' ? 'success' : status.state === 'failed' ? 'exception' : undefined">
          <span style="font-size:13px">{{ progress.label }}</span>
        </el-progress>
        <div style="margin-top:6px;color:#888;font-size:12px">
          {{ progress.tip }}
          <span v-if="elapsed"> · {{ t('已用时') }} {{ elapsed }}</span>
          <span v-if="slotTotal"> · {{ t('期望槽位') }} {{ slotTotal }}</span>
        </div>
      </div>
      <div style="margin-bottom:8px;color:#666;font-size:13px">
        {{ t('已判槽位') }}：{{ total }}
        <span v-if="status.message"> · {{ status.message }}</span>
      </div>
      <el-table :data="Object.entries(status.models || {}).map(([name, m]) => ({ name, ...m }))" size="small" border>
        <el-table-column prop="name" :label="t('模型')" min-width="220" />
        <el-table-column prop="state" :label="t('状态')" width="120" />
        <el-table-column prop="generated" :label="t('已生成')" width="110" />
        <el-table-column prop="judged" :label="t('已判')" width="110" />
      </el-table>
      <div v-if="status.database" style="margin-top:10px;color:#888;font-size:12px">
        {{ t('批次库') }}：{{ status.database }}
      </div>
    </el-card>

    <el-card shadow="never">
      <template #header><b>{{ t('历史批次') }}</b></template>
      <el-table :data="batches" size="small" border>
        <el-table-column prop="batch" :label="t('批次')" min-width="200" />
        <el-table-column :label="t('类型')" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.task === 'trans' ? 'warning' : 'info'" effect="plain">
              {{ row.task === 'trans' ? t('翻译') : t('生成') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="state" :label="t('状态')" width="100" />
        <el-table-column prop="stage" :label="t('阶段')" width="160" />
        <el-table-column :label="t('模型')" min-width="220">
          <template #default="{ row }">{{ (row.models || []).join(', ') }}</template>
        </el-table-column>
        <el-table-column :label="t('失败')" width="90">
          <template #default="{ row }">
            <el-tag v-if="row.failed > 0" type="danger" size="small">{{ row.failed }}</el-tag>
            <span v-else style="color:#bbb">0</span>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" :label="t('更新时间')" width="170" />
        <el-table-column :label="t('操作')" width="110">
          <template #default="{ row }">
            <el-button size="small" type="primary" plain @click="open(row.batch)">{{ t('打开') }}</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

  </div>
</template>