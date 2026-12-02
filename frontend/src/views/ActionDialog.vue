<template>
  <div v-if="visible" class="modal-backdrop" data-testid="action-modal">
    <form class="modal" @submit.prevent="confirm">
      <h3>{{ action }} · {{ meta.entity }} #{{ row?.id }}</h3>
      <p class="muted">{{ hint }}</p>
      <label v-for="field in fields" :key="field" class="create-field">
        <span>{{ field }}</span>
        <input v-model="values[field]" :data-testid="`action-${field}`" :placeholder="placeholder(field)" />
      </label>
      <p v-if="errorMessage" class="error-text">{{ errorMessage }}</p>
      <div class="page-actions">
        <button class="btn" type="button" @click="cancel">取消</button>
        <button class="btn primary" type="submit" data-testid="action-confirm">确认</button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import type { EntryRow, ModuleMeta } from '@/data/types'

const props = defineProps<{
  visible: boolean
  action: string
  row: EntryRow | null
  meta: ModuleMeta
  fields: string[]
  hint: string
}>()
const emit = defineEmits<{
  cancel: []
  confirm: [values: Record<string, string>]
}>()

// 父组件在动作成功后关闭对话框；失败时保留输入便于修正。

const values = ref<Record<string, string>>({})
const errorMessage = ref('')

const hint = computed(() => {
  if (props.action === '暂存比较' || props.action === '派发专项补查') {
    return '使用当前暂存区间与缺失时段继续办理；草稿不是最终值，核准前不能发布。'
  }
  if (props.action === '保留草稿') return '保留草稿时不产生派单，核准前仍不能发布正式比较。'
  return props.hint || '请确认本次操作。'
})

function placeholder(field: string): string {
  const map: Record<string, string> = {
    可核数量范围: '例如 17 到 24',
    缺失时段: '例如 2026-04-15 23:00-2026-04-16 01:00',
    回交时段: '必须与当夜缺失时段一致',
    补查结果: '补查证据与结论',
    可核范围: '例如 17-24，如已核成精确值可填 19',
    核查数量: '单一精确数量，如 19',
    核查人: '照片核查人',
    核查时段: '照片覆盖的同夜时段',
    暂存数量下限: '可留空，默认取当前区间下限',
    暂存数量上限: '可留空，默认取当前区间上限',
    核准人: '核准该正式比较的负责人',
    退回原因: '说明为什么退回',
  }
  return map[field] || ''
}

watch(
  () => [props.visible, props.action, props.row?.id],
  () => {
    values.value = {}
    errorMessage.value = ''
    if (props.visible && props.row) {
      for (const [key, value] of Object.entries(props.row)) {
        if (props.fields.includes(key) && value != null) values.value[key] = String(value)
      }
    }
  },
  { immediate: true },
)

function confirm() {
  errorMessage.value = ''
  const missing = props.fields.filter((field) => !String(values.value[field] ?? '').trim())
  if (missing.length) {
    errorMessage.value = `请填写：${missing.join('、')}`
    return
  }
  emit('confirm', { ...values.value })
}

function cancel() {
  emit('cancel')
}
</script>
