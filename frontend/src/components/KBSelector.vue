<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { knowledgeBasesApi } from '../services/api'
import type { KnowledgeBase } from '../types'

const props = defineProps<{
  modelValue: string[]  // selected kb_ids
  multiple?: boolean
  placeholder?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: string[]): void
}>()

const kbs = ref<KnowledgeBase[]>([])
const loading = ref(false)
const open = ref(false)

async function loadKBs() {
  loading.value = true
  try {
    kbs.value = await knowledgeBasesApi.list()
  } catch (e) {
    console.error('Failed to load KBs:', e)
  } finally {
    loading.value = false
  }
}

function isSelected(kbId: string): boolean {
  return props.modelValue.includes(kbId)
}

function toggle(kbId: string) {
  const current = [...props.modelValue]
  const idx = current.indexOf(kbId)
  if (props.multiple) {
    if (idx >= 0) {
      current.splice(idx, 1)
    } else {
      current.push(kbId)
    }
    emit('update:modelValue', current)
  } else {
    if (idx >= 0) {
      emit('update:modelValue', [])
    } else {
      emit('update:modelValue', [kbId])
    }
  }
}

function clear() {
  emit('update:modelValue', [])
}

function getSelectedNames(): string {
  if (props.modelValue.length === 0) return props.placeholder || '所有知识库'
  const names = props.modelValue
    .map(id => kbs.value.find(k => k.id === id)?.name)
    .filter(Boolean)
  if (names.length === 1) return names[0]!
  return `${names.length} 个知识库`
}

function handleClickOutside(e: Event) {
  const target = e.target as HTMLElement
  if (!target.closest('.kb-selector')) {
    open.value = false
  }
}

onMounted(() => {
  loadKBs()
  document.addEventListener('click', handleClickOutside)
})
</script>

<template>
  <div class="kb-selector" @click.stop>
    <div class="selector-trigger" @click="open = !open">
      <span class="trigger-text">{{ getSelectedNames() }}</span>
      <span class="trigger-arrow">{{ open ? '▲' : '▼' }}</span>
    </div>
    <div v-if="open" class="selector-dropdown">
      <div v-if="loading" class="dropdown-loading">加载中...</div>
      <template v-else>
        <div class="dropdown-header">
          <span>选择知识库</span>
          <button v-if="modelValue.length > 0" class="btn-clear" @click="clear">清除</button>
        </div>
        <div class="dropdown-list">
          <div
            v-for="kb in kbs"
            :key="kb.id"
            :class="['dropdown-item', { selected: isSelected(kb.id) }]"
            @click="toggle(kb.id)"
          >
            <div :class="['item-check', { checked: isSelected(kb.id) }]"></div>
            <div class="item-info">
              <span class="item-name">{{ kb.name }}</span>
              <span class="item-meta">
                {{ kb.visibility === 'shared' ? '共享' : '私有' }}
                · {{ kb.doc_count }} 文档
              </span>
            </div>
          </div>
          <div v-if="kbs.length === 0" class="dropdown-empty">暂无知识库</div>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.kb-selector {
  position: relative;
  font-family: 'JetBrains Mono', monospace;
}

.selector-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  background: white;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  cursor: pointer;
  font-size: 12px;
  color: #475569;
  min-width: 140px;
  transition: border-color 0.15s;
}

.selector-trigger:hover {
  border-color: #3b82f6;
}

.trigger-text {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trigger-arrow {
  font-size: 10px;
  color: #94a3b8;
}

.selector-dropdown {
  position: absolute;
  top: 100%;
  left: 0;
  min-width: 260px;
  max-height: 320px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
  z-index: 100;
  overflow: hidden;
  margin-top: 4px;
}

.dropdown-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px solid #e2e8f0;
  font-size: 11px;
  color: #64748b;
}

.btn-clear {
  font-size: 11px;
  color: #3b82f6;
  background: none;
  border: none;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.dropdown-list {
  overflow-y: auto;
  max-height: 260px;
}

.dropdown-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  cursor: pointer;
  transition: background 0.1s;
}

.dropdown-item:hover { background: #f8fafc; }
.dropdown-item.selected { background: #eff6ff; }

.item-check {
  width: 16px;
  height: 16px;
  border: 2px solid #cbd5e1;
  border-radius: 4px;
  flex-shrink: 0;
  transition: all 0.15s;
}

.item-check.checked {
  background: #3b82f6;
  border-color: #3b82f6;
  position: relative;
}

.item-check.checked::after {
  content: '✓';
  position: absolute;
  top: -1px;
  left: 2px;
  color: white;
  font-size: 11px;
}

.item-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.item-name {
  font-size: 12px;
  font-weight: 500;
  color: #1e3a5f;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-meta {
  font-size: 10px;
  color: #94a3b8;
}

.dropdown-loading, .dropdown-empty {
  padding: 16px;
  text-align: center;
  font-size: 12px;
  color: #94a3b8;
}
</style>
