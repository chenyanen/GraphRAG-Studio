<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { sessionsApi } from '../services/api'
import type { Session } from '../types'

const props = defineProps<{
  currentSessionId?: string | null
}>()

const emit = defineEmits<{
  select: [sessionId: string | null]
  newSession: []
}>()

const sessions = ref<Session[]>([])
const loading = ref(false)
const editingId = ref<string | null>(null)
const editingTitle = ref('')

async function loadSessions() {
  loading.value = true
  try {
    sessions.value = await sessionsApi.list()
  } catch (error) {
    console.error('Failed to load sessions:', error)
  } finally {
    loading.value = false
  }
}

async function createSession() {
  emit('newSession')
}

async function deleteSession(sessionId: string, event: Event) {
  event.stopPropagation()
  try {
    await sessionsApi.delete(sessionId)
    sessions.value = sessions.value.filter(s => s.id !== sessionId)
    if (props.currentSessionId === sessionId) {
      emit('select', null)
    }
  } catch (error) {
    console.error('Failed to delete session:', error)
  }
}

function startEdit(session: Session, event: Event) {
  event.stopPropagation()
  editingId.value = session.id
  editingTitle.value = session.title
}

async function finishEdit(session: Session) {
  if (editingTitle.value.trim() && editingTitle.value !== session.title) {
    try {
      await sessionsApi.update(session.id, editingTitle.value.trim())
      session.title = editingTitle.value.trim()
    } catch (error) {
      console.error('Failed to update session:', error)
    }
  }
  editingId.value = null
}

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  const diffHours = Math.floor(diffMs / 3600000)
  const diffDays = Math.floor(diffMs / 86400000)

  if (diffMins < 1) return '刚刚'
  if (diffMins < 60) return `${diffMins}分钟前`
  if (diffHours < 24) return `${diffHours}小时前`
  if (diffDays < 7) return `${diffDays}天前`
  return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' })
}

onMounted(loadSessions)

defineExpose({ loadSessions })
</script>

<template>
  <div class="session-list">
    <div class="session-header">
      <h3>对话历史</h3>
      <button class="btn-new" @click="createSession" title="新建对话">+</button>
    </div>

    <div class="sessions">
      <div v-if="loading && sessions.length === 0" class="loading">加载中...</div>
      <div v-else-if="sessions.length === 0" class="empty">暂无对话记录</div>

      <div
        v-for="session in sessions"
        :key="session.id"
        :class="['session-item', { active: currentSessionId === session.id }]"
        @click="emit('select', session.id)"
      >
        <div class="session-info">
          <div class="session-title" v-if="editingId !== session.id">
            {{ session.title }}
          </div>
          <input
            v-else
            v-model="editingTitle"
            class="edit-input"
            @blur="finishEdit(session)"
            @keydown.enter="finishEdit(session)"
            @keydown.escape="editingId = null"
            @click.stop
            autofocus
          />
          <div class="session-meta">
            <span v-if="session.message_count">{{ session.message_count }} 条消息</span>
            <span>{{ formatDate(session.updated_at) }}</span>
          </div>
        </div>
        <div class="session-actions">
          <button class="btn-icon" @click="startEdit(session, $event)" title="重命名">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
              <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>
            </svg>
          </button>
          <button class="btn-icon btn-delete" @click="deleteSession(session.id, $event)" title="删除">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M3 6h18"/>
              <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>
            </svg>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.session-list {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.session-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 12px 8px;
}

.session-header h3 {
  font-size: 12px;
  font-weight: 600;
  color: #1e40af;
}

.btn-new {
  width: 24px;
  height: 24px;
  background: #3b82f6;
  border: none;
  border-radius: 4px;
  color: white;
  font-size: 16px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
}

.btn-new:hover {
  background: #2563eb;
}

.sessions {
  flex: 1;
  overflow-y: auto;
  padding: 0 8px 8px;
}

.loading, .empty {
  text-align: center;
  padding: 16px;
  font-size: 11px;
  color: #60a5fa;
}

.session-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  margin-bottom: 2px;
  transition: all 0.15s;
}

.session-item:hover {
  background: rgba(59, 130, 246, 0.1);
}

.session-item.active {
  background: #dbeafe;
  border: 1px solid #93c5fd;
}

.session-info {
  flex: 1;
  min-width: 0;
}

.session-title {
  font-size: 12px;
  color: #1e3a5f;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 500;
}

.edit-input {
  width: 100%;
  font-size: 12px;
  font-family: inherit;
  border: 1px solid #60a5fa;
  border-radius: 3px;
  padding: 2px 4px;
  outline: none;
  color: #1e3a5f;
}

.session-meta {
  display: flex;
  gap: 8px;
  font-size: 10px;
  color: #60a5fa;
  margin-top: 2px;
}

.session-actions {
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
}

.session-item:hover .session-actions {
  opacity: 1;
}

.btn-icon {
  background: transparent;
  border: none;
  cursor: pointer;
  padding: 4px;
  border-radius: 3px;
  color: #60a5fa;
  display: flex;
  align-items: center;
  justify-content: center;
}

.btn-icon:hover {
  background: rgba(59, 130, 246, 0.15);
  color: #3b82f6;
}

.btn-delete:hover {
  background: rgba(239, 68, 68, 0.1);
  color: #ef4444;
}
</style>
