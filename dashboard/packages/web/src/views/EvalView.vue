<script setup lang="ts">
const showcase = import.meta.env.VITE_SHOWCASE === '1'
import { t } from '@/i18n'
import ReferenceSummary from '@/components/ReferenceSummary.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { catalog, listProfiles } from '@/api/lab'
import { useRoute, useRouter } from 'vue-router'
import {
  getEvalStatus,
  listEvalBatches,
  startEval,
  type EvalBatchSummary,
  type EvalStatus,
} from '@/api/eval'

const router = useRouter()
const route = useRoute()
const initialQid = String(route.query.qid ?? '').trim()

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
// 全语言对：每个语言都当一次源语言（10×9=90 对）
const allPairs = ref(false)

const models = ref<{ id: string; name: string }[]>([])
const selected = ref<string[]>([])
const generation = ref([...LANGS])
const translation = ref([...LANGS])
const workers = ref(4)
const bank = ref<number[]>([])
const pending = ref(new Set<number>())
const bankError = ref('')
const byId = ref(Boolean(initialQid))
// Keep the original default workload when the bank expands.
const limit = ref(500)
// 采样次数：pass@k 的 k；行为矩阵需要 >=2 次采样才有意义
const samples = ref(5)
// 行为矩阵的维度取决于每题的有效样本数。这里只控制提前计算的题数。
const PRECOMPUTE_PROBLEMS = 5

const qidList = ref(initialQid)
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

const translating = computed(() => task.value === 'trans')
const everyPair = computed(() => translating.value && allPairs.value)
const choices = computed({
  get: () => translating.value ? translation.value : generation.value,
  set: (languages: string[]) => {
    if (translating.value) translation.value = languages
    else generation.value = languages
  },
})
const excluded = (lang: string) => translating.value && lang === srcLang.value
const activeLanguages = computed(() => everyPair.value ? LANGS : choices.value.filter(l => !excluded(l)))
const directions = computed(() => everyPair.value ? LANGS.length * (LANGS.length - 1) : activeLanguages.value.length)
function toggleLanguage(lang: string) {
  if (excluded(lang)) return
  choices.value = LANGS.filter(l => l === lang ? !choices.value.includes(l) : choices.value.includes(l))
}

async function loadBank() {
  bankError.value = ''
  try {
    const { data } = await catalog()
    if (!data.bank_qids?.length) throw new Error()
    bank.value = data.bank_qids
    pending.value = new Set(data.problems.filter(p => !p.ready).map(p => p.qid))
    limit.value = Math.min(limit.value, bank.value.length)
  } catch {
    bankError.value = t('题库加载失败')
  }
}
const tokens = computed(() => qidList.value.split(/[\s,，]+/).filter(Boolean))
const ids = computed(() => byId.value
  ? [...new Set(tokens.value.map(Number))]
  : bank.value.slice(0, limit.value))
const rangeError = computed(() => {
  if (!byId.value || !tokens.value.length) return ''
  if (tokens.value.some(id => !/^[1-9]\d*$/.test(id))) return t('题号必须是正整数')
  const known = new Set(bank.value)
  const missing = ids.value.find(qid => !known.has(qid))
  return missing && known.size ? t('题号 {0} 不在当前题库中', [missing]) : ''
})
const pendingIds = computed(() => ids.value.filter(q => pending.value.has(q)))
const invalidName = computed(() => !!batchName.value.trim() && !/^[A-Za-z0-9_-]{1,64}$/.test(batchName.value.trim()))
const precomputeCount = computed(() => !translating.value && samples.value >= 2 && !rangeError.value
  ? Math.min(PRECOMPUTE_PROBLEMS, ids.value.length) : 0)
const canStart = computed(() => bank.value.length && selected.value.length && directions.value &&
  ids.value.length && !rangeError.value && !invalidName.value && samples.value && workers.value)

const generatedTotal = computed(() =>
  Object.values(status.value?.models || {}).reduce((n, m) => n + (m.generated || 0), 0))

/** 期望总槽位 = 每模型槽位 × 模型数；老批次没有这个字段时为 0 */
const slotTotal = computed(() => {
  const per = Number(status.value?.slots_eligible ?? status.value?.slots_expected ?? 0)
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
  if (stage === 'references') {
    const done = s.reference_done ?? 0
    const total = s.reference_total ?? 0
    return { percent: total ? 4 + 8 * done / total : 4,
      label: t('验证参考源码 {0}/{1}', [done, total]), tip: s.message || '' }
  }
  const expected = slotTotal.value
  if ((key === 'generate' || key === 'translate') && expected) {
    const verb = key === 'translate' ? t('翻译') : t('生成')
    return {
      percent: key === 'translate' ? 12 + 8 * generatedTotal.value / expected
        : Math.min(20, 4 + (16 * generatedTotal.value) / expected),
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
  if (!batch.value) return
  try {
    status.value = (await getEvalStatus(batch.value)).data
  } catch {
    /* 状态文件尚未生成 */
  }
  if (status.value && !running.value) {
    await loadBatches()
    return
  }
  if (!disposed) timer = setTimeout(poll, running.value ? 1500 : 4000)
}

async function start() {
  err.value = ''
  if (!canStart.value || starting.value || running.value) return
  starting.value = true
  try {
    const res = await startEval({
      models: selected.value,
      task: task.value,
      src_lang: task.value === 'trans'
        ? (allPairs.value ? 'all' : LANG_KEY[srcLang.value]) : undefined,
      source_mode: task.value === 'trans' ? 'verified_reference' : undefined,
      languages: activeLanguages.value,
      workers: workers.value,
      samples: samples.value,
      behavior: precomputeCount.value,
      // Explicit IDs take precedence over the server's legacy eval_bank.txt.
      qids: ids.value.join(','),
      batch: batchName.value.trim() || undefined,
    })
    status.value = null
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
  void loadBank()
  try {
    const { data } = await listProfiles()
    // Batch requests carry the API model name, not a profile ID or display alias.
    const names = new Set<string>()
    for (const profile of data.data || []) {
      const id = profile.model_name.trim()
      if (!profile.enabled || !id || names.has(id)) continue
      names.add(id)
      models.value.push({ id, name: profile.name === id ? id : `${profile.name} · ${id}` })
    }
  } catch (e: any) {
    err.value = e?.message || String(e)
  }
  await loadBatches()
  loading.value = false
})

onBeforeUnmount(() => {
  disposed = true
  if (timer) clearTimeout(timer)
})
</script>

<template>
  <div v-loading="loading">
    <el-alert v-if="err" type="error" :title="err" :closable="false" show-icon style="margin-bottom:12px" />

    <section class="config">
      <header class="config-head">
        <h2>{{ t('发起一次评测') }}</h2>
        <div class="switcher" role="group" :aria-label="t('任务类型')">
          <button :aria-pressed="!translating" @click="task = 'gen'">
            <svg viewBox="0 0 24 24"><path d="m7 7-5 5 5 5m10-10 5 5-5 5M14 4l-4 16"/></svg>
            {{ t('代码生成') }}
          </button>
          <button :aria-pressed="translating" @click="task = 'trans'">
            <svg viewBox="0 0 24 24"><path d="M3 7h18l-4-4m4 14H3l4 4"/></svg>
            {{ t('代码翻译') }}
          </button>
        </div>
      </header>

      <div class="config-body">
        <div class="dual">
          <div class="field">
            <div class="spread">
              <label for="eval-model">{{ t('模型') }} <small>{{ t('可多选') }}</small></label>
              <router-link class="manage-link" to="/model-management">{{ t('模型管理') }} ↗</router-link>
            </div>
            <el-select id="eval-model" v-model="selected" multiple filterable collapse-tags collapse-tags-tooltip
                       :placeholder="t('选择要评测的模型')">
              <template #empty><div class="empty-model">{{ models.length ? t('没有匹配的模型') : t('请在模型管理中启用模型') }}</div></template>
              <el-option v-for="m in models" :key="m.id" :label="m.name" :value="m.id" />
            </el-select>
          </div>
          <div class="field">
            <label for="batch-name">{{ t('批次名称') }}</label>
            <el-input id="batch-name" v-model="batchName" :maxlength="64" :placeholder="t('留空自动命名')" />
            <small v-if="invalidName" class="error">{{ t('只允许字母、数字、下划线和短横线') }}</small>
          </div>
        </div>

        <div v-if="translating" class="dual translation">
          <div class="field">
            <label for="src-lang">{{ t('源语言') }}</label>
            <div class="line">
              <el-select id="src-lang" v-model="srcLang" :disabled="allPairs">
                <el-option v-for="l in LANGS" :key="l" :label="l" :value="l" />
              </el-select>
              <el-checkbox v-model="allPairs">{{ t('全语言对') }}</el-checkbox>
            </div>
            <small>{{ allPairs ? t('每种语言译为其余语言，共 {0} 个方向', [directions]) : t('译文按目标语言判题') }}</small>
          </div>
          <div class="field">
            <span class="caption">{{ t('源代码来源') }}</span>
            <strong class="reference-source">{{ t('共用已验证的参考源码') }}</strong>
            <small>{{ t('每题每种源语言验证一次。缺失或未通过时，所有模型统一跳过。') }}</small>
          </div>
        </div>

        <div v-if="!everyPair" class="field">
          <div class="spread">
            <div class="caption">{{ translating ? t('目标语言') : t('生成语言') }}
              <small>{{ activeLanguages.length }} / {{ LANGS.length - Number(translating) }}</small>
            </div>
            <div class="actions">
              <button @click="choices = [...LANGS]">{{ t('全选') }}</button>
              <button @click="choices = []">{{ t('清空') }}</button>
            </div>
          </div>
          <div class="languages">
            <button v-for="l in LANGS" :key="l" :disabled="excluded(l)"
                    :aria-pressed="activeLanguages.includes(l)" @click="toggleLanguage(l)">
              <svg v-if="activeLanguages.includes(l)" viewBox="0 0 24 24"><path d="m4 12 5 5L20 6"/></svg>
              {{ l }}
            </button>
          </div>
        </div>

        <div class="lower">
          <div class="field">
            <div class="spread">
              <span class="caption">{{ t('评测范围') }} <small v-if="bank.length">{{ t('共 {0} 题', [bank.length]) }}</small></span>
              <div class="range-mode">
                <button :aria-pressed="!byId" @click="byId = false">{{ t('前 N 题') }}</button>
                <button :aria-pressed="byId" @click="byId = true">{{ t('指定题号') }}</button>
              </div>
            </div>
            <div v-if="bankError" class="error">{{ bankError }} <el-button link type="primary" @click="loadBank">{{ t('重试') }}</el-button></div>
            <small v-else-if="!bank.length">{{ t('正在加载题库…') }}</small>
            <el-input v-else-if="byId" v-model="qidList" clearable :aria-label="t('指定题号')" :placeholder="t('输入题号，用逗号或空格分隔')" />
            <div v-else class="line presets">
              <el-input-number v-model="limit" :min="1" :max="bank.length" :precision="0" :aria-label="t('题量')" />
              <button v-for="n in [1, 5, 10, 50, bank.length].filter((n,i,a) => n <= bank.length && i === a.lastIndexOf(n))"
                      :key="n" :aria-pressed="limit === n" @click="limit = n">{{ n === bank.length ? t('全部') : n }}</button>
            </div>
            <small v-if="rangeError" class="error">{{ rangeError }}</small>
            <small v-else-if="pendingIds.length" class="warning">
              {{ t('所选题目中有 {0} 题的本地语料待校验', [pendingIds.length]) }} · {{ pendingIds.map(id => '#' + id).join('、') }}
            </small>
          </div>
          <div class="parameters">
            <div class="field">
              <label for="samples">{{ t('采样次数') }}</label>
              <el-input-number id="samples" v-model="samples" :min="1" :max="5" :precision="0" />
              <small v-if="translating">{{ t('多次采样使用同一份源码') }}</small>
              <small v-else-if="precomputeCount">
                {{ t('每题每种语言') }} · {{ t('行为矩阵最大 {0}×{0}', [samples]) }}
              </small>
              <small v-else>{{ samples === 1 ? t('单次采样不计算行为矩阵') : t('每题每种语言') }}</small>
            </div>
            <div class="field">
              <label for="workers">{{ t('并发数') }}</label>
              <el-input-number id="workers" v-model="workers" :min="1" :max="8" :precision="0" />
              <small>{{ t('同时请求数') }}</small>
            </div>
          </div>
        </div>
      </div>

      <footer class="spread">
        <div class="summary">
          <span>{{ t('{0} 个模型', [selected.length]) }}</span>
          <span>{{ t('{0} 题', [rangeError ? 0 : ids.length]) }}</span>
          <span>{{ translating ? t('{0} 个翻译方向', [directions]) : t('{0} 种语言', [directions]) }}</span>
          <span>{{ t('采样 {0} 次', [samples || 0]) }}</span>
          <strong v-if="canStart">{{ t('计划评测 {0} 份代码', [(selected.length * ids.length * directions * samples).toLocaleString()]) }}</strong>
          <span v-if="batch">{{ t('批次') }} {{ batch }}</span>
        </div>
        <el-button type="primary" :loading="starting" :disabled="showcase || running || !canStart" @click="start">
          {{ running ? t('评测进行中…') : t('开始评测') }}
        </el-button>
      </footer>
    </section>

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
          <span style="font-size:var(--font-help)">{{ progress.label }}</span>
        </el-progress>
        <div style="margin-top:6px;color:var(--text-secondary);font-size:var(--font-help)">
          {{ progress.tip }}
          <span v-if="elapsed"> · {{ t('已用时') }} {{ elapsed }}</span>
          <span v-if="slotTotal"> · {{ t('期望槽位') }} {{ slotTotal }}</span>
        </div>
      </div>
      <div style="margin-bottom:8px;color:#666;font-size:var(--font-help)">
        {{ t('已判槽位') }}：{{ total }}
        <span v-if="status.message"> · {{ t(status.message) }}</span>
      </div>
      <el-alert v-if="status.gapfill?.view_mode === 'substitute-demo'" type="warning" :closable="false" show-icon style="margin-bottom:8px"
                :title="status.gapfill?.note || t('含其他模型生成的示例，仅供演示')" />
      <el-alert v-else-if="status.gapfill?.view_mode === 'original-model-patched'" type="info" :closable="false" show-icon style="margin-bottom:8px"
                :title="status.gapfill?.note || t('按原模型统计，含补判与补样')" />
      <ReferenceSummary v-if="status.references" :summary="status.references" />
      <el-table :data="Object.entries(status.models || {}).map(([name, m]) => ({ name, ...m }))" size="small" border>
        <el-table-column prop="name" :label="t('模型')" min-width="220" />
        <el-table-column prop="state" :label="t('状态')" width="120" />
        <el-table-column prop="generated" :label="t('有候选')" width="110" />
        <el-table-column prop="judged" :label="t('已判')" width="110" />
        <el-table-column prop="missing" :label="t('缺代码')" width="100" />
        <el-table-column prop="judge_failed" :label="t('判题未完成')" width="110" />
        <el-table-column v-if="status.gapfill?.view_mode === 'substitute-demo'" prop="substitute" :label="t('其中代写')" width="100" />
      </el-table>
      <div v-if="status.database" style="margin-top:10px;color:var(--text-secondary);font-size:var(--font-help)">
        {{ t('批次库') }}：{{ status.database }}
      </div>
    </el-card>

    <el-card shadow="never">
      <template #header>
        <div class="spread">
          <b>{{ t('历史批次') }}</b>
          <el-button size="small" @click="loadBatches">{{ t('刷新') }}</el-button>
        </div>
      </template>
      <el-table :data="batches" class="batch-history">
        <el-table-column prop="batch" :label="t('批次')" min-width="145" />
        <el-table-column :label="t('类型')" min-width="155">
          <template #default="{ row }">
            <el-tag size="small" :type="row.task === 'trans' ? 'warning' : 'info'" effect="plain">
              {{ row.task === 'trans'
                ? (row.source_mode === 'verified_reference' ? t('翻译 · 共用参考') : t('翻译 · 历史口径'))
                : t('生成') }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column :label="t('状态')" min-width="118">
          <template #default="{ row }">
            <el-tag :type="row.state === 'done' ? 'success' : row.state === 'failed' ? 'danger' : 'info'" size="small">
              {{ row.state === 'done' ? t('已完成') : row.state === 'failed' ? t('失败') : row.state === 'running' ? t('运行中') : row.state }}
            </el-tag>
            <div v-if="row.stage && row.stage !== row.state" class="batch-stage">{{ t('阶段') }} · {{ row.stage }}</div>
          </template>
        </el-table-column>
        <el-table-column :label="t('模型')" min-width="125">
          <template #default="{ row }">
            <el-popover v-if="row.models?.length > 1" trigger="click" :width="245" placement="bottom">
              <template #reference>
                <el-button link type="primary">{{ t('{0} 个模型', [row.models.length]) }} ▾</el-button>
              </template>
              <div class="batch-models"><div v-for="model in row.models" :key="model">{{ model }}</div></div>
            </el-popover>
            <span v-else>{{ row.models?.[0] || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column width="90">
          <template #header>
            <el-tooltip placement="top" :content="t('没有形成正式判定的槽位数（诊断、未验证或判题异常）')">
              <span>{{ t('未判定') }}</span>
            </el-tooltip>
          </template>
          <template #default="{ row }">
            <el-tag v-if="row.failed > 0" type="danger" size="small">{{ row.failed }}</el-tag>
            <span v-else class="batch-stage">{{ row.failed ?? '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="t('更新时间')" width="175">
          <template #default="{ row }">{{ row.updated_at?.replace('T', ' ') || '—' }}</template>
        </el-table-column>
        <el-table-column :label="t('操作')" width="90" fixed="right" align="center">
          <template #default="{ row }">
            <el-button size="small" type="primary" plain @click="open(row.batch)">{{ t('打开') }}</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

  </div>
</template>
<style scoped>
.batch-stage {color:var(--text-secondary); font-size:var(--font-help)}
.batch-models {line-height:1.85; overflow-wrap:anywhere; max-height:260px; overflow-y:auto}
.batch-history :deep(td.el-table__cell) {padding:12px 0}
.manage-link { font-size:var(--font-help); color:var(--color-primary); text-decoration:none }
.manage-link:hover { text-decoration:underline }
.empty-model { padding:14px; color:var(--text-secondary); font-size:var(--font-help) }
.config {
  container-type: inline-size;
  --accent: var(--color-primary, #4f6ef7);
  --el-color-primary: var(--accent);
  --line: var(--border-color, #e5e7eb);
  --muted: #68758b;
  background: white;
  border: 1px solid var(--line);
  border-radius: 12px;
  margin-bottom: 18px;
  color: var(--text-primary);
  font-size:var(--font-body);
}
.config-head, .spread, .line, .actions, .range-mode, .summary, .switcher {
  display: flex;
  align-items: center;
  gap: 12px;
}
.config-head, .spread { justify-content: space-between; flex-wrap: wrap }
.config-head { padding: 16px 24px; border-bottom: 1px solid var(--line) }
h2 { margin: 0; font-size: var(--font-section); font-weight: 600 }
.config button:not(.el-button) {
  display: inline-flex; align-items: center; justify-content: center; gap: 5px;
  font: inherit; font-size: var(--font-body); cursor: pointer; padding: 0;
  color: #546176; background: transparent; border: 0;
}
.config svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round }
.config button:not(.el-button):is(:hover, [aria-pressed=true], :focus-visible) {color:var(--accent)}
.switcher { background: #f1f3f8; padding: 4px; border-radius: 9px; gap: 3px }
.config .switcher button { padding: 8px 16px; border-radius: 6px; font-weight: 600; font-size:var(--font-body) }
.config .switcher button[aria-pressed=true] { background: white; box-shadow: 0 1px 4px #25396322 }
.config-body { display: grid; gap: 20px; padding: 22px 24px }
.dual, .lower { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 24px }
.field { display: flex; flex-direction: column; gap: 8px; min-width: 0 }
.field label:not(.el-checkbox), .caption { font-weight: 600; line-height: 22px }
.field small { font-size:var(--font-help); color: var(--muted); font-weight: 400; line-height: 1.5 }
.caption small, label small { margin-left: 6px }
.config .error { color: #c13333 }
.config .warning { color: #996006 }
.config :deep(.el-input__wrapper), .config :deep(.el-select__wrapper) { min-height: 36px; border-radius: 6px }
.config :deep(.el-input-number) { width: 100%; line-height: 34px }
.config :deep(.el-input-number .el-input__wrapper) { padding: 0 28px }
.config :deep(.el-input-number [role=button]) { width: 26px }
.reference-source { display: flex; align-items: center; min-height: 36px; color: var(--el-color-success-dark-2); font-size: var(--font-body) }
.translation .el-checkbox { flex: none }
.languages { display: grid; grid-template-columns: repeat(10,minmax(0,1fr)); gap: 8px }
.config .languages button, .config .presets button {
  border: 1px solid #dce1eb; border-radius: 6px; height: 36px; font-weight: 500;
}
.config :is(.languages,.presets) button:is([aria-pressed=true],:hover):enabled {
  color: #385adb; background: #f1f4ff; border-color: #a9baff;
}
.config .languages button:disabled { color: #949eaf; background: #f7f8fa; cursor: not-allowed; border-style: dashed }
.languages svg { width: 13px; stroke-width: 3 }
.config .actions button, .config .range-mode button[aria-pressed=true] { color: var(--accent); font-weight: 600 }
.range-mode button + button, .actions button + button { border-left: 1px solid var(--line); padding-left: 12px }
.lower { border-top: 1px solid var(--line); padding-top: 18px }
.presets { gap: 6px; flex-wrap: wrap }
.presets .el-input-number { flex: 1.4 0 106px; max-width: 180px }
.config .presets button { flex: 1 0 30px }
.config .presets button:last-child { flex-basis: 48px }
.parameters { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(100px,1fr); gap: 14px }
.config footer { padding: 16px 24px; border-top: 1px solid var(--line); background: #f9faff; border-radius: 0 0 12px 12px }
.summary { gap: 6px 0; flex-wrap: wrap; color: #52617a; font-size:var(--font-help) }
.summary span + span::before { content: '·'; margin: 0 9px; color: #929eb3 }
.summary strong { margin-left: 16px; color: var(--accent) }
.config footer .el-button { min-width: 126px; height: 38px; border-radius: 7px; font-weight: 600 }
@container (max-width: 1100px) {
  .languages { grid-template-columns: repeat(5,minmax(0,1fr)) }
  .dual, .lower { grid-template-columns: repeat(2,minmax(0,1fr)); gap: 18px }
  .parameters { gap: 10px }
}
@container (max-width: 790px) {
  .lower { grid-template-columns: 1fr }
  .presets { max-width: 480px }
}
@container (max-width: 610px) {
  .dual { grid-template-columns: 1fr }
  .languages { grid-template-columns: repeat(3,minmax(0,1fr)) }
  .config-head, .config-body, .config footer { padding: 16px }
  .parameters { grid-template-columns: repeat(auto-fit, minmax(105px,1fr)); grid-auto-flow: row }
  .config footer .el-button { width: 100% }
  .config .switcher button { padding: 8px 10px }
}
@container (max-width: 370px) {
  .languages { grid-template-columns: 1fr 1fr }
}
</style>
