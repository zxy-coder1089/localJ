import axios from 'axios'

const api = axios.create({ baseURL: '/api/v1', timeout: 60000 })

export interface GapfillCounts {
  target?: number
  generated?: number
  judged?: number
  missing?: number
  judge_failed?: number
  diagnostic?: number
  failed?: number
}

export interface GapfillMeta {
  view_mode?: 'original-model-patched' | 'substitute-demo' | string
  stage?: string
  note?: string
  run?: string | string[]
  substitute_model?: string
  substitute_total?: number
  counts?: GapfillCounts
}

export interface SubstituteMeta {
  model?: string
  total?: number
  counts?: Record<string, number>
  note?: string
}

export interface EvalBatchModel {
  generated?: number
  judged?: number
  missing?: number
  judge_failed?: number
  diagnostic?: number
  failed?: number
  substitute?: number
  original_judged?: number
  state?: string
}

export interface ReferenceSummary {
  total: number
  verified: number
  skipped: { qid: number; src: string; reason: string; detail?: string }[]
}

interface TranslationInfo {
  source_mode?: 'verified_reference'
  references?: ReferenceSummary
}

export interface EvalStatus extends TranslationInfo {
  reference_total?: number
  reference_done?: number
  slots_eligible?: number
  batch: string
  state: string
  stage: string
  models: Record<string, EvalBatchModel>
  database: string
  started_at?: string
  updated_at?: string
  message?: string
  qids?: number[]
  languages?: string[]
  /** 每模型期望槽位数 = 记录数 × 采样数，进度条用 */
  slots_expected?: number
  /** 行为矩阵：已完成题数 / 总题数 */
  behavior_done?: number
  behavior_total?: number
  gapfill?: GapfillMeta
  counts?: GapfillCounts
  substitute?: SubstituteMeta
  /** 任务类型：gen（默认）或 trans */
  task?: 'gen' | 'trans'
  /** 翻译批次：源语言标签与目标语言标签 */
  src?: string
  targets?: string[]
}

export interface EvalBatchSummary {
  source_mode?: string
  batch: string
  state: string
  stage: string
  /** gen=代码生成；trans=代码翻译 */
  task?: string
  models: string[]
  database: string
  updated_at: string
  /** 判题失败的槽位数（多为 Docker 掉线），非 0 说明数据不完整 */
  failed?: number
}

/** 可选模型：来自 lab 配置的模型档案 */
export function listEvalModels() {
  return api.get<{ data: { id: string; name: string; model_name: string }[] }>('/lab/models')
}

/** 启动一次批量评测 */
export function startEval(payload: {
  models: string[]
  languages?: string[]
  batch?: string
  skip_generate?: boolean
  workers?: number
  limit?: number
  samples?: number
  behavior?: number
  qids?: string
  task?: 'gen' | 'trans'
  src_lang?: string
  source_mode?: 'verified_reference'
}) {
  return api.post<{ batch: string; models: string[]; log: string }>('/eval/start', payload)
}

export function getEvalStatus(batch: string) {
  return api.get<EvalStatus>('/eval/status', { params: { batch } })
}

export interface BatchSummary {
  batch: string
  total: number
  models: { model: string; slots: number; accepted: number }[]
  klass: Record<string, number>
}

/** 批次摘要（直接读批次库，不起实例） */
export function getBatchSummary(batch: string) {
  return api.get<BatchSummary>('/eval/summary', { params: { batch } })
}

export interface BatchMetrics extends TranslationInfo {
  reference_sources?: { qid: number; src: string; origin: string; sha256: string }[]
  samples: number
  coverage?: Record<string, EvalBatchModel>
  gapfill?: GapfillMeta
  counts?: GapfillCounts
  substitute?: SubstituteMeta
  similarity?: { models: string[]; matrix: (number | null)[][]; verdict: (number | null)[][] }
  models: Record<string, {
    slots: number
    pass1: number
    passN_rate: number
    all_correct: number
    all_wrong: number
    unstable: number
    stability: number
    instability: number
    per_lang: Record<string, { slots: number; pass1: number; passN_rate: number; unstable: number }>
  }>
}

export interface BehaviorMatrix {
  batch: string
  qid: number
  cases: number
  /** 新口径为 code-mue-v1-spec-normalized；老缓存没有该字段 */
  method?: string
  models: Record<string, Record<string, {
    labels: string[]
    /** 老口径的 0/1 通过向量；MUE 口径下可能不存在 */
    vectors?: number[][]
    matrix: number[][] | null
    uncertainty?: number | null
    reason?: string
    mean_pairwise_agreement?: number | null
    behavior_groups?: number | null
    outcome_counts?: Record<string, number>
    selected?: string | null
    tokens?: string[][]
  }>>
}

/** 批次里出现过的题目 */
export function listBatchQids(batch: string) {
  return api.get<{ data: number[]; ready: number[]; active?: number[]; running?: number | null }>('/eval/qids', { params: { batch } })
}

interface MatrixResponse {
  status: 'idle' | 'queued' | 'running' | 'failed' | 'done'
  data?: BehaviorMatrix
  qid?: number
  active?: number[]
  running?: number | null
  ready?: number[]
  completed?: number
  total?: number
  ahead?: number
  message?: string
}
export function getBehaviorMatrix(batch: string, qid: number, action: 'read' | 'compute' | 'replay' = 'read') {
  const params = { batch, qid, force: action === 'replay' ? 1 : undefined }
  if (import.meta.env.VITE_SHOWCASE === '1' && action !== 'read') {
    return api.post<MatrixResponse>('/eval/behavior', null, { params, headers: { 'X-Matrix-Request': '1' } })
  }
  return api.get<MatrixResponse>('/eval/behavior', { params, timeout: 60000 })
}

/** 翻译槽位的失败用例明细（按需执行，可能要几十秒） */
export function getTransCase(batch: string, qid: number, src: string, tgt: string,
                             attempt: number, model?: string) {
  return api.get<{
    qid: number; lang: string; status: string; correct: number; total: number; cases: number
    compile_error?: string
    first_fail?: { index: number; status: string; kind: string | null;
      args: any; expected: any; actual: any } | null
  }>('/eval/trans/case', {
    params: { batch, qid, src, tgt, attempt, model }, timeout: 300000,
  })
}

/** 翻译批次某题的源程序/译文/判题结果 */
export function getTransDetail(batch: string, qid: number, model?: string, src?: string) {
  return api.get<{
    batch: string
    qid: number
    src: string
    sources?: string[]
    model?: string
    targets: { key: string; label: string; attempts: {
      attempt: number; code: string; source_code: string
      status: string; correct: number; total: number
      substitute_generator?: string; source_substitute_generator?: string
    }[] }[]
  }>('/eval/trans', { params: { batch, qid, model, src }, timeout: 60000 })
}

export function getBatchMetrics(batch: string) {
  return api.get<BatchMetrics>('/eval/metrics', { params: { batch } })
}

/** 批次里的槽位（复用 /slots 的 batch 参数） */
export function getBatchSlots(batch: string, page = 1, size = 20) {
  return api.get<{ data: any[]; total: number }>('/slots', {
    params: { batch, scope: 'all', page, page_size: size },
  })
}

export function listEvalBatches() {
  return api.get<{ data: EvalBatchSummary[] }>('/eval/batches')
}
