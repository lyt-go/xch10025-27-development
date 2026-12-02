<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <select v-model="currentRole" class="role-select">
          <option value="">全部角色</option>
          <option v-for="r in availableRoles" :key="r" :value="r">{{ r }}</option>
        </select>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate" :disabled="!canCreate">
          登记{{ meta.entity }}
        </button>
        <button
          v-if="meta.key === 'behavior_observe'"
          class="btn"
          data-testid="supplement-entry"
          type="button"
          @click="openSupplement"
        >
          补证入口
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows" :disabled="rows.length === 0">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <!-- 数据链路导航 -->
    <div v-if="crossRefs.length" class="link-nav">
      <span class="link-nav-label">数据链路：</span>
      <template v-for="(ref, i) in crossRefs" :key="ref.module">
        <span v-if="i > 0" class="link-arrow">→</span>
        <a :href="`#/${ref.module}`" class="link-tag">{{ ref.label }}</a>
      </template>
    </div>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item" :class="{ 'legend-active': item.count > 0 }">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <label class="filter-item">
        <span>状态筛选</span>
        <select v-model="filters.status" data-testid="filter-status">
          <option value="">全部状态</option>
          <option v-for="s in meta.statuses" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块引用</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`"
            :data-status="String(row.status)" :class="{ 'row-abnormal': row.abnormal, 'row-pending': row.pending }">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            <span class="status-badge" :class="`status-${String(row.status).replace(/\s/g,'-')}`">
              {{ row.status }}
            </span>
          </td>
          <td class="cross-refs">
            <span v-if="getRowRefs(row).length" class="ref-count" @click="toggleRowRefs(row)">
              {{ getRowRefs(row).length }}个关联
            </span>
            <span v-else class="no-ref">—</span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in getAvailableActions(row)"
              :key="action"
              class="link"
              :class="{ 'action-warn': isWarnAction(action), 'action-disabled': isActionDisabled(action, row) }"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              :disabled="isActionDisabled(action, row)"
              @click="startAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'data_analysis'"
              class="link"
              type="button"
              :data-testid="`detail-${row.id}`"
              @click="detailRow = row"
            >
              当夜详情
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 观测组补证待办：退回观测与专项补查派单 -->
    <div v-if="meta.key === 'behavior_observe' && supplements" class="ref-panel" data-testid="supplement-workbench">
      <h4>补证待办</h4>
      <p class="muted">退回观测需补证；专项补查只从分析负责人的原草稿派出，未派单时此处没有新任务。</p>
      <div class="ref-grid">
        <span class="ref-card">待接领专项补查：{{ supplements.special_tasks.length }}</span>
        <span class="ref-card">退回观测待补证：{{ supplements.returned.length }}</span>
      </div>
      <div v-if="supplements.special_tasks.length" class="supplement-tasks">
        <div v-for="task in supplements.special_tasks" :key="task.id" class="supplement-task">
          <span class="ref-module">#{{ task.id }}</span>
          <span class="ref-status">{{ task.专项补查编号 }} · {{ task.派单状态 }}</span>
          <span>只补查缺失时段：{{ task.缺失时段 }}</span>
        </div>
      </div>
      <p v-else class="empty-state">观测组此时没有专项补查派单。</p>
    </div>

    <!-- 观测员补证入口：同夜修订 / 次日新观察 -->
    <div v-if="showSupplement" class="modal-backdrop" data-testid="supplement-modal">
      <form class="modal" @submit.prevent="submitSupplement">
        <h3>补证入口</h3>
        <p class="muted">同夜修订不覆盖退回的原观测；次日新观察只用于次日独立回查。</p>
        <label class="create-field">
          <span>补证类型</span>
          <select v-model="supplementValues.记录类型" data-testid="supplement-type">
            <option value="同夜修订">同夜修订</option>
            <option value="次日新观察">次日新观察</option>
          </select>
        </label>
        <label v-for="field in supplementFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="supplementValues[field]" :data-testid="`supplement-${field}`" />
        </label>
        <p v-if="supplementType === '次日新观察'" class="muted">
          次日新观察只用于次日独立回查，不能代替同夜计数；同夜归属填所对照的当夜日期。
        </p>
        <p v-if="supplementError" class="error-text">{{ supplementError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showSupplement = false">取消</button>
          <button class="btn primary" type="submit" data-testid="supplement-submit">提交补证</button>
        </div>
      </form>
    </div>

    <!-- 登记表单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}
            <template v-if="createWarnings[field]">
              <span class="field-warn">{{ createWarnings[field] }}</span>
            </template>
          </span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="meta.fields.slice(0, 3).includes(field)"
            @input="onFieldChange(field)"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 跨模块引用详情面板 -->
    <NightAnalysisPanel v-if="detailRow" :entry="detailRow" :module-key="meta.key" @close="detailRow = null" />

    <!-- 动作取值对话框：区间、缺失时段、核准人等 -->
    <ActionDialog
      v-if="pendingAction"
      :visible="true"
      :action="pendingAction"
      :row="pendingRow"
      :meta="meta"
      :fields="pendingFields"
      :hint="pendingHint"
      @cancel="resetPendingAction"
      @confirm="confirmPendingAction"
    />

    <div v-if="expandedRow" class="ref-panel">
      <h4>{{ meta.entity }} {{ expandedRow.id }} 的跨模块关联</h4>
      <div v-if="getRowRefs(expandedRow).length" class="ref-grid">
        <div v-for="ref in getRowRefs(expandedRow)" :key="ref.module + ref.id" class="ref-card">
          <span class="ref-module">{{ ref.module }}</span>
          <span>#{{ ref.id }}</span>
          <span class="ref-status">{{ ref.status }}</span>
        </div>
      </div>
      <p v-else class="empty-state">暂无跨模块关联</p>
      <button class="btn" @click="expandedRow = null">关闭</button>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { actionHint, actionNeedsValues, availableRoles, useWorkbench } from '@/composables/useWorkbench'
import { createEntry, loadSupplementWorkbench } from '@/api/backend-service'
import type { SupplementWorkbench } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import ActionDialog from '@/views/ActionDialog.vue'
import NightAnalysisPanel from '@/views/NightAnalysisPanel.vue'

const props = defineProps<{ moduleKey: string }>()
const {
  meta, rows, total, errorMessage, filters, filterFields, showCreate, creating,
  createValues, createWarnings, expandedRow, currentRole, canCreate, crossRefs,
  stats, statusSummary, getRowRefs, toggleRowRefs, getAvailableActions,
  isWarnAction, isActionDisabled, onFieldChange, resetFilters, exportRows,
  openCreate, submitCreate, runAction, reload,
} = useWorkbench(() => props.moduleKey)

// 动作完成后刷新补证待办，接领/回交等状态立即反映在观测组待办里。
const originalRunAction = runAction
async function runActionWithWorkbench(action: string, row: EntryRow, values: Record<string, string> = {}) {
  const ok = await originalRunAction(action, row, values)
  if (ok && props.moduleKey === 'behavior_observe') await loadSupplements()
  return ok
}

const detailRow = ref<EntryRow | null>(null)
const supplements = ref<SupplementWorkbench | null>(null)
const showSupplement = ref(false)
const supplementValues = ref<Record<string, string>>({
  记录类型: '同夜修订',
  观测对象: '',
  行为类型: '',
  起止时间: '',
  参与个体数: '',
  环境条件: '',
  观测人: '',
  观测日期: '',
  同夜归属: '',
  关联原记录: '',
  缺失时段: '',
  观测时段: '',
})
const supplementType = computed(() => supplementValues.value['记录类型'])
const supplementFields = computed(() => {
  const base = ['观测对象', '行为类型', '起止时间', '参与个体数', '环境条件', '观测人', '观测日期']
  if (supplementType.value === '同夜修订') {
    return [...base, '同夜归属', '关联原记录', '缺失时段', '观测时段']
  }
  return [...base, '同夜归属']
})
const supplementError = ref('')

function openSupplement() {
  supplementValues.value = {
    记录类型: '同夜修订', 观测对象: '', 行为类型: '', 起止时间: '', 参与个体数: '',
    环境条件: '', 观测人: currentRole.value || '', 观测日期: '', 同夜归属: '',
    关联原记录: '', 缺失时段: '', 观测时段: '',
  }
  supplementError.value = ''
  showSupplement.value = true
}

async function submitSupplement() {
  supplementError.value = ''
  try {
    const payload: Record<string, string> = {}
    for (const [key, value] of Object.entries(supplementValues.value)) {
      if (String(value).trim()) payload[key] = String(value)
    }
    const result = await createEntry('behavior_observe', payload)
    if (!result.ok) throw new Error(result.message)
    showSupplement.value = false
    await reload()
    await loadSupplements()
  } catch (error) {
    supplementError.value = error instanceof Error ? error.message : '补证提交失败'
  }
}

async function loadSupplements() {
  try {
    supplements.value = await loadSupplementWorkbench()
  } catch {
    supplements.value = null
  }
}

watch(
  () => props.moduleKey,
  async (key) => {
    if (key === 'behavior_observe') await loadSupplements()
    else supplements.value = null
  },
  { immediate: true },
)
const pendingAction = ref('')
const pendingRow = ref<EntryRow | null>(null)

const pendingFields = ref<string[]>([])
const pendingHint = ref('')

function startAction(action: string, row: EntryRow) {
  const fields = actionNeedsValues(action)
  if (!fields.length) {
    void runActionWithWorkbench(action, row)
    return
  }
  pendingAction.value = action
  pendingRow.value = row
  pendingFields.value = fields
  pendingHint.value = actionHint(action)
}

function resetPendingAction() {
  pendingAction.value = ''
  pendingRow.value = null
  pendingFields.value = []
  pendingHint.value = ''
}

async function confirmPendingAction(values: Record<string, string>) {
  if (!pendingRow.value) return
  const ok = await runActionWithWorkbench(pendingAction.value, pendingRow.value, values)
  if (ok) resetPendingAction()
}

</script>

<style scoped>
.link-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 8px 0 12px;
  font-size: 13px;
}
.link-nav-label { color: #50665e; }
.link-arrow { color: #94a3b8; }
.link-tag {
  background: #e6ede7;
  padding: 2px 8px;
  border-radius: 4px;
  color: #175849;
  text-decoration: none;
  font-size: 12px;
}
.link-tag:hover { background: #dce9cc; }
.role-select {
  padding: 6px 10px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  font-size: 13px;
}
.status-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
}
.status-badge.status-已入库, .status-badge.status-信号正常, .status-badge.status-已归档,
.status-badge.status-已审核, .status-badge.status-已报到, .status-badge.status-已确认,
.status-badge.status-已康复, .status-badge.status-已放归, .status-badge.status-已发表,
.status-badge.status-已引用, .status-badge.status-已签发, .status-badge.status-已发布 {
  background: #dcfce7; color: #166534;
}
.status-badge.status-待登记, .status-badge.status-待部署, .status-badge.status-待调查,
.status-badge.status-待普查, .status-badge.status-待救护, .status-badge.status-待采集,
.status-badge.status-待填写, .status-badge.status-待整理, .status-badge.status-待评估,
.status-badge.status-待更新, .status-badge.status-待补充, .status-badge.status-待标注,
.status-badge.status-待复核, .status-badge.status-待分析, .status-badge.status-待立项,
.status-badge.status-待绘制 {
  background: #fef3c7; color: #92400e;
}
.status-badge.status-异常数据, .status-badge.status-需复查, .status-badge.status-需重查,
.status-badge.status-需跟进, .status-badge.status-需更新, .status-badge.status-待维修,
.status-badge.status-待更新 {
  background: #fee2e2; color: #991b1b;
}
.row-abnormal { background: #fff5f5; }
.row-pending { background: #fffbeb; }
.cross-refs { min-width: 6em; }
.ref-count {
  color: #1f6feb;
  cursor: pointer;
  font-size: 12px;
  border-bottom: 1px dashed #1f6feb;
}
.no-ref { color: #94a3b8; }
.ref-panel {
  margin: 12px 0;
  padding: 16px;
  background: #fff;
  border: 1px solid #d8dee6;
  border-radius: 8px;
}
.ref-panel h4 { margin: 0 0 10px; }
.ref-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.ref-card {
  padding: 6px 10px;
  background: #f1f5f9;
  border-radius: 6px;
  font-size: 12px;
  display: flex;
  gap: 8px;
}
.ref-module { font-weight: 600; color: #175849; }
.ref-status { color: #94a3b8; }
.action-warn { color: #b42318 !important; }
.action-disabled { opacity: 0.4; cursor: not-allowed; }
.field-warn { color: #b45309; font-weight: normal; }
.legend-item { margin-right: 12px; color: #94a3b8; font-size: 12px; }
.legend-active { color: #1f2937; font-weight: 500; }
</style>