<script setup lang="ts">
import { t } from '@/i18n'
import type { ReferenceSummary } from '@/api/eval'

defineProps<{ summary: ReferenceSummary }>()
const reasons: Record<string, string> = {
  missing: '参考源码缺失',
  unverified_corpus: '测试语料未通过校验',
  rejected: '参考源码未通过判题',
  judge_error: '判题执行异常',
  inputs_changed: '验证期间输入有变动',
  read_error: '参考源码读取失败',
  compiler_memory: '编译器内存不足',
  infrastructure: '判题环境异常',
}
</script>

<template>
  <div class="reference-summary">
    <strong>{{ t('参考源码通过验证 {0}/{1}', [summary.verified, summary.total]) }}</strong>
    <details v-if="summary.skipped.length">
      <summary>{{ t('所有模型统一跳过 {0} 组，查看题号和原因', [summary.skipped.length]) }}</summary>
      <ul>
        <li v-for="item in summary.skipped" :key="item.qid + item.src">
          #{{ item.qid }} · {{ item.src }} · {{ t(reasons[item.reason] || item.reason) }}
          <span v-if="item.detail">({{ t(reasons[item.detail] || item.detail) }})</span>
        </li>
      </ul>
    </details>
  </div>
</template>

<style scoped>
.reference-summary { font-size: var(--font-body); margin: 0 0 12px; line-height: 1.65 }
summary { color: #925b06; cursor: pointer }
ul { max-height: 210px; overflow: auto; padding-left: 20px; margin: 4px 0 }
</style>
