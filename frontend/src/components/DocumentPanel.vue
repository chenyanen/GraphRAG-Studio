<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { documentsApi } from '../services/api'
import type { Document, UploadOptions } from '../types'
import ChunkViewer from './ChunkViewer.vue'

const documents = ref<Document[]>([])
const loading = ref(false)
const uploading = ref(false)
const dragover = ref(false)
const selectedDocId = ref<string | null>(null)
const showChunkViewer = ref(false)

// Upload options
const parseMethod = ref<'standard' | 'precision'>('standard')
const chunkStrategy = ref<'fixed_token' | 'paragraph'>('fixed_token')
const enrichMetadata = ref(false)

// Load documents
async function loadDocuments() {
  loading.value = true
  try {
    const { documents: docs } = await documentsApi.list()
    documents.value = docs
  } catch (error) {
    console.error('Failed to load documents:', error)
  } finally {
    loading.value = false
  }
}

// Upload file
async function uploadFile(file: File) {
  uploading.value = true
  try {
    const options: UploadOptions = {
      parse_method: parseMethod.value,
      chunk_strategy: chunkStrategy.value,
      enrich_metadata: enrichMetadata.value,
    }
    await documentsApi.upload(file, options)
    await loadDocuments()
  } catch (error) {
    console.error('Upload failed:', error)
    alert('Upload failed')
  } finally {
    uploading.value = false
  }
}

// Handle file input change
function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.[0]) {
    uploadFile(input.files[0])
    input.value = ''
  }
}

// Handle drag and drop
function handleDrop(event: DragEvent) {
  event.preventDefault()
  dragover.value = false
  const file = event.dataTransfer?.files[0]
  if (file) {
    uploadFile(file)
  }
}

function handleDragover(event: DragEvent) {
  event.preventDefault()
  dragover.value = true
}

function handleDragleave() {
  dragover.value = false
}

// Delete document
async function deleteDocument(docId: string) {
  if (!confirm('Are you sure you want to delete this document?')) return
  try {
    await documentsApi.delete(docId)
    await loadDocuments()
    if (selectedDocId.value === docId) {
      selectedDocId.value = null
      showChunkViewer.value = false
    }
  } catch (error) {
    console.error('Delete failed:', error)
  }
}

// View chunks
function viewChunks(docId: string) {
  if (selectedDocId.value === docId && showChunkViewer.value) {
    showChunkViewer.value = false
    selectedDocId.value = null
  } else {
    selectedDocId.value = docId
    showChunkViewer.value = true
  }
}

// Format file size
function formatSize(bytes: number): string {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB'
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB'
}

// Format date
function formatDate(dateStr: string): string {
  const date = new Date(dateStr)
  return date.toLocaleDateString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

// Get status color
function getStatusColor(status: string): string {
  switch (status) {
    case 'indexed': return '#34d399'
    case 'indexing': return '#fbbf24'
    case 'chunking': return '#fbbf24'
    case 'parsing': return '#fbbf24'
    case 'failed': return '#ef4444'
    default: return '#64748b'
  }
}

onMounted(loadDocuments)
</script>

<template>
  <div class="document-panel">
    <div class="panel-header">
      <h2>Documents</h2>
      <button class="btn-refresh" @click="loadDocuments" :disabled="loading">
        {{ loading ? '...' : '↻' }}
      </button>
    </div>

    <!-- Upload Area -->
    <div
      class="upload-area"
      :class="{ dragover, uploading }"
      @drop="handleDrop"
      @dragover="handleDragover"
      @dragleave="handleDragleave"
    >
      <div v-if="uploading" class="upload-status">
        <div class="spinner"></div>
        <span>Uploading & Processing...</span>
      </div>
      <div v-else class="upload-content">
        <span class="upload-icon">📄</span>
        <span>Drop file here or</span>
        <label class="upload-btn">
          Browse
          <input type="file" accept=".pdf,.md,.txt,.docx,.xlsx,.xls,.csv,.html" @change="handleFileChange" hidden />
        </label>
      </div>
    </div>

    <!-- Options -->
    <div class="options">
      <div class="option-row">
        <label>Parse Method:</label>
        <select v-model="parseMethod">
          <option value="standard">Standard (Fast)</option>
          <option value="precision">Precision (MinerU)</option>
        </select>
      </div>
      <div class="option-row">
        <label>Chunk Strategy:</label>
        <select v-model="chunkStrategy">
          <option value="fixed_token">Fixed Token</option>
          <option value="paragraph">Paragraph</option>
        </select>
      </div>
      <div class="option-row">
        <label>Enrich Metadata:</label>
        <input type="checkbox" v-model="enrichMetadata" />
      </div>
    </div>

    <!-- Document List -->
    <div class="doc-list">
      <div v-if="documents.length === 0" class="empty-state">
        No documents uploaded yet
      </div>
      <div v-for="doc in documents" :key="doc.id" :class="['doc-item', { selected: selectedDocId === doc.id }]">
        <div class="doc-info" @click="viewChunks(doc.id)">
          <div class="doc-name">{{ doc.file_name }}</div>
          <div class="doc-meta">
            <span class="doc-type">{{ doc.file_type.toUpperCase() }}</span>
            <span class="doc-size">{{ formatSize(doc.file_size) }}</span>
            <span class="doc-chunks">{{ doc.chunk_count }} chunks</span>
          </div>
          <div class="doc-bottom">
            <span :class="['doc-status', doc.status]">
              <span class="status-indicator" :style="{ background: getStatusColor(doc.status) }"></span>
              {{ doc.status }}
            </span>
            <span class="doc-date">{{ formatDate(doc.created_at) }}</span>
          </div>
        </div>
        <div class="doc-actions">
          <button
            v-if="doc.status === 'indexed' && doc.chunk_count > 0"
            class="btn-view-chunks"
            @click="viewChunks(doc.id)"
            title="View Chunks"
          >
            {{ selectedDocId === doc.id && showChunkViewer ? '✕' : '📄' }}
          </button>
          <button class="btn-delete" @click="deleteDocument(doc.id)" title="Delete">×</button>
        </div>
      </div>
    </div>

    <!-- Chunk Viewer -->
    <div v-if="showChunkViewer && selectedDocId" class="chunk-viewer-container">
      <ChunkViewer :doc-id="selectedDocId" />
    </div>
  </div>
</template>

<style scoped>
.document-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 16px;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.panel-header h2 {
  font-size: 14px;
  font-weight: 600;
  color: #1e40af;
}

.btn-refresh {
  background: #bfdbfe;
  border: 1px solid #60a5fa;
  border-radius: 4px;
  color: #1e40af;
  cursor: pointer;
  padding: 4px 8px;
  font-size: 14px;
}

.btn-refresh:hover {
  background: #93c5fd;
}

.upload-area {
  border: 2px dashed #60a5fa;
  border-radius: 8px;
  padding: 24px;
  text-align: center;
  margin-bottom: 12px;
  transition: all 0.2s;
  background: #dbeafe;
}

.upload-area.dragover {
  border-color: #3b82f6;
  background: #bfdbfe;
}

.upload-area.uploading {
  border-color: #f59e0b;
  background: #fef3c7;
}

.upload-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #3b82f6;
}

.upload-icon {
  font-size: 24px;
}

.upload-btn {
  background: #3b82f6;
  border: 1px solid #2563eb;
  border-radius: 4px;
  color: white;
  padding: 4px 12px;
  cursor: pointer;
  font-size: 11px;
  font-family: inherit;
}

.upload-btn:hover {
  background: #2563eb;
}

.upload-status {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #d97706;
}

.spinner {
  width: 16px;
  height: 16px;
  border: 2px solid #93c5fd;
  border-top-color: #3b82f6;
  border-radius: 50%;
  animation: spin 1s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.options {
  background: #dbeafe;
  border: 1px solid #93c5fd;
  border-radius: 6px;
  padding: 10px;
  margin-bottom: 16px;
}

.option-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 11px;
  color: #1e40af;
  padding: 4px 0;
}

.option-row select,
.option-row input[type="checkbox"] {
  background: white;
  border: 1px solid #60a5fa;
  border-radius: 4px;
  color: #1e3a5f;
  padding: 2px 6px;
  font-size: 11px;
  font-family: inherit;
}

.doc-list {
  flex: 1;
  overflow-y: auto;
}

.empty-state {
  text-align: center;
  padding: 32px;
  color: #3b82f6;
  font-size: 12px;
}

.doc-item {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 10px;
  background: white;
  border: 1px solid #93c5fd;
  border-radius: 6px;
  margin-bottom: 8px;
  transition: all 0.2s;
}

.doc-item.selected {
  border-color: #3b82f6;
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.2);
}

.doc-info {
  flex: 1;
  min-width: 0;
  cursor: pointer;
}

.doc-info {
  flex: 1;
  min-width: 0;
}

.doc-name {
  font-size: 12px;
  font-weight: 500;
  color: #1e3a5f;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.doc-meta {
  display: flex;
  gap: 8px;
  margin-top: 4px;
  font-size: 10px;
  color: #3b82f6;
}

.doc-type {
  background: #dbeafe;
  color: #1e40af;
  padding: 0 4px;
  border-radius: 2px;
}

.doc-bottom {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 6px;
}

.doc-status {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  color: #3b82f6;
  text-transform: capitalize;
}

.status-indicator {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.doc-date {
  font-size: 10px;
  color: #60a5fa;
}

.doc-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.btn-view-chunks {
  background: transparent;
  border: none;
  cursor: pointer;
  font-size: 14px;
  padding: 0 4px;
  line-height: 1;
  opacity: 0.7;
  transition: opacity 0.2s;
}

.btn-view-chunks:hover {
  opacity: 1;
}

.btn-delete {
  background: transparent;
  border: none;
  color: #93c5fd;
  cursor: pointer;
  font-size: 16px;
  padding: 0 4px;
  line-height: 1;
}

.btn-delete:hover {
  color: #ef4444;
}

.chunk-viewer-container {
  margin-top: 16px;
  max-height: 400px;
  overflow-y: auto;
}
</style>
