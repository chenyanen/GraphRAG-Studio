<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { documentsApi } from '../services/api'
import KBSelector from '../components/KBSelector.vue'
import type { Document, UploadOptions, DocumentListParams } from '../types'

const router = useRouter()

const documents = ref<Document[]>([])
const total = ref(0)
const loading = ref(false)
const uploading = ref(false)
const dragover = ref(false)
const searchQuery = ref('')
const statusFilter = ref('')
const fileTypeFilter = ref('')
const sortBy = ref('created_at')
const sortOrder = ref('desc')
const page = ref(0)
const pageSize = 20
const selectedKbIds = ref<string[]>([])

// Upload queue
interface QueueItem {
  file: File
  status: 'pending' | 'uploading' | 'done' | 'error'
  error?: string
}
const uploadQueue = ref<QueueItem[]>([])
const showUploadPanel = ref(false)

// Upload options
const parseMethod = ref<'standard' | 'precision'>('standard')
const chunkStrategy = ref<'fixed_token' | 'paragraph'>('fixed_token')
const enrichMetadata = ref(false)

// Selected docs for batch ops
const selectedIds = ref<Set<string>>(new Set())

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))

const statusTabs = [
  { value: '', label: '全部' },
  { value: 'indexed', label: '已索引' },
  { value: 'indexing', label: '处理中' },
  { value: 'failed', label: '失败' },
]

const fileTypes = ['', 'pdf', 'docx', 'md', 'txt', 'xlsx', 'csv', 'html']

async function loadDocuments() {
  loading.value = true
  try {
    const params: DocumentListParams = {
      limit: pageSize,
      offset: page.value * pageSize,
      sort_by: sortBy.value,
      order: sortOrder.value,
    }
    if (searchQuery.value) params.q = searchQuery.value
    if (statusFilter.value) params.status = statusFilter.value
    if (fileTypeFilter.value) params.file_type = fileTypeFilter.value
    if (selectedKbIds.value.length === 1) params.kb_id = selectedKbIds.value[0]

    const result = await documentsApi.list(params)
    documents.value = result.documents
    total.value = result.total
  } catch (error) {
    console.error('Failed to load documents:', error)
  } finally {
    loading.value = false
  }
}

function handleSearch() {
  page.value = 0
  loadDocuments()
}

function handleStatusFilter(status: string) {
  statusFilter.value = status === statusFilter.value ? '' : status
  page.value = 0
  loadDocuments()
}

function goToPage(p: number) {
  page.value = p
  loadDocuments()
}

// Upload
function handleFiles(files: FileList | File[]) {
  for (const file of Array.from(files)) {
    uploadQueue.value.push({ file, status: 'pending' })
  }
  processQueue()
}

async function processQueue() {
  const item = uploadQueue.value.find(q => q.status === 'pending')
  if (!item) return

  item.status = 'uploading'
  uploading.value = true
  try {
    const options: UploadOptions & { kb_id?: string } = {
      parse_method: parseMethod.value,
      chunk_strategy: chunkStrategy.value,
      enrich_metadata: enrichMetadata.value,
    }
    if (selectedKbIds.value.length === 1) {
      options.kb_id = selectedKbIds.value[0]
    }
    await documentsApi.upload(item.file, options)
    item.status = 'done'
  } catch (e) {
    item.status = 'error'
    item.error = String(e)
  }
  uploading.value = false

  // Continue with next item
  const remaining = uploadQueue.value.filter(q => q.status === 'pending')
  if (remaining.length > 0) {
    setTimeout(() => processQueue(), 500)
  } else {
    await loadDocuments()
  }
}

function clearQueue() {
  uploadQueue.value = uploadQueue.value.filter(q => q.status === 'uploading')
}

function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.length) {
    handleFiles(input.files)
    input.value = ''
  }
}

function handleDrop(event: DragEvent) {
  event.preventDefault()
  dragover.value = false
  if (event.dataTransfer?.files?.length) {
    handleFiles(event.dataTransfer.files)
  }
}

function handleDragover(event: DragEvent) {
  event.preventDefault()
  dragover.value = true
}

function handleDragleave() {
  dragover.value = false
}

function openDownload(docId: string) {
  window.open(`/api/documents/${docId}/download`)
}

// Delete
async function deleteDocument(docId: string) {
  if (!confirm('确定要删除这个文档吗？')) return
  try {
    await documentsApi.delete(docId)
    selectedIds.value.delete(docId)
    await loadDocuments()
  } catch (error) {
    console.error('Delete failed:', error)
  }
}

async function deleteSelected() {
  if (selectedIds.value.size === 0) return
  if (!confirm(`确定要删除选中的 ${selectedIds.value.size} 个文档吗？`)) return
  for (const id of selectedIds.value) {
    try { await documentsApi.delete(id) } catch { /* continue */ }
  }
  selectedIds.value.clear()
  await loadDocuments()
}

function toggleSelect(docId: string) {
  const next = new Set(selectedIds.value)
  if (next.has(docId)) next.delete(docId)
  else next.add(docId)
  selectedIds.value = next
}

// Navigation
function goToDetail(docId: string) {
  router.push(`/documents/${docId}`)
}

// Format helpers
function formatSize(bytes: number): string {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  return date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}

function getStatusText(status: string): string {
  const map: Record<string, string> = {
    pending: '待处理', parsing: '解析中', chunking: '切分中',
    indexing: '索引中', indexed: '已索引', graph_building: '图谱构建中', failed: '失败',
  }
  return map[status] || status
}

function getStatusColor(status: string): string {
  const map: Record<string, string> = {
    pending: '#94a3b8', parsing: '#f59e0b', chunking: '#f59e0b',
    indexing: '#3b82f6', indexed: '#22c55e', graph_building: '#8b5cf6', failed: '#ef4444',
  }
  return map[status] || '#94a3b8'
}

function getFileIcon(ft: string): string {
  const map: Record<string, string> = { pdf: 'PDF', docx: 'DOC', md: 'MD', txt: 'TXT', xlsx: 'XLS', csv: 'CSV', html: 'HTM' }
  return map[ft] || ft?.toUpperCase() || '?'
}

function getFileIconColor(ft: string): string {
  const map: Record<string, string> = {
    pdf: '#ef4444', docx: '#3b82f6', md: '#64748b', txt: '#94a3b8',
    xlsx: '#22c55e', csv: '#22c55e', html: '#f97316',
  }
  return map[ft] || '#94a3b8'
}

let searchTimer: ReturnType<typeof setTimeout>
function onSearchInput() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 0
    loadDocuments()
  }, 300)
}

onMounted(loadDocuments)
</script>

<template>
  <div class="documents-view">
    <!-- Toolbar -->
    <div class="toolbar">
      <div class="toolbar-left">
        <KBSelector v-model="selectedKbIds" :multiple="false" placeholder="所有知识库" @update:model-value="handleSearch" />
        <div class="search-box">
          <input
            v-model="searchQuery"
            placeholder="搜索文件名..."
            @input="onSearchInput"
            @keydown.enter="handleSearch"
          />
        </div>

        <div class="status-tabs">
          <button
            v-for="tab in statusTabs"
            :key="tab.value"
            :class="['tab', { active: statusFilter === tab.value }]"
            @click="handleStatusFilter(tab.value)"
          >{{ tab.label }}</button>
        </div>

        <select v-model="fileTypeFilter" @change="handleSearch" class="filter-select">
          <option value="">所有类型</option>
          <option v-for="ft in fileTypes.filter(Boolean)" :key="ft" :value="ft">{{ ft.toUpperCase() }}</option>
        </select>
      </div>

      <div class="toolbar-right">
        <span class="total-count">共 {{ total }} 个文档</span>
        <button class="btn-toggle-upload" @click="showUploadPanel = !showUploadPanel">
          {{ showUploadPanel ? '收起上传' : '+ 上传文档' }}
        </button>
      </div>
    </div>

    <!-- Upload Panel -->
    <div v-if="showUploadPanel" class="upload-panel">
      <div
        class="upload-area"
        :class="{ dragover, uploading }"
        @drop="handleDrop"
        @dragover="handleDragover"
        @dragleave="handleDragleave"
      >
        <div class="upload-content">
          <span class="upload-icon">+</span>
          <span class="upload-text">拖拽文件到此处上传</span>
          <label class="upload-btn">
            选择文件
            <input type="file" multiple accept=".pdf,.md,.txt,.docx,.xlsx,.xls,.csv,.html" @change="handleFileChange" hidden />
          </label>
          <span class="upload-hint">支持 PDF、Markdown、TXT、DOCX、XLSX 等 · 可多选</span>
        </div>
      </div>

      <div class="upload-options">
        <div class="option-item">
          <label>解析方式</label>
          <select v-model="parseMethod">
            <option value="standard">标准解析</option>
            <option value="precision">精确解析 (MinerU)</option>
          </select>
        </div>
        <div class="option-item">
          <label>切片策略</label>
          <select v-model="chunkStrategy">
            <option value="fixed_token">固定 Token</option>
            <option value="paragraph">按段落</option>
          </select>
        </div>
        <div class="option-item">
          <label class="checkbox-label">
            <input type="checkbox" v-model="enrichMetadata" />
            元数据增强
          </label>
        </div>
      </div>

      <!-- Upload queue -->
      <div v-if="uploadQueue.length > 0" class="upload-queue">
        <div class="queue-header">
          <span>上传队列 ({{ uploadQueue.filter(q => q.status === 'done').length }}/{{ uploadQueue.length }})</span>
          <button class="btn-clear" @click="clearQueue">清除已完成</button>
        </div>
        <div v-for="(item, i) in uploadQueue" :key="i" class="queue-item">
          <span :class="['q-dot', item.status]"></span>
          <span class="q-name">{{ item.file.name }}</span>
          <span class="q-size">{{ formatSize(item.file.size) }}</span>
          <span class="q-status">
            <template v-if="item.status === 'pending'">等待中</template>
            <template v-else-if="item.status === 'uploading'">上传中...</template>
            <template v-else-if="item.status === 'done'">完成</template>
            <template v-else>失败: {{ item.error }}</template>
          </span>
        </div>
      </div>
    </div>

    <!-- Batch actions -->
    <div v-if="selectedIds.size > 0" class="batch-bar">
      <span>已选 {{ selectedIds.size }} 项</span>
      <button class="btn-batch-delete" @click="deleteSelected">批量删除</button>
      <button class="btn-batch-clear" @click="selectedIds.clear()">取消选择</button>
    </div>

    <!-- Loading -->
    <div v-if="loading && documents.length === 0" class="loading-state">
      <div class="spinner"></div>
      <span>加载中...</span>
    </div>

    <!-- Document cards -->
    <div v-else class="doc-grid">
      <div
        v-for="doc in documents"
        :key="doc.id"
        :class="['doc-card', { selected: selectedIds.has(doc.id) }]"
      >
        <div class="card-select" @click.stop="toggleSelect(doc.id)">
          <div :class="['checkbox', { checked: selectedIds.has(doc.id) }]"></div>
        </div>

        <div class="card-body" @click="goToDetail(doc.id)">
          <div class="card-icon" :style="{ background: getFileIconColor(doc.file_type) }">
            {{ getFileIcon(doc.file_type) }}
          </div>
          <div class="card-info">
            <div class="card-title" :title="doc.title">{{ doc.title }}</div>
            <div class="card-meta">
              <span>{{ formatSize(doc.file_size) }}</span>
              <span>·</span>
              <span>{{ doc.chunk_count }} chunks</span>
              <span>·</span>
              <span>{{ formatDate(doc.created_at) }}</span>
            </div>
          </div>
        </div>

        <div class="card-footer">
          <span class="card-status" :style="{ color: getStatusColor(doc.status) }">
            <span class="status-dot" :style="{ background: getStatusColor(doc.status) }"></span>
            {{ getStatusText(doc.status) }}
          </span>
          <div class="card-actions">
            <button class="btn-icon" title="下载" @click.stop="openDownload(doc.id)">↓</button>
            <button class="btn-icon btn-del" title="删除" @click.stop="deleteDocument(doc.id)">✕</button>
          </div>
        </div>
      </div>

      <div v-if="documents.length === 0 && !loading" class="empty-state">
        <div class="empty-icon">📂</div>
        <div class="empty-text">暂无文档</div>
        <div class="empty-hint">上传文档后将在此处显示</div>
      </div>
    </div>

    <!-- Pagination -->
    <div v-if="totalPages > 1" class="pagination">
      <button :disabled="page === 0" @click="goToPage(0)">«</button>
      <button :disabled="page === 0" @click="goToPage(page - 1)">‹</button>

      <template v-for="p in totalPages" :key="p">
        <button
          v-if="p === 1 || p === totalPages || Math.abs(p - 1 - page) <= 2"
          :class="['page-btn', { active: p - 1 === page }]"
          @click="goToPage(p - 1)"
        >{{ p }}</button>
        <span v-else-if="p === 2 || p === totalPages - 1" class="page-dots">...</span>
      </template>

      <button :disabled="page >= totalPages - 1" @click="goToPage(page + 1)">›</button>
      <button :disabled="page >= totalPages - 1" @click="goToPage(totalPages - 1)">»</button>
    </div>
  </div>
</template>

<style scoped>
.documents-view {
  height: 100%;
  display: flex;
  flex-direction: column;
  background: #f8fafc;
  overflow: hidden;
}

/* Toolbar */
.toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 20px;
  background: white;
  border-bottom: 1px solid #e2e8f0;
  gap: 12px;
  flex-wrap: wrap;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.search-box input {
  width: 240px;
  padding: 7px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 13px;
  outline: none;
  font-family: 'JetBrains Mono', monospace;
}

.search-box input:focus {
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59,130,246,0.15);
}

.status-tabs {
  display: flex;
  gap: 2px;
  background: #f1f5f9;
  border-radius: 6px;
  padding: 2px;
}

.tab {
  padding: 4px 12px;
  border: none;
  background: none;
  font-size: 12px;
  color: #64748b;
  cursor: pointer;
  border-radius: 4px;
  font-family: 'JetBrains Mono', monospace;
  transition: all 0.15s;
}

.tab:hover { color: #1e3a5f; }

.tab.active {
  background: white;
  color: #1e3a5f;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0,0,0,0.06);
}

.filter-select {
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
  background: white;
  color: #475569;
  font-family: 'JetBrains Mono', monospace;
}

.total-count {
  font-size: 12px;
  color: #94a3b8;
}

.btn-toggle-upload {
  padding: 7px 16px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-toggle-upload:hover { background: #2563eb; }

/* Upload panel */
.upload-panel {
  background: white;
  border-bottom: 1px solid #e2e8f0;
  padding: 16px 20px;
}

.upload-area {
  border: 2px dashed #cbd5e1;
  border-radius: 8px;
  padding: 24px;
  text-align: center;
  transition: all 0.2s;
}

.upload-area.dragover {
  border-color: #3b82f6;
  background: #eff6ff;
}

.upload-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.upload-icon {
  font-size: 32px;
  font-weight: 300;
  color: #94a3b8;
  width: 48px;
  height: 48px;
  border: 2px dashed #94a3b8;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.upload-text { font-size: 13px; color: #64748b; }

.upload-btn {
  background: #3b82f6;
  color: white;
  padding: 6px 16px;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
}

.upload-btn:hover { background: #2563eb; }

.upload-hint {
  font-size: 11px;
  color: #94a3b8;
}

.upload-options {
  display: flex;
  gap: 20px;
  margin-top: 12px;
  font-size: 12px;
}

.option-item {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #475569;
}

.option-item select {
  padding: 4px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  font-size: 12px;
  background: white;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.checkbox-label input { accent-color: #3b82f6; }

/* Upload queue */
.upload-queue {
  margin-top: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 10px 14px;
}

.queue-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 11px;
  color: #64748b;
  margin-bottom: 8px;
}

.btn-clear {
  font-size: 11px;
  color: #3b82f6;
  background: none;
  border: none;
  cursor: pointer;
}

.queue-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
  font-size: 12px;
}

.q-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.q-dot.pending { background: #94a3b8; }
.q-dot.uploading { background: #f59e0b; animation: pulse 0.8s infinite; }
.q-dot.done { background: #22c55e; }
.q-dot.error { background: #ef4444; }

@keyframes pulse { 50% { opacity: 0.4; } }

.q-name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.q-size { color: #94a3b8; }
.q-status { font-size: 11px; color: #64748b; }

/* Batch bar */
.batch-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 20px;
  background: #eff6ff;
  border-bottom: 1px solid #bfdbfe;
  font-size: 12px;
  color: #1e40af;
}

.btn-batch-delete {
  padding: 4px 12px;
  background: #ef4444;
  color: white;
  border: none;
  border-radius: 4px;
  font-size: 11px;
  cursor: pointer;
}

.btn-batch-clear {
  padding: 4px 12px;
  background: none;
  color: #64748b;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  font-size: 11px;
  cursor: pointer;
}

/* Loading */
.loading-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px;
  gap: 12px;
  color: #64748b;
  font-size: 13px;
}

.spinner {
  width: 28px;
  height: 28px;
  border: 3px solid #e2e8f0;
  border-top-color: #3b82f6;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin { to { transform: rotate(360deg); } }

/* Document grid */
.doc-grid {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 12px;
  align-content: start;
}

.doc-card {
  display: flex;
  flex-direction: column;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  transition: all 0.15s;
  overflow: hidden;
}

.doc-card:hover {
  border-color: #93c5fd;
  box-shadow: 0 2px 8px rgba(59,130,246,0.08);
}

.doc-card.selected {
  border-color: #3b82f6;
  background: #f8faff;
}

.card-select {
  padding: 8px 12px 0;
  cursor: pointer;
}

.checkbox {
  width: 16px;
  height: 16px;
  border: 2px solid #cbd5e1;
  border-radius: 4px;
  transition: all 0.15s;
}

.checkbox.checked {
  background: #3b82f6;
  border-color: #3b82f6;
  position: relative;
}

.checkbox.checked::after {
  content: '✓';
  position: absolute;
  top: -1px;
  left: 2px;
  color: white;
  font-size: 11px;
}

.card-body {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 8px 12px 12px;
  cursor: pointer;
}

.card-icon {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  font-size: 12px;
  font-weight: 700;
  flex-shrink: 0;
}

.card-info {
  flex: 1;
  min-width: 0;
}

.card-title {
  font-size: 14px;
  font-weight: 600;
  color: #1e3a5f;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.card-meta {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 4px;
  display: flex;
  gap: 4px;
}

.card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 12px 10px;
}

.card-status {
  font-size: 11px;
  display: flex;
  align-items: center;
  gap: 5px;
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.card-actions {
  display: flex;
  gap: 4px;
}

.btn-icon {
  width: 26px;
  height: 26px;
  border: none;
  background: #f1f5f9;
  border-radius: 6px;
  cursor: pointer;
  font-size: 12px;
  color: #64748b;
  display: flex;
  align-items: center;
  justify-content: center;
}

.btn-icon:hover { background: #e2e8f0; }

.btn-del { color: #ef4444; }
.btn-del:hover { background: #fef2f2; }

/* Empty */
.empty-state {
  grid-column: 1 / -1;
  text-align: center;
  padding: 80px 20px;
  color: #94a3b8;
}

.empty-icon { font-size: 48px; margin-bottom: 12px; }
.empty-text { font-size: 16px; font-weight: 500; color: #64748b; }
.empty-hint { font-size: 12px; color: #94a3b8; margin-top: 4px; }

/* Pagination */
.pagination {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 4px;
  padding: 12px 20px;
  background: white;
  border-top: 1px solid #e2e8f0;
}

.pagination button {
  min-width: 32px;
  height: 32px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: white;
  cursor: pointer;
  font-size: 12px;
  color: #475569;
  font-family: 'JetBrains Mono', monospace;
}

.pagination button:hover:not(:disabled) { background: #f1f5f9; }

.pagination button:disabled {
  opacity: 0.3;
  cursor: default;
}

.pagination button.active {
  background: #3b82f6;
  color: white;
  border-color: #3b82f6;
}

.page-dots {
  color: #94a3b8;
  font-size: 12px;
  padding: 0 4px;
}
</style>
