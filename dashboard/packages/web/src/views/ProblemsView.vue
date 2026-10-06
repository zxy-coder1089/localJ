<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getProblems } from '@/api'
import type { Problem } from '@/types'

const loading = ref(false)
const err = ref('')
const rows = ref<Problem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(30)
const q = ref('')
const ftOnly = ref(true)
const fixedOnly = ref(false)

async function load(reset = false) {
  if (reset) page.value = 1
  loading.value = true
  err.value = ''
  try {
    const r = await getProblems({
      q: q.value || undefined,
      ft_only: ftOnly.value ? '1' : undefined,
      fixed_only: fixedOnly.value ? '1' : undefined,
      page: page.value,
      page_size: pageSize.value,
    })
    rows.value = r.data.data
    total.value = r.data.total
  } catch (e: any) {
    err.value = e?.message || String(e)
  } finally {
    loading.value = false
  }
}

onMounted(() => load())
</script>

<template>
  <div>
    <el-card shadow="never" style="margin-bottom: 14px;">
      <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <el-input v-model="q" placeholder="题号或标题" style="width:220px" clearable
                  @keyup.enter="load(true)" @clear="load(true)" />
        <el-checkbox v-model="ftOnly" @change="load(true)">只看 100 题评测集</el-checkbox>
        <el-checkbox v-model="fixedOnly" @change="load(true)">只看本次修过语料的题</el-checkbox>
        <el-button type="primary" @click="load(true)">搜索</el-button>
        <span style="font-size:12px;opacity:.6">
          「语料」是本地评测该题用的用例条数；0 表示不在本地评测集内（对拍时会被归为「无本地语料」）
        </span>
      </div>
    </el-card>

    <el-alert v-if="err" type="error" :title="`加载失败：${err}`" :closable="false" show-icon
              style="margin-bottom:14px" />

    <el-card shadow="never">
      <template #header>
        <span style="font-weight:600">题目</span>
        <span style="font-size:12px;opacity:.6;margin-left:8px">共 {{ total.toLocaleString() }} 题</span>
      </template>
      <el-table :data="rows" size="small" border v-loading="loading">
        <el-table-column label="题号" width="90">
          <template #default="{ row }">
            <router-link :to="`/problems/${row.qid}`" style="color:#409eff">q{{ row.qid }}</router-link>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="240" />
        <el-table-column prop="difficulty" label="难度" width="100">
          <template #default="{ row }">
            <span v-if="row.difficulty">{{ row.difficulty }}</span>
            <span v-else style="opacity:.35">—</span>
          </template>
        </el-table-column>
        <el-table-column label="评测集" width="90" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.in_ft_test" type="success" size="small" effect="plain">是</el-tag>
            <span v-else style="opacity:.35">—</span>
          </template>
        </el-table-column>
        <el-table-column label="语料条数" width="110" align="right">
          <template #default="{ row }">
            <b v-if="row.corpus_cases" style="color:#409eff">{{ row.corpus_cases }}</b>
            <span v-else style="opacity:.35">无</span>
          </template>
        </el-table-column>
        <el-table-column label="基准题" width="120" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.is_generation_benchmark" size="small" effect="plain" style="margin-right:4px">生成</el-tag>
            <el-tag v-if="row.is_translation_benchmark" size="small" type="warning" effect="plain">翻译</el-tag>
            <span v-if="!row.is_generation_benchmark && !row.is_translation_benchmark" style="opacity:.35">—</span>
          </template>
        </el-table-column>
        <el-table-column label="链接" width="90" align="center">
          <template #default="{ row }">
            <a v-if="row.url" :href="row.url" target="_blank" style="color:#409eff">LeetCode</a>
            <span v-else style="opacity:.35">—</span>
          </template>
        </el-table-column>
      </el-table>

      <div style="margin-top:14px;text-align:right">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[30, 50, 100]"
          layout="total, sizes, prev, pager, next"
          @current-change="() => load()"
          @size-change="() => load(true)"
        />
      </div>
    </el-card>
  </div>
</template>
