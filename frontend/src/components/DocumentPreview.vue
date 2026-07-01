<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { documentsApi } from '../services/api'
import { marked } from 'marked'
import * as pdfjsLib from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl

const props = defineProps<{
  docId: string
  fileType: string
}>()

const loading = ref(false)
const error = ref('')
const previewData = ref<{
  preview_type: string
  subtype?: string
  content: string | null
  download_url: string
} | null>(null)

// PDF rendering
const pdfCanvas = ref<HTMLCanvasElement>()
const pdfPage = ref(1)
const pdfTotalPages = ref(0)
const pdfScale = ref(1.5)
let pdfDoc: any = null

async function loadPreview() {
  loading.value = true
  error.value = ''

  try {
    previewData.value = await documentsApi.preview(props.docId)
  } catch (e) {
    error.value = `预览加载失败: ${e}`
  } finally {
    loading.value = false
  }
}

async function renderPdf() {
  if (!pdfCanvas.value || previewData.value?.preview_type !== 'pdf') return

  try {
    const loadingTask = pdfjsLib.getDocument({ url: previewData.value.download_url })
    pdfDoc = await loadingTask.promise
    pdfTotalPages.value = pdfDoc.numPages
    await renderPdfPage()
  } catch (e) {
    error.value = `PDF 渲染失败: ${e}`
  }
}

async function renderPdfPage() {
  if (!pdfDoc || !pdfCanvas.value) return

  try {
    const page = await pdfDoc.getPage(pdfPage.value)
    const viewport = page.getViewport({ scale: pdfScale.value })
    const canvas = pdfCanvas.value
    const ctx = canvas.getContext('2d')!
    canvas.width = viewport.width
    canvas.height = viewport.height

    await page.render({ canvasContext: ctx, viewport }).promise
  } catch (e) {
    console.error('Page render error:', e)
  }
}

function prevPage() {
  if (pdfPage.value > 1) {
    pdfPage.value--
    renderPdfPage()
  }
}

function nextPage() {
  if (pdfPage.value < pdfTotalPages.value) {
    pdfPage.value++
    renderPdfPage()
  }
}

function zoomIn() { pdfScale.value = Math.min(4, pdfScale.value + 0.25); renderPdfPage() }
function zoomOut() { pdfScale.value = Math.max(0.5, pdfScale.value - 0.25); renderPdfPage() }

function renderMarkdown(text: string): string {
  return marked.parse(text) as string
}

function downloadFile() {
  if (previewData.value?.download_url) {
    window.open(previewData.value.download_url, '_blank')
  }
}

onMounted(async () => {
  await loadPreview()
  if (previewData.value?.preview_type === 'pdf') {
    await renderPdf()
  }
})

watch(() => props.docId, async () => {
  pdfDoc = null
  pdfPage.value = 1
  pdfTotalPages.value = 0
  await loadPreview()
  if (previewData.value?.preview_type === 'pdf') {
    await renderPdf()
  }
})
</script>

<template>
  <div class="document-preview">
    <!-- Loading -->
    <div v-if="loading" class="preview-loading">
      <div class="spinner"></div>
      <span>正在加载预览...</span>
    </div>

    <!-- Error -->
    <div v-else-if="error" class="preview-error">{{ error }}</div>

    <!-- PDF Preview -->
    <div v-else-if="previewData?.preview_type === 'pdf'" class="preview-pdf">
      <div class="pdf-toolbar">
        <button @click="prevPage" :disabled="pdfPage <= 1">上一页</button>
        <span>{{ pdfPage }} / {{ pdfTotalPages }}</span>
        <button @click="nextPage" :disabled="pdfPage >= pdfTotalPages">下一页</button>
        <button @click="zoomOut">－</button>
        <span>{{ Math.round(pdfScale * 100) }}%</span>
        <button @click="zoomIn">＋</button>
        <button @click="downloadFile" class="btn-download">下载</button>
      </div>
      <div class="pdf-container">
        <canvas ref="pdfCanvas"></canvas>
      </div>
    </div>

    <!-- Markdown Preview -->
    <div
      v-else-if="previewData?.preview_type === 'text' && previewData?.subtype === 'md'"
      class="preview-markdown"
      v-html="renderMarkdown(previewData?.content || '')"
    ></div>

    <!-- Text Preview -->
    <div v-else-if="previewData?.preview_type === 'text'" class="preview-text">
      <pre>{{ previewData?.content }}</pre>
    </div>

    <!-- HTML Preview -->
    <div v-else-if="previewData?.preview_type === 'html'" class="preview-html">
      <div v-html="previewData?.content"></div>
    </div>

    <!-- Unsupported -->
    <div v-else-if="previewData?.preview_type === 'unsupported'" class="preview-unsupported">
      <p>{{ previewData?.content }}</p>
      <button @click="downloadFile" class="btn-download">下载文件</button>
    </div>
  </div>
</template>

<style scoped>
.document-preview {
  min-height: 300px;
  background: #f8fafc;
  border-radius: 8px;
  overflow: hidden;
}

.preview-loading,
.preview-error,
.preview-unsupported {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 60px 20px;
  color: #64748b;
  gap: 12px;
  font-size: 14px;
}

.preview-error { color: #ef4444; }

.spinner {
  width: 32px;
  height: 32px;
  border: 3px solid #e2e8f0;
  border-top-color: #3b82f6;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}

@keyframes spin { to { transform: rotate(360deg); } }

.pdf-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: white;
  border-bottom: 1px solid #e2e8f0;
  font-size: 12px;
  flex-wrap: wrap;
}

.pdf-toolbar button {
  padding: 4px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  background: white;
  cursor: pointer;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
}

.pdf-toolbar button:disabled {
  opacity: 0.4;
  cursor: default;
}

.pdf-toolbar button:hover:not(:disabled) {
  background: #f1f5f9;
}

.btn-download {
  margin-left: auto;
  background: #3b82f6 !important;
  color: white !important;
  border-color: #3b82f6 !important;
}

.pdf-container {
  text-align: center;
  background: #94a3b8;
  padding: 16px;
  min-height: 400px;
}

.pdf-container canvas {
  box-shadow: 0 2px 12px rgba(0,0,0,0.15);
  max-width: 100%;
  height: auto;
}

.preview-markdown {
  padding: 24px;
  max-width: 800px;
  margin: 0 auto;
  font-size: 14px;
  line-height: 1.8;
  color: #334155;
}

.preview-markdown :deep(h1), .preview-markdown :deep(h2), .preview-markdown :deep(h3) {
  color: #1e3a5f;
  margin: 1.2em 0 0.6em;
}

.preview-markdown :deep(h1) { font-size: 1.5em; }
.preview-markdown :deep(h2) { font-size: 1.25em; }
.preview-markdown :deep(h3) { font-size: 1.1em; }

.preview-markdown :deep(code) {
  background: #f1f5f9;
  padding: 2px 6px;
  border-radius: 4px;
  font-size: 0.9em;
}

.preview-markdown :deep(pre) {
  background: #1e293b;
  color: #e2e8f0;
  padding: 16px;
  border-radius: 8px;
  overflow-x: auto;
}

.preview-markdown :deep(pre code) {
  background: none;
  padding: 0;
}

.preview-markdown :deep(table) {
  border-collapse: collapse;
  width: 100%;
}

.preview-markdown :deep(th), .preview-markdown :deep(td) {
  border: 1px solid #e2e8f0;
  padding: 8px 12px;
  text-align: left;
}

.preview-markdown :deep(th) {
  background: #f1f5f9;
  font-weight: 600;
}

.preview-markdown :deep(blockquote) {
  border-left: 4px solid #3b82f6;
  padding-left: 16px;
  color: #64748b;
  margin: 1em 0;
}

.preview-text {
  padding: 24px;
}

.preview-text pre {
  white-space: pre-wrap;
  font-size: 13px;
  line-height: 1.8;
  color: #334155;
  font-family: 'JetBrains Mono', monospace;
}

.preview-html {
  padding: 24px;
  max-width: 800px;
  margin: 0 auto;
  font-size: 14px;
  line-height: 1.8;
  color: #334155;
}

.preview-html :deep(h1), .preview-html :deep(h2), .preview-html :deep(h3) {
  color: #1e3a5f;
  margin: 1em 0 0.5em;
}

.preview-html :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 1em 0;
}

.preview-html :deep(th), .preview-html :deep(td) {
  border: 1px solid #e2e8f0;
  padding: 6px 10px;
  text-align: left;
  font-size: 13px;
}

.preview-html :deep(th) {
  background: #f1f5f9;
}
</style>
