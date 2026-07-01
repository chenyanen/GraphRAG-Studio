<script setup lang="ts">
import { ref, watch } from 'vue'
import { documentsApi } from '../services/api'
import type { Chunk } from '../types'

const props = defineProps<{
  docId: string | null
}>()

const chunks = ref<Chunk[]>([])
const loading = ref(false)
const expandedChunk = ref<string | null>(null)

watch(() => props.docId, async (newDocId) => {
  if (newDocId) {
    await loadChunks(newDocId)
  } else {
    chunks.value = []
  }
})

async function loadChunks(docId: string) {
  loading.value = true
  try {
    const { chunks: data } = await documentsApi.getChunks(docId)
    chunks.value = data
  } catch (error) {
    console.error('Failed to load chunks:', error)
    chunks.value = []
  } finally {
    loading.value = false
  }
}

function toggleChunk(chunkId: string) {
  expandedChunk.value = expandedChunk.value === chunkId ? null : chunkId
}

</script>

<template>
  <div class="chunk-viewer">
    <div class="viewer-header">
      <h3>Document Chunks</h3>
      <span v-if="chunks.length > 0" class="chunk-count">{{ chunks.length }} chunks</span>
    </div>

    <div v-if="loading" class="loading">
      <div class="spinner"></div>
      <span>Loading chunks...</span>
    </div>

    <div v-else-if="chunks.length === 0" class="empty">
      No chunks available
    </div>

    <div v-else class="chunk-list">
      <div
        v-for="chunk in chunks"
        :key="chunk.id"
        :class="['chunk-item', { expanded: expandedChunk === chunk.id }]"
      >
        <div class="chunk-header" @click="toggleChunk(chunk.id)">
          <div class="chunk-info">
            <span class="chunk-index">#{{ chunk.chunk_index }}</span>
            <span class="chunk-tokens">{{ chunk.token_count }} tokens</span>
            <span v-if="chunk.heading_hierarchy.length > 0" class="chunk-heading">
              {{ chunk.heading_hierarchy.join(' > ') }}
            </span>
          </div>
          <span class="expand-icon">{{ expandedChunk === chunk.id ? '▼' : '▶' }}</span>
        </div>

        <div v-if="expandedChunk === chunk.id" class="chunk-detail">
          <div class="chunk-text">
            <div class="text-label">Content:</div>
            <pre>{{ chunk.text }}</pre>
          </div>

          <div class="chunk-meta">
            <div class="meta-item">
              <span class="meta-label">Strategy:</span>
              <span class="meta-value">{{ chunk.split_strategy }}</span>
            </div>
            <div v-if="chunk.block_types.length > 0" class="meta-item">
              <span class="meta-label">Block Types:</span>
              <span class="meta-value">{{ chunk.block_types.join(', ') }}</span>
            </div>
            <div v-if="chunk.page_range.length > 0" class="meta-item">
              <span class="meta-label">Page Range:</span>
              <span class="meta-value">{{ chunk.page_range.join('-') }}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chunk-viewer {
  border: 1px solid #93c5fd;
  border-radius: 8px;
  background: white;
  overflow: hidden;
}

.viewer-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: #dbeafe;
  border-bottom: 1px solid #93c5fd;
}

.viewer-header h3 {
  font-size: 14px;
  font-weight: 600;
  color: #1e40af;
}

.chunk-count {
  font-size: 11px;
  color: #3b82f6;
  background: #eff6ff;
  padding: 2px 8px;
  border-radius: 12px;
}

.loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 32px;
  color: #3b82f6;
  font-size: 12px;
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

.empty {
  padding: 32px;
  text-align: center;
  color: #93c5fd;
  font-size: 12px;
}

.chunk-list {
  max-height: 500px;
  overflow-y: auto;
}

.chunk-item {
  border-bottom: 1px solid #e2e8f0;
}

.chunk-item:last-child {
  border-bottom: none;
}

.chunk-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 16px;
  cursor: pointer;
  transition: background 0.2s;
}

.chunk-header:hover {
  background: #f0f9ff;
}

.chunk-info {
  display: flex;
  align-items: center;
  gap: 12px;
  flex: 1;
  min-width: 0;
}

.chunk-index {
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  min-width: 32px;
}

.chunk-tokens {
  font-size: 10px;
  color: #60a5fa;
  background: #dbeafe;
  padding: 2px 6px;
  border-radius: 4px;
}

.chunk-heading {
  font-size: 10px;
  color: #1e40af;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.expand-icon {
  font-size: 10px;
  color: #93c5fd;
  margin-left: 8px;
}

.chunk-detail {
  padding: 0 16px 16px;
  border-top: 1px solid #e2e8f0;
}

.chunk-text {
  margin-top: 12px;
}

.text-label {
  font-size: 10px;
  color: #3b82f6;
  margin-bottom: 6px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.chunk-text pre {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 12px;
  font-size: 12px;
  line-height: 1.6;
  color: #1e3a5f;
  white-space: pre-wrap;
  word-wrap: break-word;
  max-height: 200px;
  overflow-y: auto;
  font-family: 'JetBrains Mono', monospace;
}

.chunk-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid #e2e8f0;
}

.meta-item {
  display: flex;
  align-items: center;
  gap: 6px;
}

.meta-label {
  font-size: 10px;
  color: #60a5fa;
}

.meta-value {
  font-size: 10px;
  color: #1e40af;
  background: #dbeafe;
  padding: 2px 6px;
  border-radius: 4px;
}
</style>
