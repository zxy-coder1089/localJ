<script setup lang="ts">
import { t } from '@/i18n'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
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

const LANGS = ['C', 'C++', 'C#', 'Golang', 'Java', 'JavaScript', 'Python3', 'Rust']

const models = ref<{ id: string; name: string }[]>([])
const selected = ref<string[]>([])
const langs = ref<string[]>([...LANGS])
const workers = ref(4)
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
  starting.value = true
  try {
    const res = await startEval({
      models: selected.value,
      languages: langs.value,
      workers: workers.value,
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
        <el-form-item :label="t('模型')">
          <el-select v-model="selected" multiple filterable :placeholder="t('选择要评测的模型')" style="width:100%">
            <el-option v-for="m in models" :key="m.name" :label="m.name" :value="m.name" />
          </el-select>
        </el-form-item>
        <el-form-item :label="t('语言')">
          <el-select v-model="langs" multiple style="width:100%">
            <el-option v-for="l in LANGS" :key="l" :label="l" :value="l" />
          </el-select>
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
            {{ t('题目来自当前评测题库（500 题）') }}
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