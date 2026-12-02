<template>
  <div v-if="entry" class="night-panel" data-testid="night-panel">
    <header class="night-head">
      <div>
        <h3>当夜分析详情 · {{ detail?.night || entry['同夜归属'] || '未指定同夜' }}</h3>
        <p class="muted">
          基线：{{ detail?.baseline.label || '未登记' }}
          <span v-if="detail?.current_interval">
            · 当前区间 {{ detail.current_interval.low }}–{{ detail.current_interval.high }} 只
            <span v-if="!detail.current_interval.is_final">（不是最终值）</span>
          </span>
          · {{ detail?.current_trend }}
        </p>
      </div>
      <button class="btn ghost" type="button" @click="$emit('close')">关闭</button>
    </header>

    <p v-if="loading" class="muted">正在读取当夜材料…</p>
    <p v-else-if="error" class="error-text">{{ error }}</p>

    <template v-else-if="detail">
      <section class="night-section">
        <h4>当前材料与可用范围</h4>
        <div class="legend-row">
          <span class="chip chip-gold">暂存区间（尚未完全审核）</span>
          <span class="chip chip-green">已有正式资格的同夜观测</span>
          <span class="chip chip-grey">原记录保留 / 仅供参考</span>
          <span class="chip chip-red">次日记录，不能用于同夜</span>
        </div>
        <table class="mini-table">
          <thead>
            <tr><th>记录</th><th>类型</th><th>时段 / 缺失</th><th>数量</th><th>状态</th><th>可用范围</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in detail.materials" :key="`${item.记录类型}-${item.id}`"
                :class="materialClass(item)">
              <td>#{{ item.id }}</td>
              <td>{{ item.记录类型 }}</td>
              <td>
                {{ item.时段 || '—' }}
                <span v-if="item.缺失时段" class="warn-text">缺 {{ item.缺失时段 }}</span>
              </td>
              <td>
                <span v-if="item.精确数量 != null">{{ item.精确数量 }} 只</span>
                <span v-else-if="item.区间下限 != null">{{ item.区间下限 }}–{{ item.区间上限 }} 只</span>
                <span v-else>—</span>
              </td>
              <td>
                <template v-if="item.记录类型 === '照片核查'">{{ item.核查状态 }}</template>
                <template v-else>{{ item.status }}<span v-if="item.补证状态"> / {{ item.补证状态 }}</span></template>
              </td>
              <td class="muted">{{ (item.可用范围 || []).join('；') }}</td>
            </tr>
            <tr v-if="!detail.materials.length">
              <td colspan="6" class="muted">该夜暂无任何材料。</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="night-section">
        <h4>比较草稿</h4>
        <div v-if="detail.draft" class="draft-card" data-testid="draft-card">
          <div class="draft-line">
            <span class="chip chip-gold">{{ detail.draft.状态 }}</span>
            <span>{{ detail.draft.数量区间.下限 }}–{{ detail.draft.数量区间.上限 }} 只</span>
            <span class="muted">基线 {{ detail.draft.基线数量 }} 只 · {{ detail.draft.趋势 }}</span>
          </div>
          <p class="muted">
            缺失时段：{{ detail.draft.缺失时段 || '未登记' }}
            <span v-if="detail.draft.派单编号"> · 派单 {{ detail.draft.派单编号 }}</span>
          </p>
          <p class="muted">
            不含次日记录<span v-if="detail.draft.被排除的次日记录.length">（已排除 {{ detail.draft.被排除的次日记录.join('、') }}）</span>；
            区间不是最终值，核准前不能发布正式比较。
          </p>
        </div>
        <p v-else class="muted">没有暂存草稿。</p>
      </section>

      <section class="night-section">
        <h4>正式比较</h4>
        <div v-if="detail.formal_comparison" class="formal-card">
          <div class="draft-line">
            <span class="chip" :class="detail.approved ? 'chip-green' : 'chip-red'">
              {{ detail.formal_comparison.核准状态 }}
            </span>
            <span>同夜 {{ detail.formal_comparison.同夜数量 }} 只</span>
            <span class="muted">{{ detail.formal_comparison.趋势 }}</span>
          </div>
          <p class="muted">{{ detail.formal_comparison.说明 }}</p>
          <div class="source-list">
            <span v-for="(source, i) in detail.formal_comparison.来源" :key="i" class="source-chip">
              {{ source.模块 }}#{{ source.id }} · {{ source.备注 }}
            </span>
          </div>
        </div>
        <p v-else class="muted">还没有保存新一轮比较。</p>
      </section>

      <section class="night-section">
        <h4>现在还能保存什么</h4>
        <ul class="option-list">
          <li v-for="option in detail.save_options" :key="option">{{ option }}</li>
          <li v-if="!detail.save_options.length" class="muted">当前没有可保存项。</li>
        </ul>
        <div class="gate-grid">
          <span>有效观测：{{ detail.gates.has_valid_observation ? '有' : '无' }}</span>
          <span>可暂存：{{ detail.gates.can_stage ? '是' : '否' }}</span>
          <span>可派专项补查：{{ detail.gates.can_dispatch ? '是' : '否' }}</span>
          <span>可保存新一轮：{{ detail.gates.can_save_new_round ? '是' : '否' }}</span>
          <span>可核准：{{ detail.gates.can_approve ? '是' : '否' }}</span>
          <span>可发布：{{ detail.gates.can_publish ? '是' : '否' }}</span>
        </div>
        <p v-if="!detail.gates.formal_conclusion_allowed" class="warn-text">
          没有任何有效观测，不得生成该期正式结论。
        </p>
        <p v-if="detail.gates.publish_block_reason" class="muted">{{ detail.gates.publish_block_reason }}</p>
        <p v-if="detail.gates.dispatch_block_reason" class="muted">{{ detail.gates.dispatch_block_reason }}</p>
        <p v-if="detail.gates.save_block_reason" class="muted">{{ detail.gates.save_block_reason }}</p>
      </section>

      <section class="night-section">
        <h4>历史正式材料</h4>
        <div v-if="detail.history.length" class="history-list">
          <article v-for="item in detail.history" :key="`h-${item.snapshot_id || item.id}-${item.来源}`" class="history-card">
            <div class="draft-line">
              <strong>{{ item.分析主题 }}</strong>
              <span class="chip chip-grey">{{ item.来源 }}</span>
            </div>
            <p>{{ item.分析结论 || '（无结论）' }}</p>
            <p class="muted">
              <span v-if="item.同夜数量">同夜 {{ item.同夜数量 }} 只 · </span>
              <span v-if="item.趋势">{{ item.趋势 }} · </span>
              可视化：{{ item.可视化产出 || '—' }}
            </p>
            <template v-if="snapshotCheck(item)">
              <p class="muted">
                核对当时数据：有效观测 {{ snapshotCheck(item)?.有效观测?.join('、') || '—' }}
                · 排除的次日记录 {{ snapshotCheck(item)?.排除的次日记录?.join('、') || '无' }}
                · 照片 {{ snapshotCheck(item)?.照片?.join('、') || '—' }}
              </p>
            </template>
          </article>
        </div>
        <p v-else class="muted">尚无可回查的历史正式材料。</p>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { loadNightDetail } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import type { HistoryRow, MaterialRow, NightDetail } from '@/api/backend-service'

const props = defineProps<{ entry: EntryRow; moduleKey: string }>()
defineEmits<{ close: [] }>()

const detail = ref<NightDetail | null>(null)
const loading = ref(true)
const error = ref('')

function snapshotCheck(item: HistoryRow): { 有效观测?: number[]; 排除的次日记录?: number[]; 照片?: number[] } | null {
  const check = item['核对当时数据']
  return check && typeof check === 'object' ? (check as { 有效观测?: number[]; 排除的次日记录?: number[]; 照片?: number[] }) : null
}

function materialClass(item: MaterialRow): string {
  if (item.记录类型 === '次日新观察') return 'mat-excluded'
  if (item.记录类型 === '照片核查') return 'mat-provisional'
  if (item.精确数量 != null && item.status === '已审核' && item.补证状态 === '已核准') return 'mat-qualified'
  if (item.区间下限 != null && item.区间上限 != null && item.区间下限 !== item.区间上限) return 'mat-provisional'
  return 'mat-retained'
}

onMounted(async () => {
  if (props.moduleKey !== 'data_analysis') return
  loading.value = true
  try {
    detail.value = await loadNightDetail(Number(props.entry.id))
  } catch (e) {
    error.value = e instanceof Error ? e.message : '读取失败'
  } finally {
    loading.value = false
  }
})

const entry = computed(() => props.entry)
</script>

<style scoped>
.night-panel {
  margin: 12px 0;
  padding: 18px;
  background: #fff;
  border: 1px solid #cfdbd5;
  border-radius: 12px;
}
.night-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.night-head h3 { margin: 0 0 6px; }
.muted { color: #50665e; font-size: 12px; }
.error-text { color: #b42318; }
.night-section { margin-top: 18px; }
.night-section h4 { margin: 0 0 8px; font-size: 14px; }
.legend-row { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }
.chip { padding: 2px 8px; border-radius: 10px; font-size: 12px; }
.chip-gold { background: #fef3c7; color: #92400e; }
.chip-green { background: #dcfce7; color: #166534; }
.chip-grey { background: #eef2f0; color: #50665e; }
.chip-red { background: #fee2e2; color: #991b1b; }
.mini-table { width: 100%; border-collapse: collapse; }
.mini-table th, .mini-table td { border: 1px solid #dfe7e2; padding: 6px 8px; font-size: 12px; text-align: left; }
.mat-qualified { background: #f0fdf4; }
.mat-provisional { background: #fffbeb; }
.mat-retained { background: #f8fafc; }
.mat-excluded { background: #fff1f2; }
.warn-text { color: #b45309; font-size: 12px; }
.draft-card, .formal-card { border: 1px dashed #cfdbd5; border-radius: 10px; padding: 12px; background: #fbfdfb; }
.draft-line { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 6px; }
.source-list { display: flex; flex-wrap: wrap; gap: 6px; }
.source-chip { background: #eef2f0; border-radius: 6px; padding: 2px 8px; font-size: 11px; color: #3c5148; }
.option-list { margin: 0; padding-left: 20px; font-size: 13px; }
.gate-grid { display: flex; flex-wrap: wrap; gap: 10px 18px; font-size: 12px; color: #50665e; margin-top: 8px; }
.history-list { display: grid; gap: 10px; }
.history-card { border: 1px solid #dfe7e2; border-radius: 10px; padding: 10px; }
.history-card p { margin: 4px 0; font-size: 13px; }
</style>
