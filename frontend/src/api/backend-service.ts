import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, string> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  const result = (await response.json()) as ActionResult
  if (!response.ok && !result.message) {
    return { ok: false, message: `动作接口返回 ${response.status}` }
  }
  return result
}

export async function fetchAvailableActions(key: string, id: number): Promise<string[]> {
  const response = await request(`/api/${key}/${id}/available-actions`)
  if (!response.ok) throw new Error('动作列表读取失败')
  const payload = (await response.json()) as { actions: string[] }
  return payload.actions
}

export type NightDetail = {
  analysis_id: number
  night: string
  baseline: { night: string; count: number | null; label: string }
  qualified: MaterialRow[]
  provisional: MaterialRow[]
  retained: MaterialRow[]
  excluded: MaterialRow[]
  photos: PhotoRow[]
  materials: (MaterialRow & { 可用范围: string[] })[]
  current_interval: { low: number; high: number; is_final: boolean } | null
  current_trend: string
  draft: ComparisonDraft | null
  draft_state: string
  formal_comparison: FormalComparison | null
  approved: boolean
  missing_segment: string
  gates: Record<string, boolean | string>
  save_options: string[]
  history: HistoryRow[]
}

export type MaterialRow = {
  id: number
  记录类型: string
  同夜归属: string
  参与个体数: string | number | null
  区间下限: number | null
  区间上限: number | null
  精确数量: number | null
  时段: string
  缺失时段: string
  status: string
  补证状态: string
  审核说明: string
  备注说明: string
  关联原记录: number | null
  专项补查编号: string
  派单状态: string
  原记录保留: boolean
  核查状态?: string
  核查数量?: number | null
  核查人?: string | null
  可用范围?: string[]
}

export type PhotoRow = {
  id: number
  拍摄对象: string
  拍摄时间: string
  同夜归属: string
  核查数量: number | null
  核查状态: string
  核查人: string | null
  备注说明: string
}

export type ComparisonDraft = {
  状态: string
  同夜归属: string
  基线夜: string
  基线数量: number | null
  基线说明: string
  数量区间: { 下限: number; 上限: number }
  区间是否最终: boolean
  趋势: string
  缺失时段: string
  派单编号: string
  来源观测: number[]
  被排除的次日记录: number[]
  暂存时间: string
}

export type FormalComparison = {
  状态: string
  核准状态: string
  同夜归属: string
  同夜数量: number
  基线夜: string
  基线数量: number | null
  趋势: string
  来源: { 模块: string; id: number; 备注: string; [k: string]: unknown }[]
  说明: string
  核准人?: string
  核准时间?: string
}

export type HistoryRow = {
  id: number
  snapshot_id?: number
  分析主题: string
  分析结论: string
  可视化产出: string
  同夜归属?: string
  同夜数量?: number
  基线数量?: number
  趋势?: string
  来源: string
  [k: string]: unknown
}

export async function loadNightDetail(id: number): Promise<NightDetail> {
  const response = await request(`/api/data_analysis/${id}/night-detail`)
  if (!response.ok) throw new Error('当夜分析详情读取失败')
  return (await response.json()) as NightDetail
}

export type SupplementWorkbench = {
  returned: MaterialRow[]
  special_tasks: MaterialRow[]
  pending_review: MaterialRow[]
  count: number
}

export async function loadSupplementWorkbench(): Promise<SupplementWorkbench> {
  const response = await request('/api/behavior_observe/supplement-workbench')
  if (!response.ok) throw new Error('补证待办读取失败')
  return (await response.json()) as SupplementWorkbench
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
