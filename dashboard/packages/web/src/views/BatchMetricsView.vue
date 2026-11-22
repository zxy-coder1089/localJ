<script setup lang="ts">
import { t } from '@/i18n'
import { onMounted, ref } from 'vue'
import { getBatchMetrics, listEvalBatches, type BatchMetrics, type EvalBatchSummary } from '@/api/eval'

const batches = ref<EvalBatchSummary[]>([])
const current = ref('')
const metrics = ref<BatchMetrics | null>(null)
const err = ref('')
const loading = ref(false)
const expanded = ref<string[]>([])

async function load(batch: string) {
  err.value = ''
  metrics.value = null
  current.value = batch
  if (!batch) return
  loading.value = true
  try {
    metrics.value = (await getBatchMetrics(batch)).data
    expanded.value = Object.keys(metrics.value.models)
  } catch (e: any) {
    err.value = e?.response?.data?.error || e?.message || String(e)
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    batches.value = (await listEvalBatches()).data.data
    const withData = batches.value[0]
    if (withData) await load(withData.batch)
  } catch (e: any) {
    err.value = e?.message || String(e)
  }
})
</script>

<template>
  <div v-loading="loading">
    <el-alert v-if="err" type="error" :title="err" :closable="false" show-icon style="margin-bottom:12px" />

    <el-card shadow="never" style="margin-bottom:14px">
      <template #header><b>{{ t('批次指标') }}</b></template>
      <el-select v-model="current" style="width:320px" @change="load">
        <el-option v-for="b in batches" :key="b.batch" :label="b.batch" :value="b.batch" />
      </el-select>
      <span style="margin-left:12px;color:#888;font-size:12px">
        {{ t('只有多候选（samples>1）的批次才有指标') }}
      </span>
    </el-card>

    <el-card v-if="metrics" shadow="never">
      <template #header>
        <b>{{ t('候选一致性') }}</b>
        <el-tag size="small" style="margin-left:10px">{{ metrics.samples }} {{ t('个候选') }}</el-tag>
      </template>
      <el-table :data="Object.entries(metrics.models).map(([m, v]) => ({ model: m, ...v }))" size="small" border>
        <el-table-column type="expand">
          <template #default="{ row }">
            <el-table :data="Object.entries(row.per_lang).map(([l, v]) => ({ lang: l, ...(v as any) }))"
                      size="small" border style="margin:8px 24px">
              <el-table-column prop="lang" :label="t('语言')" width="120" />
              <el-table-column prop="slots" :label="t('槽位')" width="90" />
              <el-table-column :label="t('pass@1')" width="100">
                <template #default="{ row: r }">{{ (r.pass1 * 100).toFixed(1) }}%</template>
              </el-table-column>
              <el-table-column :label="t('pass@N')" width="100">
                <template #default="{ row: r }">{{ (r.passN_rate * 100).toFixed(1) }}%</template>
              </el-table-column>
              <el-table-column prop="unstable" :label="t('不稳定槽位')" width="110" />
            </el-table>
          </template>
        </el-table-column>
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
  </div>
</template>
