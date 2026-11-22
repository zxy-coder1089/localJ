import axios from 'axios'

const api = axios.create({ baseURL: '/api/v1', timeout: 60000 })

export interface EvalBatchModel {
  generated?: number
  judged?: number
  state?: string
}

export interface EvalStatus {
  batch: string
  state: string
  stage: string
  models: Record<string, EvalBatchModel>
  database: string
  started_at?: string
  updated_at?: string
  message?: string
}

export interface EvalBatchSummary {
  batch: string
  state: string
  stage: string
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

export interface BatchMetrics {
  samples: number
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
  models: Record<string, Record<string, {
    labels: string[]
    vectors: number[][]
    matrix: number[][]
  }>>
}

/** 批次里出现过的题目 */
export function listBatchQids(batch: string) {
  return api.get<{ data: number[]; ready: number[] }>('/eval/qids', { params: { batch } })
}

/** 行为相似性矩阵：有缓存返回 done，否则后台开算并返回 running */
export function getBehaviorMatrix(batch: string, qid: number) {
  return api.get<{ status: 'done' | 'running'; data?: BehaviorMatrix; qid?: number }>(
    '/eval/behavior', { params: { batch, qid }, timeout: 60000 })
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
