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
}

/** 可选模型：来自 lab 配置的模型档案 */
export function listEvalModels() {
  return api.get<{ data: { id: string; name: string; model_name: string }[] }>('/lab/models')
}

/** 启动一次批量评测 */
export function startEval(payload: {
  models: string[]
  languages?: string[]
  skip_generate?: boolean
  workers?: number
}) {
  return api.post<{ batch: string; models: string[]; log: string }>('/eval/start', payload)
}

export function getEvalStatus(batch: string) {
  return api.get<EvalStatus>('/eval/status', { params: { batch } })
}

/** 为该批次起一个独立实例，返回可访问地址 */
export function serveBatch(batch: string) {
  return api.post<{ url: string; database: string }>('/eval/serve', null, { params: { batch } })
}

export function listEvalBatches() {
  return api.get<{ data: EvalBatchSummary[] }>('/eval/batches')
}
