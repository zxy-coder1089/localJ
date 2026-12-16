<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { t, problemTitle } from '@/i18n'
import CorrectnessEvidence from '@/components/CorrectnessEvidence.vue'
import * as lab from '@/api/lab'
import type { Catalog, CatalogProblem } from '@/types/lab'

const router = useRouter()
const error = ref('')
const catalog = ref<Catalog>({ problems: [], languages: [] })
const pendingTotal = computed(() => {
  const counts = catalog.value.counts
  return counts ? Math.max(0, counts.total - counts.ready) : 0
})
const langLabel = (key: string) => catalog.value.languages.find(x => x.key === key)?.label || key
const questionQuery = ref('')
const questionScope = ref('all')
watch(pendingTotal, count => {
  if (!count && questionScope.value === 'pending') questionScope.value = 'all'
})
const questionDifficulty = ref('')
const questionPage = ref(1)
const scopeColor = (p: CatalogProblem) => !p.ready ? 'warning' : p.scope === 'extension' ? 'info' : 'success'
const scopeLabel = (p: CatalogProblem) => !p.ready ? t('待校验') : p.lab_evidence ? p.lab_evidence.evidence_level === 'reviewed_protocol_oracles' ? t('协议语料已通过门禁') : t('独立答案语料已通过门禁') : p.generated_cases >= 12 ? t("补充测试已验证") : p.scope === 'bank' ? t('本地语料就绪') : p.scope === 'ft100' ? t('历史基准') : p.scope === 'extension' ? t("仅公开示例") : t("按需构建判题证据")
const caseCount = (p: CatalogProblem) => p.lab_evidence?.case_count ?? p.corpus_cases
const generatedCount = (p: CatalogProblem) => p.lab_evidence?.generated_count ?? p.generated_cases
const caseLabel = (p: CatalogProblem) => p.evidence_level === 'official_examples_only' ? t("公开示例") : t("本地测试")
function caseSummary(p: CatalogProblem) {
  const extra = generatedCount(p)
  return extra ? t('{0} 条{1} · 补充 {2} 条', [caseCount(p), caseLabel(p), extra])
    : t('{0} 条{1}', [caseCount(p), caseLabel(p)])
}
const languages = (p: CatalogProblem) => p.generation_languages || p.available_languages
const matchesScope = (p: CatalogProblem, scope: string) => scope === 'all' || (scope === 'pending' ? !p.ready : scope === 'ready' ? p.ready : scope === 'generated' ? generatedCount(p) >= 12 : p.scope === scope)
const questionList = computed(() => {
  const text = questionQuery.value.trim().toLowerCase().replace(/^q(?=\d+$)/, '')
  return catalog.value.problems.filter(p => matchesScope(p, questionScope.value)
    && (!questionDifficulty.value || p.difficulty === questionDifficulty.value)
    && (/^\d+$/.test(text) ? String(p.qid) === text : !text || `${p.qid} ${p.title} ${problemTitle(p)} ${p.tags.join(' ')}`.toLowerCase().includes(text)))
})
const questionRows = computed(() => questionList.value.slice((questionPage.value - 1) * 20, questionPage.value * 20))
watch([questionQuery, questionScope, questionDifficulty], () => { questionPage.value = 1 })

function message(e: unknown) {
  const err = e as { response?: { data?: { error?: string } }; message?: string }
  return err.response?.data?.error || err.message || String(e)
}
const catalogLoading = ref(true)
const CATALOG_CACHE_KEY = 'mcibench.catalog.v3'
const CATALOG_TTL = 10 * 60 * 1000

function readCatalogCache(): Catalog | null {
  try {
    const raw = sessionStorage.getItem(CATALOG_CACHE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { at: number; data: Catalog }
    if (!parsed?.data || Date.now() - parsed.at > CATALOG_TTL) return null
    return parsed.data
  } catch { return null }
}

function writeCatalogCache(data: Catalog) {
  try { sessionStorage.setItem(CATALOG_CACHE_KEY, JSON.stringify({ at: Date.now(), data })) } catch { /* 忽略配额错误 */ }
}

// 手动刷新时跳过浏览器缓存。
async function loadCatalog(force = false) {
  if (catalogLoading.value && force) return
  error.value = ''
  if (!force) {
    const cached = readCatalogCache()
    if (cached) { catalog.value = cached; catalogLoading.value = false }
  }
  catalogLoading.value = true
  try {
    const c = await lab.catalog()
    catalog.value = c.data
    writeCatalogCache(c.data)
  } catch (e) { error.value = message(e) }
  finally { catalogLoading.value = false }
}

function chooseQuestion(problem: CatalogProblem) {
  router.push({ path: '/eval', query: { qid: String(problem.qid) } })
}

function showPending() {
  questionScope.value = 'pending'
  questionQuery.value = ''
  questionDifficulty.value = ''
  questionPage.value = 1
}

onMounted(() => loadCatalog())
</script>

<template>
  <div class="question-bank">
    <el-alert v-if="error" type="error" :title="t(error)" :closable="false" show-icon />
    <el-alert v-if="catalog.warning" type="warning" :title="t(catalog.warning)" :closable="false" />
    <el-card shadow="never" class="management-card">
      <div class="catalog-summary">
        <template v-if="catalog.counts">
          <span class="bank-stat">{{ t('题库总量') }} <b>{{ catalog.counts.total.toLocaleString() }}</b></span>
          <span class="bank-stat">{{ t('本地语料就绪') }} <b>{{ catalog.counts.ready.toLocaleString() }}</b></span>
          <el-button v-if="pendingTotal" link type="primary" @click="showPending">
            {{ t('查看待校验的 {0} 题', [pendingTotal]) }} →
          </el-button>
        </template>
        <span v-else-if="catalogLoading">{{ t('题库加载中…') }}</span>
        <el-button class="refresh" :loading="catalogLoading" @click="loadCatalog(true)">{{ t('刷新') }}</el-button>
      </div>
      <div class="toolbar">
        <el-input v-model="questionQuery" :placeholder='t("搜索题号、标题或算法标签")' clearable class="search" />
        <el-select v-model="questionScope" :aria-label='t("题库范围")' class="scope"><el-option :label='t("可执行题目")' value="ready" /><el-option :label='t("已补充验证")' value="generated" /><el-option v-if="catalog.counts?.extension" :label='t("新增扩展题")' value="extension" /><el-option :label='t("历史 100 题")' value="ft100" /><el-option v-if="pendingTotal" :label='t("待校验")' value="pending" /><el-option :label='t("全部已收录")' value="all" /></el-select>
        <el-select v-model="questionDifficulty" :placeholder='t("全部难度")' clearable class="difficulty-filter"><el-option v-for="d in ['Easy','Medium','Hard']" :key="d" :label="d" :value="d" /></el-select>
        <span v-if="questionQuery.trim() || questionDifficulty || questionScope !== 'all'" class="muted count">
          {{ t('共 {0} 题', [questionList.length]) }}
        </span>
      </div>
      <div class="mobile-list">
          <el-empty v-if="!catalogLoading && !questionRows.length" :description='t("没有符合筛选条件的题目")' />
          <article v-for="p in questionRows" :key="p.qid" class="mobile-record">
            <div class="record-title"><b><span class="qid">#{{ p.qid }}</span> {{ problemTitle(p) }}</b><el-tag :type="scopeColor(p)">{{ scopeLabel(p) }}</el-tag></div>
            <p><span class="difficulty" :class="p.difficulty">{{ p.difficulty }}</span> · {{ caseSummary(p) }}</p>
            <p class="muted">{{ p.tags.join(' · ') }}</p>
            <p class="muted">{{ languages(p).map(langLabel).join(' / ') || t("等待门禁验证") }}</p>

            <CorrectnessEvidence :evidence="p.correctness_evidence" compact />
            <el-button link type="primary" :disabled="!(p.generation_available ?? p.ready)" @click="chooseQuestion(p)">{{ t("选题评测") }}</el-button>
          </article>
        </div>
      <el-table v-if="!catalogLoading || catalog.problems.length" class="desktop-table" :data="questionRows" :empty-text='t("没有符合筛选条件的题目")'>
          <el-table-column :label='t("题目")' min-width="230"><template #default="{ row }"><span class="qid">#{{ row.qid }}</span> <b>{{ problemTitle(row) }}</b><div class="muted">{{ row.tags.join(' · ') }}</div></template></el-table-column>
          <el-table-column :label="t('难度')" width="92">
            <template #default="{ row }"><span class="difficulty" :class="row.difficulty">{{ row.difficulty }}</span></template>
          </el-table-column>
          <el-table-column :label="t('正确性审计')" min-width="185"><template #default="{ row }"><CorrectnessEvidence :evidence="row.correctness_evidence" compact /></template></el-table-column>
          <el-table-column :label='t("评测依据")' min-width="152"><template #default="{ row }"><el-tag :type="scopeColor(row)">{{ scopeLabel(row) }}</el-tag><div class="muted cases">{{ caseSummary(row) }}</div></template></el-table-column>
          <el-table-column :label="t('可用语言')" width="122">
            <template #default="{ row }">
              <el-popover v-if="languages(row).length" trigger="click" :width="240" placement="bottom">
                <template #reference>
                  <el-button link type="primary">{{ t('{0} 种语言', [languages(row).length]) }} ▾</el-button>
                </template>
                {{ languages(row).map(langLabel).join(' · ') }}
              </el-popover>
              <span v-else class="muted">{{ t('等待门禁验证') }}</span>
            </template>
          </el-table-column>
          <el-table-column :label='t("操作")' width="96" fixed="right"><template #default="{ row }"><el-button link type="primary" :disabled="!(row.generation_available ?? row.ready)" @click="chooseQuestion(row)">{{ t("选题评测") }}</el-button></template></el-table-column>
        </el-table>
      <el-pagination v-model:current-page="questionPage" :pager-count="5" :page-size="20" :total="questionList.length" layout="prev, pager, next" small />
    </el-card>
  </div>
</template>

<style scoped src="../styles/management.css"></style>
<style scoped>
.catalog-summary {
  display:flex; align-items:center; flex-wrap:wrap; gap:12px 20px;
  margin-bottom:16px; color:var(--text-secondary);
}
.bank-stat {display:inline-flex; align-items:baseline; gap:10px}
.bank-stat + .bank-stat {border-left:1px solid var(--border-color); padding-left:20px}
.bank-stat b {color:var(--text-primary); font-size:21px; font-variant-numeric:tabular-nums}
.bank-stat + .bank-stat b {color:var(--color-primary)}
.catalog-summary .refresh {margin-left:auto}
.toolbar .search {width:min(340px,100%)}
.toolbar .scope {width:170px}
.toolbar .difficulty-filter {width:144px}
.qid {color:var(--text-secondary); font-weight:500; margin-right:5px; font-variant-numeric:tabular-nums}
.difficulty {font-size:var(--font-help); font-weight:600}
.Easy {color:#06785d}
.Medium {color:#985714}
.Hard {color:#bc3e51}
.cases {margin-top:4px}
.question-bank :deep(.correctness-evidence.compact) {margin:0; padding:0}
@media(max-width:800px) {
  .toolbar .search {width:100%}
  .toolbar .el-select {flex:1; min-width:110px}
  .catalog-summary {gap:10px; font-size:var(--font-help)}
  .bank-stat {flex-direction:column; gap:0}
  .bank-stat + .bank-stat {padding-left:10px}
  .bank-stat b {font-size:18px}
  .catalog-summary .refresh {padding:8px 10px}
}
.mobile-record > .el-button {margin-top:10px}
.question-bank :deep(.el-pagination) { margin-top:18px; justify-content:flex-end; flex-wrap:wrap }
.question-bank :deep(.el-alert) { margin-bottom:16px }
.toolbar .count { margin-left:auto }
</style>
