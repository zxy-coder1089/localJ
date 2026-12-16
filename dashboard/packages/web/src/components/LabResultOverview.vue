<script setup lang="ts">
import { t } from '@/i18n'
import type { Candidate, ResultGroup } from '@/types/lab'

defineProps<{
  group: ResultGroup
  requestedCandidates: number
  probes: number
}>()

const emit = defineEmits<{ compare: [left: number, right: number] }>()
const percent = (value?: number | null) => value == null ? t('待计算') : `${(value * 100).toFixed(1)}%`
const uncertainty = (value?: number | null) => value == null ? t('待计算') : value.toFixed(3)
const verdictTone = (candidate: Candidate) => !candidate.verdict?.ac_status
  ? 'pending' : candidate.verdict.ac_status === 'Accepted' ? 'accepted' : 'rejected'
const cellStyle = (value: number) => {
  const amount = Math.max(0, Math.min(1, value))
  return amount >= 0.6
    ? { backgroundColor: `hsl(229 65% ${48 - (amount - 0.6) * 22}%)`, color: '#fff' }
    : { backgroundColor: `hsl(229 80% ${97 - amount * 34}%)`, color: '#1e293b' }
}
</script>

<template>
  <section class="result-overview">
    <div class="result-metrics">
      <article class="result-metric uncertainty-metric">
        <div class="metric-heading">
          <span>{{ t('行为不确定性 U') }}</span>
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 17V7m5 10V4m6 13v-7m5 7V6" /></svg>
        </div>
        <strong class="metric-value">{{ uncertainty(group.metrics?.uncertainty) }}</strong>
        <p class="metric-caption">{{ t('0 集中 · 1 分散') }}</p>
      </article>
      <article class="result-metric">
        <div class="metric-heading">
          <span>{{ group.corpus_count ? t('全部本地测试通过率') : group.corpus_evidence?.evidence_level === 'official_examples_only' ? t('公开示例验证通过率') : t('本地验证通过率') }}</span>
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m8 12 3 3 5-6M12 3l8 3v6c0 4-5 7-8 9-3-2-8-5-8-9V6l8-3Z" /></svg>
        </div>
        <strong class="metric-value">{{ percent(group.local_pass_rate) }}</strong>
        <p class="metric-caption">{{ group.corpus_count || group.validation_count }} {{ t('个测试输入') }}<span v-if="group.probe_selection?.private_validation_count != null"> {{ t('· 分离验证含补充') }} {{ group.probe_selection.private_validation_count }} {{ t('个') }}</span></p>
      </article>
      <article class="result-metric">
        <div class="metric-heading">
          <span>{{ t('两两行为一致率') }}</span>
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="3" y="7" width="12" height="13" rx="3" /><rect x="9" y="3" width="12" height="13" rx="3" /></svg>
        </div>
        <strong class="metric-value">{{ percent(group.metrics?.mean_pairwise_agreement) }}</strong>
        <p class="metric-caption">{{ t('仅在共享探测输入上比较') }}</p>
      </article>
      <article class="result-metric">
        <div class="metric-heading">
          <span>{{ t('已生成候选代码') }}</span>
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m8 7-5 5 5 5m8-10 5 5-5 5m-3-13-2 16" /></svg>
        </div>
        <strong class="metric-value">{{ group.candidates.filter(candidate => candidate.code).length }}<span class="metric-denominator"> / {{ requestedCandidates }}</span></strong>
        <p class="metric-caption">{{ probes || '—' }} {{ t('个探测输入') }}</p>
      </article>
    </div>

    <div v-if="group.metrics?.matrix" class="behavior-panels">
      <section class="overview-panel matrix-panel">
        <header class="panel-heading">
          <h3>{{ t('行为一致矩阵') }}</h3>
          <p>{{ t('点击格子查看逐输入对比') }}</p>
        </header>
        <div class="matrix-scroll">
          <div class="agreement-matrix" :style="{ gridTemplateColumns: `26px repeat(${group.metrics.matrix.length}, 34px)` }">
            <span aria-hidden="true"></span>
            <span v-for="(_, column) in group.metrics.matrix" :key="`column-${column}`" class="matrix-label">{{ column + 1 }}</span>
            <template v-for="(row, left) in group.metrics.matrix" :key="`row-${left}`">
              <span class="matrix-label">{{ left + 1 }}</span>
              <button v-for="(cell, right) in row" :key="`cell-${left}-${right}`" type="button" class="matrix-cell"
                :title="t('候选 {0} / {1}：{2}', [left + 1, right + 1, Number(cell.toFixed(2))])"
                :aria-label="t('候选 {0} / {1}：{2}', [left + 1, right + 1, Number(cell.toFixed(2))])"
                :style="cellStyle(cell)" @click="emit('compare', left, right)">{{ Number(cell.toFixed(2)) }}</button>
            </template>
          </div>
        </div>
        <div class="matrix-legend"><span>{{ t('相似度') }}</span><span>0</span><span class="legend-scale" aria-hidden="true"></span><span>1</span></div>
      </section>

      <section class="overview-panel verdict-panel">
        <header class="panel-heading verdict-heading">
          <div><h3>{{ t('候选判定') }}</h3><p>{{ t('独立验证') }} · {{ group.validation_count }} {{ t('个测试输入') }}</p></div>
          <span class="candidate-count">{{ group.candidates.length }}</span>
        </header>
        <div class="verdict-table-scroll">
          <table class="verdict-table">
            <thead><tr><th scope="col">{{ t('候选') }}</th><th scope="col">{{ t('判定') }}</th><th scope="col">{{ t('验证通过') }}</th><th scope="col">{{ t('运行耗时') }}</th><th scope="col">{{ t('内存占用') }}</th></tr></thead>
            <tbody>
              <tr v-for="candidate in group.candidates" :key="candidate.id">
                <th scope="row"><span class="candidate-name"><span class="candidate-avatar" :class="{ 'is-center': candidate.selected }">{{ candidate.index }}</span><span>{{ t('候选') }} {{ candidate.index }}</span><span v-if="candidate.selected" class="center-mark" :title="t('行为中心候选')" :aria-label="t('行为中心候选')"><svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="m8 2 1.8 3.6 4 .6-2.9 2.8.7 4L8 11.1l-3.6 1.9.7-4L2.2 6.2l4-.6L8 2Z" /></svg></span></span></th>
                <td><span class="verdict-status" :class="verdictTone(candidate)"><span class="status-dot" aria-hidden="true"></span>{{ candidate.verdict?.ac_status || t('未验证') }}</span></td>
                <td class="numeric">{{ candidate.verdict ? `${candidate.verdict.total_correct} / ${candidate.verdict.total_testcases}` : '—' }}</td>
                <td class="numeric secondary">{{ candidate.verdict?.runtime || '—' }}</td>
                <td class="numeric secondary">{{ candidate.verdict?.memory || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.result-overview { --overview-border: #e4e9f2; --overview-muted: #64748b; color: #243247; margin-bottom: 20px; }
.result-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
.result-metric { min-width: 0; padding: 17px 18px 15px; border: 1px solid var(--overview-border); border-radius: 12px; background: #fff; }
.uncertainty-metric { border-color: #dce2ff; background: linear-gradient(120deg, #f4f6ff, #fafbff); }
.metric-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; color: #526178; font-size:var(--font-help); font-weight: 500; line-height: 1.5; }
.metric-heading svg { width: 18px; height: 18px; flex: 0 0 18px; color: #8b9ab0; stroke: currentColor; stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; }
.uncertainty-metric .metric-heading svg { color: #687deb; }
.metric-value { display: block; margin: 10px 0 6px; color: #1e293b; font-size:var(--font-stat); font-weight: 650; line-height: 1.15; letter-spacing: -1px; font-variant-numeric: tabular-nums; }
.uncertainty-metric .metric-value { color: #4c60ce; }
.metric-denominator { color: #8793a5; font-size: 20px; font-weight: 500; letter-spacing: -.4px; }
.metric-caption { margin: 0; color: var(--overview-muted); font-size:var(--font-caption); line-height: 1.65; }
.behavior-panels { display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 16px; align-items: start; }
.overview-panel { min-width: 0; overflow: hidden; border: 1px solid var(--overview-border); border-radius: 12px; background: #fff; }
.panel-heading { padding: 17px 18px 13px; }
.panel-heading h3 { margin: 0; font-size:var(--font-body); font-weight: 600; line-height: 1.5; letter-spacing: -.15px; }
.panel-heading p { margin: 4px 0 0; color: var(--overview-muted); font-size:var(--font-caption); line-height: 1.6; }
.matrix-scroll { overflow-x: auto; padding: 0 18px 2px; }
.agreement-matrix { display: grid; gap: 3px; width: max-content; padding: 3px 3px 3px 0; }
.matrix-label { display: flex; height: 23px; align-items: center; justify-content: center; color: #64748b; font-size:var(--font-caption); font-weight: 500; font-variant-numeric: tabular-nums; }
.matrix-cell { display: flex; height: 34px; align-items: center; justify-content: center; padding: 0; border: 0; border-radius: 5px; font-family: inherit; font-size:var(--font-caption); font-weight: 500; line-height: 1; font-variant-numeric: tabular-nums; cursor: pointer; transition: box-shadow .15s ease; }
.matrix-cell:hover { position: relative; z-index: 1; box-shadow: 0 0 0 2px #fff, 0 0 0 3px #5b75ed; }
.matrix-cell:focus-visible { position: relative; z-index: 1; outline: 2px solid #243c9d; outline-offset: 2px; }
.matrix-legend { display: flex; align-items: center; gap: 7px; padding: 13px 21px 17px; color: var(--overview-muted); font-size:var(--font-caption); }
.matrix-legend > span:first-child { margin-right: auto; }
.legend-scale { width: 76px; height: 5px; border-radius: 9px; background: linear-gradient(90deg, #f1f3fd, #a6b5f8 59%, #2b48ca 60%, #233aaf); }
.verdict-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.candidate-count { display: inline-flex; min-width: 25px; height: 25px; align-items: center; justify-content: center; padding: 0 7px; border-radius: 7px; background: #f1f4f9; color: #526178; font-size:var(--font-help); font-weight: 600; font-variant-numeric: tabular-nums; }
.verdict-table-scroll { max-height: 355px; overflow: auto; padding: 0 18px 9px; }
.verdict-table { width: 100%; border-collapse: collapse; text-align: left; font-size:var(--font-help); white-space: nowrap; }
.verdict-table thead { position: sticky; top: 0; z-index: 1; background: #fff; }
.verdict-table thead th { padding: 0 12px 10px 0; border-bottom: 1px solid var(--overview-border); color: var(--overview-muted); font-size:var(--font-caption); font-weight: 500; }
.verdict-table tbody td, .verdict-table tbody th { height: 43px; padding: 8px 12px 8px 0; border-bottom: 1px solid #edf0f5; font-weight: 400; }
.verdict-table tbody tr:last-child > * { border-bottom: 0; }
.verdict-table tbody tr:hover { background: #fafbfe; }
.verdict-table th:last-child, .verdict-table td:last-child { padding-right: 0; }
.candidate-name { display: flex; align-items: center; gap: 8px; color: #334155; font-weight: 500; }
.candidate-avatar { display: inline-flex; width: 23px; height: 23px; flex: 0 0 23px; align-items: center; justify-content: center; border: 1px solid #e7ebf3; border-radius: 6px; background: #f7f9fc; color: #64748b; font-size:var(--font-caption); }
.candidate-avatar.is-center { border-color: #dce3ff; background: #eef2ff; color: #4c60ce; }
.center-mark { display: inline-flex; color: #6274d5; }
.center-mark svg { width: 12px; height: 12px; stroke: currentColor; stroke-width: 1.4; stroke-linecap: round; stroke-linejoin: round; }
.verdict-status { display: inline-flex; align-items: center; gap: 6px; padding: 3px 8px; border: 1px solid transparent; border-radius: 6px; font-size:var(--font-caption); font-weight: 500; line-height: 1.4; }
.verdict-status.accepted { border-color: #d7eee3; background: #f0faf5; color: #23724f; }
.verdict-status.rejected { border-color: #f5dddd; background: #fff4f4; color: #ad4545; }
.verdict-status.pending { border-color: #e4e9f0; background: #f5f7fa; color: #64748b; }
.status-dot { width: 5px; height: 5px; flex: 0 0 5px; border-radius: 50%; background: currentColor; }
.numeric { font-variant-numeric: tabular-nums; }
.secondary { color: var(--overview-muted); }
@media (max-width: 1100px) { .result-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 820px) { .behavior-panels { grid-template-columns: minmax(0, 1fr); } .matrix-scroll { padding-bottom: 5px; } .matrix-legend { max-width: 280px; } .verdict-table { min-width: 440px; } }
@media (max-width: 440px) { .result-metrics { gap: 9px; } .result-metric { padding: 13px 12px; } .metric-heading { font-size:var(--font-caption); gap: 6px; } .metric-heading svg { display: none; } .metric-value { font-size:var(--font-stat); } .metric-denominator { font-size: 17px; } .panel-heading { padding: 14px; } .matrix-scroll { padding-left: 14px; padding-right: 14px; } .verdict-table-scroll { padding-left: 14px; padding-right: 14px; } }
@media (prefers-reduced-motion: reduce) { .matrix-cell { transition: none; } }
</style>
