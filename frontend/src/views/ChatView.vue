<script setup lang="ts">
import { ref, nextTick } from 'vue'
import { marked } from 'marked'
import { chatApi, sessionsApi } from '../services/api'
import SessionList from '../components/SessionList.vue'
import KBSelector from '../components/KBSelector.vue'
import type { ChatMessage, SourceRef, Message } from '../types'

const sessionListRef = ref<InstanceType<typeof SessionList> | null>(null)
const currentSessionId = ref<string | null>(null)
const messages = ref<ChatMessage[]>([])
const inputQuery = ref('')
const isLoading = ref(false)
const topK = ref(5)
const selectedKbIds = ref<string[]>([])
const messagesContainer = ref<HTMLElement | null>(null)

// Scroll to bottom
async function scrollToBottom() {
  await nextTick()
  if (messagesContainer.value) {
    messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
  }
}

// Render markdown
function renderMarkdown(text: string): string {
  return marked.parse(text, { breaks: true }) as string
}

// Format score
function formatScore(score: number): string {
  return (score * 100).toFixed(0) + '%'
}

// Load session messages
async function loadSessionMessages(sessionId: string) {
  try {
    const session = await sessionsApi.get(sessionId)
    messages.value = (session.messages || []).map((msg: Message) => ({
      role: msg.role,
      content: msg.content,
      sources: typeof msg.sources === 'string' ? JSON.parse(msg.sources) : msg.sources,
    }))
    await scrollToBottom()
  } catch (error) {
    console.error('Failed to load session messages:', error)
    messages.value = []
  }
}

// Select session
async function selectSession(sessionId: string | null) {
  currentSessionId.value = sessionId
  if (sessionId) {
    await loadSessionMessages(sessionId)
  } else {
    messages.value = []
  }
}

// New session
function newSession() {
  currentSessionId.value = null
  messages.value = []
}

// Send message
async function sendMessage() {
  const query = inputQuery.value.trim()
  if (!query || isLoading.value) return

  // Add user message
  messages.value.push({ role: 'user', content: query })
  inputQuery.value = ''
  isLoading.value = true

  // Add placeholder for assistant response
  const assistantMsg: ChatMessage = { role: 'assistant', content: '' }
  messages.value.push(assistantMsg)
  await scrollToBottom()

  try {
    await chatApi.stream(
      query,
      topK.value,
      // onToken
      (text: string) => {
        assistantMsg.content += text
        scrollToBottom()
      },
      // onSources
      (sources: SourceRef[]) => {
        assistantMsg.sources = sources
      },
      // onDone
      (info: { strategy: string; hallucination_score?: number; session_id?: string }) => {
        if (info.session_id && !currentSessionId.value) {
          currentSessionId.value = info.session_id
          sessionListRef.value?.loadSessions()
        }
        isLoading.value = false
      },
      // onError
      (error: Error) => {
        assistantMsg.content += `\n\n**错误:** ${error.message}`
        isLoading.value = false
      },
      currentSessionId.value || undefined,
      selectedKbIds.value.length > 0 ? selectedKbIds.value : undefined
    )
  } catch (error) {
    assistantMsg.content += `\n\n**错误:** ${(error as Error).message}`
    isLoading.value = false
  }
}

// Handle Enter key
function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault()
    sendMessage()
  }
}
</script>

<template>
  <div class="chat-view">
    <!-- Session Sidebar -->
    <aside class="session-sidebar">
      <SessionList
        ref="sessionListRef"
        :current-session-id="currentSessionId"
        @select="selectSession"
        @new-session="newSession"
      />
    </aside>

    <!-- Chat Area -->
    <section class="chat-area">
      <!-- Chat Header -->
      <div class="chat-header">
        <h2>{{ currentSessionId ? '对话' : '新对话' }}</h2>
        <div class="header-controls">
          <KBSelector v-model="selectedKbIds" :multiple="true" placeholder="所有知识库" />
          <div class="topk-control">
            <label>Top K:</label>
            <select v-model="topK">
              <option :value="3">3</option>
              <option :value="5">5</option>
              <option :value="8">8</option>
              <option :value="10">10</option>
            </select>
          </div>
        </div>
      </div>

      <!-- Messages -->
      <div class="messages" ref="messagesContainer">
        <div v-if="messages.length === 0" class="empty-state">
          <div class="empty-icon">💬</div>
          <div class="empty-text">开始提问吧</div>
          <div class="empty-hint">系统将检索相关文档内容并生成回答</div>
        </div>

        <div v-for="(msg, idx) in messages" :key="idx" :class="['message', msg.role]">
          <div class="message-avatar">
            {{ msg.role === 'user' ? '👤' : '🤖' }}
          </div>
          <div class="message-content">
            <div class="message-text" v-html="renderMarkdown(msg.content)"></div>

            <!-- Sources -->
            <div v-if="msg.sources && msg.sources.length > 0" class="sources">
              <div class="sources-header">参考来源：</div>
              <div class="source-list">
                <div v-for="(src, sIdx) in msg.sources" :key="sIdx" class="source-item">
                  <span class="source-index">[{{ sIdx + 1 }}]</span>
                  <span class="source-doc">{{ src.doc_title || src.doc_id.substring(0, 8) }}</span>
                  <span v-if="src.page_range.length" class="source-page">
                    第 {{ src.page_range.join('-') }} 页
                  </span>
                  <span class="source-score">{{ formatScore(src.score) }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Loading indicator -->
        <div v-if="isLoading && messages[messages.length - 1]?.content === ''" class="loading">
          <div class="loading-dots">
            <span></span><span></span><span></span>
          </div>
          <span>思考中...</span>
        </div>
      </div>

      <!-- Input Area -->
      <div class="input-area">
        <textarea
          v-model="inputQuery"
          @keydown="handleKeydown"
          placeholder="输入问题... (Enter 发送，Shift+Enter 换行)"
          :disabled="isLoading"
          rows="2"
        ></textarea>
        <button class="btn-send" @click="sendMessage" :disabled="isLoading || !inputQuery.trim()">
          {{ isLoading ? '...' : '发送' }}
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chat-view {
  display: flex;
  height: 100%;
  overflow: hidden;
}

/* Session Sidebar */
.session-sidebar {
  width: 260px;
  min-width: 260px;
  background: #dbeafe;
  border-right: 1px solid #93c5fd;
  overflow-y: auto;
}

/* Chat Area */
.chat-area {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #eff6ff;
}

.chat-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid #93c5fd;
  background: #dbeafe;
}

.chat-header h2 {
  font-size: 14px;
  font-weight: 600;
  color: #1e40af;
}

.header-controls {
  display: flex;
  align-items: center;
  gap: 12px;
}

.topk-control {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  color: #1e40af;
}

.topk-control select {
  background: white;
  border: 1px solid #60a5fa;
  border-radius: 4px;
  color: #1e3a5f;
  padding: 2px 6px;
  font-size: 11px;
  font-family: inherit;
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  gap: 8px;
}

.empty-icon {
  font-size: 48px;
}

.empty-text {
  font-size: 14px;
  color: #3b82f6;
}

.empty-hint {
  font-size: 11px;
  color: #60a5fa;
}

.message {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
}

.message.user {
  flex-direction: row-reverse;
}

.message-avatar {
  width: 32px;
  height: 32px;
  background: #dbeafe;
  border: 1px solid #93c5fd;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  flex-shrink: 0;
}

.message-content {
  max-width: 80%;
  min-width: 0;
}

.message.user .message-content {
  text-align: right;
}

.message-text {
  background: white;
  border: 1px solid #93c5fd;
  border-radius: 8px;
  padding: 12px;
  font-size: 13px;
  line-height: 1.6;
  color: #1e3a5f;
}

.message.user .message-text {
  background: #dbeafe;
  border-color: #60a5fa;
  color: #1e40af;
}

.message-text :deep(p) {
  margin-bottom: 8px;
}

.message-text :deep(p:last-child) {
  margin-bottom: 0;
}

.message-text :deep(code) {
  background: #dbeafe;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 12px;
  color: #1e40af;
}

.message-text :deep(pre) {
  background: #dbeafe;
  padding: 12px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 8px 0;
  border: 1px solid #93c5fd;
}

.message-text :deep(pre code) {
  background: transparent;
  padding: 0;
}

.message-text :deep(strong) {
  color: #1e40af;
  font-weight: 600;
}

.message-text :deep(ul),
.message-text :deep(ol) {
  padding-left: 20px;
  margin: 8px 0;
}

.sources {
  margin-top: 8px;
  padding: 8px;
  background: #dbeafe;
  border: 1px solid #93c5fd;
  border-radius: 6px;
}

.sources-header {
  font-size: 10px;
  color: #3b82f6;
  margin-bottom: 6px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.source-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.source-item {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  background: white;
  border: 1px solid #93c5fd;
  border-radius: 4px;
  padding: 2px 6px;
}

.source-index {
  color: #2563eb;
  font-weight: 600;
}

.source-doc {
  color: #3b82f6;
}

.source-page {
  color: #60a5fa;
}

.source-score {
  color: #16a34a;
}

.loading {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
  font-size: 12px;
  color: #3b82f6;
}

.loading-dots {
  display: flex;
  gap: 4px;
}

.loading-dots span {
  width: 6px;
  height: 6px;
  background: #3b82f6;
  border-radius: 50%;
  animation: bounce 1.4s infinite ease-in-out;
}

.loading-dots span:nth-child(1) { animation-delay: 0s; }
.loading-dots span:nth-child(2) { animation-delay: 0.2s; }
.loading-dots span:nth-child(3) { animation-delay: 0.4s; }

@keyframes bounce {
  0%, 80%, 100% { transform: scale(0); }
  40% { transform: scale(1); }
}

.input-area {
  display: flex;
  gap: 8px;
  padding: 12px 16px;
  border-top: 1px solid #93c5fd;
  background: #dbeafe;
}

.input-area textarea {
  flex: 1;
  background: white;
  border: 1px solid #60a5fa;
  border-radius: 6px;
  color: #1e3a5f;
  padding: 10px;
  font-size: 13px;
  font-family: inherit;
  resize: none;
  outline: none;
}

.input-area textarea:focus {
  border-color: #3b82f6;
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.2);
}

.input-area textarea::placeholder {
  color: #93c5fd;
}

.btn-send {
  background: #3b82f6;
  border: 1px solid #2563eb;
  border-radius: 6px;
  color: white;
  padding: 10px 20px;
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  font-family: inherit;
  transition: all 0.2s;
}

.btn-send:hover:not(:disabled) {
  background: #2563eb;
}

.btn-send:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
