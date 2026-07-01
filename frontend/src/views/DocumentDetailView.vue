<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { documentsApi } from '../services/api'
import type { Document, Chunk, DocumentStats } from '../types'
import DocumentPreview from '../components/DocumentPreview.vue'

const route = useRoute()
const router = useRouter()
const docId = route.params.id as string

const doc = ref<Document | null>(null)
const stats = ref<DocumentStats | null>(null)
const chunks = ref<Chunk[]>([])
const loading = ref(false)
const error = ref('')
const expandAll = ref(false)

// Edit state
const editingTitle = ref(false)
const editTitle = ref('')
const editingMetadata = ref(false)
const metadataStr = ref('')
const metadataError = ref('')

// Reprocess state
const showReprocess = ref(false)
const reprocessStrategy = ref('fixed_token')
const reprocessLoading = ref(false)

// Delete state
const showDeleteConfirm = ref(false)
const deleteLoading = ref(false)

async function loadDoc() {
  loading.value = true
  error.value = ''
  try {
    const [docData, statsData, chunksData] = await Promise.all([
      documentsApi.get(docId),
      documentsApi.getStats(docId),
      documentsApi.getChunks(docId),
    ])
    doc.value = docData
    stats.value = statsData
    chunks.value = chunksData.chunks
  } catch (e) {
    error.value = `加载失败: ${e}`
  } finally {
    loading.value = false
  }
}

async function saveTitle() {
  if (!doc.value || !editTitle.value.trim()) return
  try {
    const updated = await documentsApi.update(docId, { title: editTitle.value.trim() })
    doc.value = updated
    editingTitle.value = false
  } catch (e) {
    error.value = `保存标题失败: ${e}`
  }
}

function startEditMetadata() {
  metadataStr.value = JSON.stringify(doc.value?.metadata || {}, null, 2)
  metadataError.value = ''
  editingMetadata.value = true
}

async function saveMetadata() {
  try {
    const parsed = JSON.parse(metadataStr.value)
    const updated = await documentsApi.update(docId, { metadata: parsed })
    doc.value = updated
    editingMetadata.value = false
  } catch (e) {
    metadataError.value = `JSON 格式错误: ${e}`
  }
}

async function handleReprocess() {
  reprocessLoading.value = true
  try {
    await documentsApi.reprocess(docId, {
      chunk_strategy: reprocessStrategy.value as 'fixed_token' | 'paragraph',
      enrich_metadata: false,
    })
    showReprocess.value = false
    await loadDoc()
  } catch (e) {
    error.value = `重新处理失败: ${e}`
  } finally {
    reprocessLoading.value = false
  }
}

async function handleDelete() {
  deleteLoading.value = true
  try {
    await documentsApi.delete(docId)
    router.push('/documents')
  } catch (e) {
    error.value = `删除失败: ${e}`
    deleteLoading.value = false
  }
}

// Expose to ensure template detection by vue-tsc
defineExpose({ handleReprocess, handleDelete })

function formatSize(bytes: number): string {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

const statusLabels: Record<string, string> = {
  pending: '待处理', parsing: '解析中', chunking: '切分中',
  indexing: '索引中', indexed: '已索引', graph_building: '图谱构建中', failed: '失败',
}
const statusColors: Record<string, string> = {
  pending: '#94a3b8', parsing: '#f59e0b', chunking: '#f59e0b',
  indexing: '#3b82f6', indexed: '#22c55e', graph_building: '#8b5cf6', failed: '#ef4444',
}

onMounted(loadDoc)
</script>

<template>
  <div class="detail-page">
    <!-- Loading -->
    <div v-if="loading" class="detail-loading">
      <div class="spinner"></div>
      <span>加载文档详情...</span>
    </div>

    <!-- Error -->
    <div v-else-if="error" class="detail-error">{{ error }}</div>

    <!-- Content -->
    <template v-else-if="doc">
      <!-- Header -->
      <div class="detail-header">
        <button class="btn-back" @click="router.push('/documents')">← 返回列表</button>

        <div class="header-main">
          <div class="title-row">
            <template v-if="editingTitle">
              <input
                v-model="editTitle"
                class="title-input"
                @keydown.enter="saveTitle"
                @keydown.escape="editingTitle = false"
                autofocus
              />
              <button class="btn-save" @click="saveTitle">保存</button>
              <button class="btn-cancel" @click="editingTitle = false">取消</button>
            </template>
            <template v-else>
              <h1 @click="editingTitle = true; editTitle = doc.title" title="点击编辑标题">{{ doc.title }}</h1>
            </template>

            <span class="status-badge" :style="{ background: statusColors[doc.status] }">
              {{ statusLabels[doc.status] || doc.status }}
            </span>
          </div>

          <div class="header-actions">
            <a :href="`/api/documents/${docId}/download`" class="btn-action" download>下载</a>
            <button class="btn-action" @click="showReprocess = true">重新处理</button>
            <button class="btn-action btn-danger" @click="showDeleteConfirm = true">删除</button>
          </div>
        </div>
      </div>

      <!-- Body -->
      <div class="detail-body">
        <!-- Left: Preview + Info -->
        <div class="detail-left">
          <!-- Info grid -->
          <div class="info-grid">
            <div class="info-item">
              <span class="info-label">文件名</span>
              <span class="info-value">{{ doc.file_name }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">文件类型</span>
              <span class="info-value">{{ doc.file_type?.toUpperCase() }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">文件大小</span>
              <span class="info-value">{{ formatSize(doc.file_size) }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">解析方式</span>
              <span class="info-value">{{ doc.parse_method || 'standard' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">Chunk 数</span>
              <span class="info-value">{{ doc.chunk_count }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">创建时间</span>
              <span class="info-value">{{ new Date(doc.created_at).toLocaleString('zh-CN') }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">总 Token</span>
              <span class="info-value">{{ stats?.total_tokens?.toLocaleString() || '-' }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">平均 Token/Chunk</span>
              <span class="info-value">{{ stats?.avg_tokens_per_chunk || '-' }}</span>
            </div>
          </div>

          <!-- Metadata editor -->
          <div class="metadata-section">
            <div class="section-header">
              <h3>元数据</h3>
              <button v-if="!editingMetadata" class="btn-mini" @click="startEditMetadata">编辑</button>
            </div>
            <template v-if="editingMetadata">
              <textarea
                v-model="metadataStr"
                class="metadata-textarea"
                rows="6"
              ></textarea>
              <div v-if="metadataError" class="metadata-error">{{ metadataError }}</div>
              <div class="metadata-actions">
                <button class="btn-save" @click="saveMetadata">保存</button>
                <button class="btn-cancel" @click="editingMetadata = false">取消</button>
              </div>
            </template>
            <pre v-else class="metadata-display">{{ JSON.stringify(doc.metadata, null, 2) || '{}' }}</pre>
          </div>

          <!-- Preview -->
          <div class="preview-section">
            <div class="section-header">
              <h3>文档预览</h3>
            </div>
            <DocumentPreview :doc-id="docId" :file-type="doc.file_type" />
          </div>
        </div>

        <!-- Right: Chunks -->
        <div class="detail-right">
          <div class="chunk-header">
            <h3>Chunk 列表 ({{ chunks.length }})</h3>
            <label class="expand-toggle">
              <input type="checkbox" v-model="expandAll" /> 全部展开
            </label>
          </div>

          <!-- Token distribution -->
          <div v-if="stats?.min_tokens !== undefined" class="token-dist">
            <div class="dist-bar">
              <div class="dist-label">Token 范围</div>
              <div class="dist-values">{{ stats.min_tokens }} – {{ stats.max_tokens }}</div>
            </div>
            <div v-for="s in stats.strategies" :key="s.split_strategy" class="dist-bar">
              <div class="dist-label">策略: {{ s.split_strategy }}</div>
              <div class="dist-values">{{ s.cnt }} 个 chunk</div>
            </div>
          </div>

          <div class="chunk-list">
            <div
              v-for="chunk in chunks"
              :key="chunk.id"
              class="chunk-item"
              :class="{ expanded: expandAll || (chunk as any)._expanded }"
              @click="(chunk as any)._expanded = !(chunk as any)._expanded"
            >
              <div class="chunk-summary">
                <span class="chunk-index">#{{ chunk.chunk_index }}</span>
                <span class="chunk-tokens">{{ chunk.token_count }} tokens</span>
                <span v-if="chunk.page_range?.length" class="chunk-page">
                  页 {{ chunk.page_range[0] }}<span v-if="chunk.page_range[1]">-{{ chunk.page_range[1] }}</span>
                </span>
                <span v-if="chunk.heading_hierarchy?.length" class="chunk-heading">
                  {{ chunk.heading_hierarchy.join(' > ') }}
                </span>
                <span class="chunk-strategy">{{ chunk.split_strategy }}</span>
              </div>
              <div v-if="expandAll || (chunk as any)._expanded" class="chunk-body">
                <div class="chunk-text">{{ chunk.text }}</div>
                <div v-if="chunk.metadata?.summary" class="chunk-enrich">
                  <div class="enrich-item"><strong>摘要:</strong> {{ chunk.metadata.summary }}</div>
                  <div v-if="chunk.metadata?.keywords?.length" class="enrich-item">
                    <strong>关键词:</strong> {{ chunk.metadata.keywords.join(', ') }}
                  </div>
                  <div v-if="chunk.metadata?.questions?.length" class="enrich-item">
                    <strong>相关问题:</strong> {{ chunk.metadata.questions.join('; ') }}
                  </div>
                </div>
              </div>
            </div>
            </div>
          </div>
        </div>
    </template>

    <!-- Reprocess dialog -->
    <div v-if="showReprocess" class="modal-overlay" @click.self="showReprocess = false">
      <div class="modal">
        <h3>重新处理文档</h3>
        <div class="form-group">
          <label>切分策略</label>
          <select v-model="reprocessStrategy">
            <option value="fixed_token">固定 Token 切分</option>
            <option value="paragraph">段落切分</option>
          </select>
        </div>
        <div class="modal-actions">
          <button class="btn-save" :disabled="reprocessLoading" @click="handleReprocess">
            {{ reprocessLoading ? '处理中...' : '开始' }}
          </button>
          <button class="btn-cancel" @click="showReprocess = false">取消</button>
        </div>
      </div>
    </div>

    <!-- Delete confirm -->
    <div v-if="showDeleteConfirm" class="modal-overlay" @click.self="showDeleteConfirm = false">
      <div class="modal">
        <h3>确认删除</h3>
        <p>将删除文档 "{{ doc?.title }}" 及其所有 chunks、向量数据与图谱节点，此操作不可撤销。</p>
        <div class="modal-actions">
          <button class="btn-save btn-danger" :disabled="deleteLoading" @click="handleDelete">
            {{ deleteLoading ? '删除中...' : '确认删除' }}
          </button>
          <button class="btn-cancel" @click="showDeleteConfirm = false">取消</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.detail-page {
  height: 100%;
  display: flex;
  flex-direction: column;
  background: #f8fafc;
}

.detail-loading,
.detail-error {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 80px;
  color: #64748b;
  gap: 12px;
  font-size: 14px;
}

.detail-error { color: #ef4444; }

.spinner {
  width: 32px;
  height: 32px;
  border: 3px solid #e2e8f0;
  border-top-color: #3b82f6;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin { to { transform: rotate(360deg); } }

/* Header */
.detail-header {
  padding: 16px 24px;
  background: white;
  border-bottom: 1px solid #e2e8f0;
}

.btn-back {
  font-size: 12px;
  color: #3b82f6;
  background: none;
  border: none;
  cursor: pointer;
  padding: 0;
  margin-bottom: 8px;
  font-family: 'JetBrains Mono', monospace;
}

.btn-back:hover { text-decoration: underline; }

.header-main {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  flex-wrap: wrap;
}

.title-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.title-row h1 {
  font-size: 20px;
  font-weight: 700;
  color: #1e3a5f;
  cursor: pointer;
  padding: 2px 4px;
  border-radius: 4px;
  transition: background 0.15s;
}

.title-row h1:hover { background: #f1f5f9; }

.title-input {
  font-size: 18px;
  padding: 4px 8px;
  border: 1px solid #3b82f6;
  border-radius: 4px;
  outline: none;
  font-family: 'JetBrains Mono', monospace;
  width: 300px;
}

.status-badge {
  padding: 2px 10px;
  border-radius: 10px;
  font-size: 11px;
  font-weight: 600;
  color: white;
}

.header-actions {
  display: flex;
  gap: 8px;
}

.btn-action {
  padding: 6px 14px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: white;
  font-size: 12px;
  cursor: pointer;
  color: #475569;
  text-decoration: none;
  font-family: 'JetBrains Mono', monospace;
}

.btn-action:hover { background: #f1f5f9; }

.btn-danger {
  color: #ef4444;
  border-color: #fecaca;
}

.btn-danger:hover { background: #fef2f2; }

.btn-save {
  padding: 4px 12px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-save:hover { background: #2563eb; }
.btn-save:disabled { opacity: 0.6; cursor: not-allowed; }

.btn-cancel {
  padding: 4px 12px;
  background: white;
  color: #64748b;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-cancel:hover { background: #f1f5f9; }

.btn-mini {
  font-size: 11px;
  color: #3b82f6;
  background: none;
  border: none;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

/* Body */
.detail-body {
  flex: 1;
  display: flex;
  gap: 0;
  overflow-y: auto;
}

.detail-left {
  flex: 1;
  padding: 16px 24px;
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
}

.detail-right {
  width: 420px;
  border-left: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  background: white;
  overflow-y: auto;
}

/* Info grid */
.info-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  background: white;
  padding: 16px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.info-label {
  font-size: 11px;
  color: #94a3b8;
  text-transform: uppercase;
}

.info-value {
  font-size: 13px;
  color: #334155;
  font-weight: 500;
}

/* Metadata */
.metadata-section {
  background: white;
  padding: 16px;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.section-header h3 {
  font-size: 13px;
  font-weight: 600;
  color: #1e3a5f;
}

.metadata-display {
  font-size: 11px;
  color: #64748b;
  background: #f8fafc;
  padding: 8px;
  border-radius: 4px;
  overflow-x: auto;
  font-family: 'JetBrains Mono', monospace;
  max-height: 150px;
  overflow-y: auto;
}

.metadata-textarea {
  width: 100%;
  font-size: 11px;
  font-family: 'JetBrains Mono', monospace;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  padding: 8px;
  resize: vertical;
}

.metadata-error {
  font-size: 11px;
  color: #ef4444;
  margin-top: 4px;
}

.metadata-actions {
  margin-top: 8px;
  display: flex;
  gap: 8px;
}

/* Preview */
.preview-section {
  background: white;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  min-height: 0;
}

/* Chunks */
.chunk-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid #e2e8f0;
}

.chunk-header h3 {
  font-size: 13px;
  font-weight: 600;
  color: #1e3a5f;
}

.expand-toggle {
  font-size: 11px;
  color: #64748b;
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.token-dist {
  padding: 12px 16px;
  border-bottom: 1px solid #e2e8f0;
}

.dist-bar {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  padding: 2px 0;
}

.dist-label { color: #94a3b8; }
.dist-values { color: #475569; font-weight: 500; }

.chunk-list {
  flex: 1;
  overflow-y: auto;
}

.chunk-item {
  border-bottom: 1px solid #f1f5f9;
  cursor: pointer;
}

.chunk-item:hover { background: #f8fafc; }

.chunk-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  font-size: 11px;
  flex-wrap: wrap;
}

.chunk-index {
  font-weight: 600;
  color: #3b82f6;
  min-width: 24px;
}

.chunk-tokens {
  background: #f1f5f9;
  padding: 1px 6px;
  border-radius: 4px;
  color: #64748b;
}

.chunk-page {
  color: #94a3b8;
}

.chunk-heading {
  color: #475569;
  font-weight: 500;
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chunk-strategy {
  margin-left: auto;
  color: #94a3b8;
  font-size: 10px;
}

.chunk-body {
  padding: 0 16px 12px;
}

.chunk-text {
  font-size: 12px;
  line-height: 1.7;
  color: #334155;
  white-space: pre-wrap;
  max-height: 240px;
  overflow-y: auto;
  background: #f8fafc;
  padding: 10px;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
}

.chunk-enrich {
  margin-top: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 11px;
  line-height: 1.6;
  color: #1e40af;
}

.enrich-item { margin-bottom: 4px; }
.enrich-item:last-child { margin-bottom: 0; }

/* Modal */
.modal-overlay {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.4);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 200;
}

.modal {
  background: white;
  padding: 24px;
  border-radius: 12px;
  width: 400px;
  max-width: 90vw;
  box-shadow: 0 20px 60px rgba(0,0,0,0.15);
}

.modal h3 {
  font-size: 16px;
  font-weight: 600;
  color: #1e3a5f;
  margin-bottom: 16px;
}

.modal p {
  font-size: 13px;
  color: #64748b;
  line-height: 1.6;
  margin-bottom: 16px;
}

.form-group {
  margin-bottom: 16px;
}

.form-group label {
  display: block;
  font-size: 12px;
  color: #475569;
  margin-bottom: 6px;
}

.form-group select {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 13px;
  background: white;
}

.modal-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
