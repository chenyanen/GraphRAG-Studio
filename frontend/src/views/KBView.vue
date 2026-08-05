<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import { knowledgeBasesApi, documentsApi } from '../services/api'
import type { KnowledgeBase, KbMember, Document, UploadOptions, DocumentListParams } from '../types'

const router = useRouter()

// ── KB list ──
const kbs = ref<KnowledgeBase[]>([])
const loading = ref(false)
const showCreate = ref(false)
const selectedKb = ref<KnowledgeBase | null>(null)
const activeTab = ref<'docs' | 'members' | 'settings'>('docs')

// Create form
const newName = ref('')
const newDesc = ref('')
const newVisibility = ref<'shared' | 'private'>('private')

// ── Documents tab ──
const documents = ref<Document[]>([])
const docsLoading = ref(false)
const docsTotal = ref(0)
const searchQuery = ref('')
const statusFilter = ref('')
const fileTypeFilter = ref('')
const sortBy = ref('created_at')
const sortOrder = ref('desc')
const page = ref(0)
const pageSize = 20
const uploading = ref(false)
const dragover = ref(false)

interface QueueItem {
  file: File
  status: 'pending' | 'uploading' | 'done' | 'error'
  error?: string
}
const uploadQueue = ref<QueueItem[]>([])
const showUploadPanel = ref(false)
const parseMethod = ref<'standard' | 'precision'>('standard')
const chunkStrategy = ref<'fixed_token' | 'paragraph'>('fixed_token')
const enrichMetadata = ref(false)
const selectedIds = ref<Set<string>>(new Set())

const totalPages = computed(() => Math.max(1, Math.ceil(docsTotal.value / pageSize)))

const statusTabs = [
  { value: '', label: '全部' },
  { value: 'indexed', label: '已索引' },
  { value: 'indexing', label: '处理中' },
  { value: 'failed', label: '失败' },
]

const fileTypes = ['', 'pdf', 'docx', 'md', 'txt', 'xlsx', 'csv', 'html']

// ── Members tab ──
const members = ref<KbMember[]>([])
const membersLoading = ref(false)
const newMemberUserId = ref('')
const newMemberRole = ref<'editor' | 'viewer'>('viewer')

// ── Settings tab ──
const editName = ref('')
const editDesc = ref('')
const editVisibility = ref<'shared' | 'private'>('shared')
const transferUserId = ref('')
const showTransfer = ref(false)

// ── KB CRUD ──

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

async function createKB() {
  if (!newName.value.trim()) return
  try {
    await knowledgeBasesApi.create(newName.value.trim(), newDesc.value, newVisibility.value)
    newName.value = ''
    newDesc.value = ''
    newVisibility.value = 'private'
    showCreate.value = false
    await loadKBs()
  } catch (e) {
    alert('创建失败: ' + (e as any).response?.data?.detail || e)
  }
}

async function deleteKB(kb: KnowledgeBase) {
  if (!confirm(`确定要删除知识库「${kb.name}」吗？此操作不可恢复。`)) return
  try {
    await knowledgeBasesApi.delete(kb.id)
    if (selectedKb.value?.id === kb.id) {
      selectedKb.value = null
      members.value = []
      documents.value = []
    }
    await loadKBs()
  } catch (e) {
    alert('删除失败: ' + (e as any).response?.data?.detail || e)
  }
}

function selectKB(kb: KnowledgeBase) {
  selectedKb.value = kb
  activeTab.value = 'docs'
  editName.value = kb.name
  editDesc.value = kb.description
  editVisibility.value = kb.visibility as 'shared' | 'private'
  page.value = 0
  searchQuery.value = ''
  statusFilter.value = ''
  fileTypeFilter.value = ''
  selectedIds.value.clear()
  loadDocuments()
  loadMembers(kb.id)
}

async function updateKB() {
  if (!selectedKb.value) return
  try {
    await knowledgeBasesApi.update(selectedKb.value.id, {
      name: editName.value,
      description: editDesc.value,
      visibility: editVisibility.value,
    })
    await loadKBs()
    const updated = kbs.value.find(k => k.id === selectedKb.value!.id)
    if (updated) selectedKb.value = updated
  } catch (e) {
    alert('更新失败: ' + (e as any).response?.data?.detail || e)
  }
}

// ── Documents ──

async function loadDocuments() {
  if (!selectedKb.value) return
  docsLoading.value = true
  try {
    const params: DocumentListParams = {
      limit: pageSize,
      offset: page.value * pageSize,
      sort_by: sortBy.value,
      order: sortOrder.value,
      kb_id: selectedKb.value.id,
    }
    if (searchQuery.value) params.q = searchQuery.value
    if (statusFilter.value) params.status = statusFilter.value
    if (fileTypeFilter.value) params.file_type = fileTypeFilter.value

    const result = await documentsApi.list(params)
    documents.value = result.documents
    docsTotal.value = result.total
  } catch (error) {
    console.error('Failed to load documents:', error)
  } finally {
    docsLoading.value = false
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

function handleFiles(files: FileList | File[]) {
  for (const file of Array.from(files)) {
    uploadQueue.value.push({ file, status: 'pending' })
  }
  processQueue()
}

async function processQueue() {
  const item = uploadQueue.value.find(q => q.status === 'pending')
  if (!item || !selectedKb.value) return

  item.status = 'uploading'
  uploading.value = true
  try {
    const options: UploadOptions & { kb_id?: string } = {
      parse_method: parseMethod.value,
      chunk_strategy: chunkStrategy.value,
      enrich_metadata: enrichMetadata.value,
      kb_id: selectedKb.value.id,
    }
    await documentsApi.upload(item.file, options)
    item.status = 'done'
  } catch (e) {
    item.status = 'error'
    item.error = String(e)
  }
  uploading.value = false

  const remaining = uploadQueue.value.filter(q => q.status === 'pending')
  if (remaining.length > 0) {
    setTimeout(() => processQueue(), 500)
  } else {
    await loadDocuments()
    await loadKBs()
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

async function deleteDocument(docId: string) {
  if (!confirm('确定要删除这个文档吗？')) return
  try {
    await documentsApi.delete(docId)
    selectedIds.value.delete(docId)
    await loadDocuments()
    await loadKBs()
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
  await loadKBs()
}

function toggleSelect(docId: string) {
  const next = new Set(selectedIds.value)
  if (next.has(docId)) next.delete(docId)
  else next.add(docId)
  selectedIds.value = next
}

function goToDetail(docId: string) {
  router.push(`/documents/${docId}`)
}

// ── Members ──

async function loadMembers(kbId: string) {
  membersLoading.value = true
  try {
    members.value = await knowledgeBasesApi.listMembers(kbId)
  } catch (e) {
    console.error('Failed to load members:', e)
  } finally {
    membersLoading.value = false
  }
}

async function addMember() {
  if (!selectedKb.value || !newMemberUserId.value.trim()) return
  try {
    await knowledgeBasesApi.addMember(selectedKb.value.id, newMemberUserId.value.trim(), newMemberRole.value)
    newMemberUserId.value = ''
    newMemberRole.value = 'viewer'
    await loadMembers(selectedKb.value.id)
  } catch (e) {
    alert('添加成员失败: ' + (e as any).response?.data?.detail || e)
  }
}

async function updateMemberRole(member: KbMember, newRole: string) {
  if (!selectedKb.value) return
  try {
    await knowledgeBasesApi.updateMember(selectedKb.value.id, member.user_id, newRole)
    await loadMembers(selectedKb.value.id)
  } catch (e) {
    alert('更新失败: ' + (e as any).response?.data?.detail || e)
  }
}

async function removeMember(member: KbMember) {
  if (!selectedKb.value) return
  if (!confirm(`确定要移除成员 ${member.username} 吗？`)) return
  try {
    await knowledgeBasesApi.removeMember(selectedKb.value.id, member.user_id)
    await loadMembers(selectedKb.value.id)
  } catch (e) {
    alert('移除失败: ' + (e as any).response?.data?.detail || e)
  }
}

async function transferOwner() {
  if (!selectedKb.value || !transferUserId.value.trim()) return
  try {
    await knowledgeBasesApi.transfer(selectedKb.value.id, transferUserId.value.trim())
    transferUserId.value = ''
    showTransfer.value = false
    await loadKBs()
    const updated = kbs.value.find(k => k.id === selectedKb.value!.id)
    if (updated) selectedKb.value = updated
  } catch (e) {
    alert('转移失败: ' + (e as any).response?.data?.detail || e)
  }
}

// ── Helpers ──

function formatSize(bytes: number): string {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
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

function getVisibilityLabel(v: string): string {
  return v === 'shared' ? '共享' : '私有'
}

function getVisibilityColor(v: string): string {
  return v === 'shared' ? '#22c55e' : '#f59e0b'
}

function getRoleLabel(r: string | null): string {
  const map: Record<string, string> = { owner: '所有者', admin: '管理员', editor: '编辑者', viewer: '查看者' }
  return map[r || ''] || r || '-'
}

let searchTimer: ReturnType<typeof setTimeout>
function onSearchInput() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 0
    loadDocuments()
  }, 300)
}

onMounted(loadKBs)
</script>

<template>
  <div class="kb-view">
    <!-- Left: KB list -->
    <div class="kb-list-panel">
      <div class="panel-header">
        <h3>知识库</h3>
        <button class="btn-create" @click="showCreate = !showCreate">+ 新建</button>
      </div>

      <div v-if="showCreate" class="create-form">
        <input v-model="newName" placeholder="知识库名称" maxlength="200" />
        <textarea v-model="newDesc" placeholder="描述（可选）" rows="2"></textarea>
        <div class="visibility-select">
          <label><input type="radio" v-model="newVisibility" value="private" /> 私有</label>
          <label><input type="radio" v-model="newVisibility" value="shared" /> 共享</label>
        </div>
        <button class="btn-submit" @click="createKB">创建</button>
      </div>

      <div class="kb-list">
        <div v-if="loading" class="loading">加载中...</div>
        <div
          v-for="kb in kbs"
          :key="kb.id"
          :class="['kb-item', { active: selectedKb?.id === kb.id }]"
          @click="selectKB(kb)"
        >
          <div class="kb-item-header">
            <span class="kb-name">{{ kb.name }}</span>
            <span class="kb-visibility" :style="{ color: getVisibilityColor(kb.visibility) }">
              {{ getVisibilityLabel(kb.visibility) }}
            </span>
          </div>
          <div class="kb-item-meta">
            <span>{{ kb.doc_count }} 文档</span>
            <span>{{ kb.member_count }} 成员</span>
            <span class="kb-role">{{ getRoleLabel(kb.user_role) }}</span>
          </div>
        </div>
        <div v-if="!loading && kbs.length === 0" class="empty">暂无知识库</div>
      </div>
    </div>

    <!-- Right: Detail with tabs -->
    <div class="kb-detail-panel">
      <template v-if="selectedKb">
        <!-- Header -->
        <div class="detail-header">
          <h3>{{ selectedKb.name }}</h3>
          <span class="detail-visibility" :style="{ color: getVisibilityColor(selectedKb.visibility) }">
            {{ getVisibilityLabel(selectedKb.visibility) }}
          </span>
          <span class="detail-role">{{ getRoleLabel(selectedKb.user_role) }}</span>
        </div>

        <!-- Tabs -->
        <div class="tab-bar">
          <button :class="['tab-btn', { active: activeTab === 'docs' }]" @click="activeTab = 'docs'">文档</button>
          <button :class="['tab-btn', { active: activeTab === 'members' }]" @click="activeTab = 'members'">成员</button>
          <button :class="['tab-btn', { active: activeTab === 'settings' }]" @click="activeTab = 'settings'">设置</button>
        </div>

        <!-- ═══ Documents Tab ═══ -->
        <div v-if="activeTab === 'docs'" class="tab-content">
          <!-- Toolbar -->
          <div class="docs-toolbar">
            <div class="toolbar-left">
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
                  :class="['stab', { active: statusFilter === tab.value }]"
                  @click="handleStatusFilter(tab.value)"
                >{{ tab.label }}</button>
              </div>
              <select v-model="fileTypeFilter" @change="handleSearch" class="filter-select">
                <option value="">所有类型</option>
                <option v-for="ft in fileTypes.filter(Boolean)" :key="ft" :value="ft">{{ ft.toUpperCase() }}</option>
              </select>
            </div>
            <div class="toolbar-right">
              <span class="total-count">共 {{ docsTotal }} 个文档</span>
              <button
                v-if="selectedKb.user_role && ['owner', 'admin', 'editor'].includes(selectedKb.user_role)"
                class="btn-toggle-upload"
                @click="showUploadPanel = !showUploadPanel"
              >{{ showUploadPanel ? '收起上传' : '+ 上传文档' }}</button>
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
                <span class="upload-text">拖拽文件到此处上传到「{{ selectedKb.name }}」</span>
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
          <div v-if="docsLoading && documents.length === 0" class="loading-state">
            <div class="spinner"></div>
            <span>加载中...</span>
          </div>

          <!-- Document grid -->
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
                  <button class="btn-icon" title="下载" @click.stop="openDownload(doc.id)">&#8595;</button>
                  <button
                    v-if="selectedKb.user_role && ['owner', 'admin', 'editor'].includes(selectedKb.user_role)"
                    class="btn-icon btn-del"
                    title="删除"
                    @click.stop="deleteDocument(doc.id)"
                  >&#10005;</button>
                </div>
              </div>
            </div>

            <div v-if="documents.length === 0 && !docsLoading" class="empty-state">
              <div class="empty-icon">&#128193;</div>
              <div class="empty-text">暂无文档</div>
              <div class="empty-hint">上传文档后将在此处显示</div>
            </div>
          </div>

          <!-- Pagination -->
          <div v-if="totalPages > 1" class="pagination">
            <button :disabled="page === 0" @click="goToPage(0)">&laquo;</button>
            <button :disabled="page === 0" @click="goToPage(page - 1)">&lsaquo;</button>
            <template v-for="p in totalPages" :key="p">
              <button
                v-if="p === 1 || p === totalPages || Math.abs(p - 1 - page) <= 2"
                :class="['page-btn', { active: p - 1 === page }]"
                @click="goToPage(p - 1)"
              >{{ p }}</button>
              <span v-else-if="p === 2 || p === totalPages - 1" class="page-dots">...</span>
            </template>
            <button :disabled="page >= totalPages - 1" @click="goToPage(page + 1)">&rsaquo;</button>
            <button :disabled="page >= totalPages - 1" @click="goToPage(totalPages - 1)">&raquo;</button>
          </div>
        </div>

        <!-- ═══ Members Tab ═══ -->
        <div v-if="activeTab === 'members'" class="tab-content">
          <div v-if="membersLoading" class="loading">加载中...</div>
          <table v-else class="members-table">
            <thead>
              <tr>
                <th>用户</th>
                <th>角色</th>
                <th>授权人</th>
                <th>时间</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="m in members" :key="m.user_id">
                <td>{{ m.username }}</td>
                <td>
                  <select
                    :value="m.role"
                    @change="updateMemberRole(m, ($event.target as HTMLSelectElement).value)"
                    :disabled="!selectedKb.user_role || !['owner', 'admin', 'editor'].includes(selectedKb.user_role)"
                  >
                    <option value="editor">编辑者</option>
                    <option value="viewer">查看者</option>
                  </select>
                </td>
                <td>{{ m.granted_by_name }}</td>
                <td>{{ formatDate(m.created_at) }}</td>
                <td>
                  <button
                    v-if="selectedKb.user_role && ['owner', 'admin', 'editor'].includes(selectedKb.user_role)"
                    class="btn-remove"
                    @click="removeMember(m)"
                  >移除</button>
                </td>
              </tr>
              <tr v-if="members.length === 0">
                <td colspan="5" class="empty-row">暂无成员</td>
              </tr>
            </tbody>
          </table>
          <div v-if="selectedKb.user_role && ['owner', 'admin', 'editor'].includes(selectedKb.user_role)" class="add-member">
            <input v-model="newMemberUserId" placeholder="用户 ID" />
            <select v-model="newMemberRole">
              <option value="editor">编辑者</option>
              <option value="viewer">查看者</option>
            </select>
            <button @click="addMember">添加</button>
          </div>
        </div>

        <!-- ═══ Settings Tab ═══ -->
        <div v-if="activeTab === 'settings'" class="tab-content">
          <!-- Edit section -->
          <div v-if="selectedKb.user_role && ['owner', 'admin', 'editor'].includes(selectedKb.user_role)" class="section">
            <h4>基本信息</h4>
            <div class="form-row">
              <label>名称</label>
              <input v-model="editName" />
            </div>
            <div class="form-row">
              <label>描述</label>
              <textarea v-model="editDesc" rows="2"></textarea>
            </div>
            <div class="form-row">
              <label>可见性</label>
              <div class="visibility-select">
                <label><input type="radio" v-model="editVisibility" value="private" /> 私有</label>
                <label><input type="radio" v-model="editVisibility" value="shared" /> 共享</label>
              </div>
            </div>
            <button class="btn-save" @click="updateKB">保存</button>
          </div>

          <!-- Transfer ownership -->
          <div v-if="selectedKb.user_role === 'owner'" class="section">
            <h4>转移所有权</h4>
            <div v-if="!showTransfer">
              <button class="btn-transfer" @click="showTransfer = true">转移给其他用户</button>
            </div>
            <div v-else class="transfer-form">
              <input v-model="transferUserId" placeholder="新所有者用户 ID" />
              <button class="btn-confirm-transfer" @click="transferOwner">确认转移</button>
              <button class="btn-cancel" @click="showTransfer = false; transferUserId = ''">取消</button>
            </div>
          </div>

          <!-- Danger zone -->
          <div v-if="selectedKb.user_role === 'owner'" class="section danger">
            <h4>危险操作</h4>
            <button class="btn-delete" @click="deleteKB(selectedKb)">删除此知识库</button>
          </div>
        </div>
      </template>

      <div v-else class="no-selection">
        <div class="no-selection-icon">&#128218;</div>
        <div>选择左侧知识库查看详情</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.kb-view {
  display: flex;
  height: 100%;
  overflow: hidden;
  background: #f8fafc;
}

/* ── Left panel ── */
.kb-list-panel {
  width: 280px;
  min-width: 280px;
  background: white;
  border-right: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 14px 16px;
  border-bottom: 1px solid #e2e8f0;
}

.panel-header h3 {
  font-size: 15px;
  font-weight: 600;
  color: #1e3a5f;
}

.btn-create {
  padding: 5px 12px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-create:hover { background: #2563eb; }

.create-form {
  padding: 12px 16px;
  border-bottom: 1px solid #e2e8f0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.create-form input,
.create-form textarea {
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 13px;
  font-family: 'JetBrains Mono', monospace;
  outline: none;
}

.create-form input:focus,
.create-form textarea:focus { border-color: #3b82f6; }

.visibility-select {
  display: flex;
  gap: 12px;
  font-size: 12px;
  color: #475569;
}

.visibility-select label {
  display: flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.btn-submit {
  padding: 6px 16px;
  background: #22c55e;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.kb-list {
  flex: 1;
  overflow-y: auto;
}

.kb-item {
  padding: 12px 16px;
  border-bottom: 1px solid #f1f5f9;
  cursor: pointer;
  transition: background 0.15s;
}

.kb-item:hover { background: #f8fafc; }
.kb-item.active { background: #eff6ff; border-left: 3px solid #3b82f6; }

.kb-item-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.kb-name {
  font-size: 13px;
  font-weight: 600;
  color: #1e3a5f;
}

.kb-visibility {
  font-size: 11px;
  font-weight: 500;
}

.kb-item-meta {
  display: flex;
  gap: 10px;
  font-size: 11px;
  color: #94a3b8;
  margin-top: 4px;
}

.kb-role {
  color: #3b82f6;
  font-weight: 500;
}

.empty, .loading {
  padding: 20px;
  text-align: center;
  color: #94a3b8;
  font-size: 13px;
}

/* ── Right panel ── */
.kb-detail-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.detail-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 16px 24px 0;
}

.detail-header h3 {
  font-size: 18px;
  font-weight: 700;
  color: #1e3a5f;
}

.detail-visibility {
  font-size: 12px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
  background: #f1f5f9;
}

.detail-role {
  font-size: 12px;
  color: #3b82f6;
  font-weight: 500;
}

/* ── Tab bar ── */
.tab-bar {
  display: flex;
  gap: 0;
  padding: 12px 24px 0;
  border-bottom: 1px solid #e2e8f0;
}

.tab-btn {
  padding: 8px 20px;
  border: none;
  background: none;
  font-size: 13px;
  font-weight: 500;
  color: #64748b;
  cursor: pointer;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  font-family: 'JetBrains Mono', monospace;
  transition: all 0.15s;
}

.tab-btn:hover { color: #1e3a5f; }

.tab-btn.active {
  color: #3b82f6;
  border-bottom-color: #3b82f6;
  font-weight: 600;
}

.tab-content {
  flex: 1;
  overflow-y: auto;
  padding: 16px 24px 24px;
}

/* ── Documents toolbar ── */
.docs-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

.search-box input {
  width: 200px;
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 12px;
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

.stab {
  padding: 4px 10px;
  border: none;
  background: none;
  font-size: 11px;
  color: #64748b;
  cursor: pointer;
  border-radius: 4px;
  font-family: 'JetBrains Mono', monospace;
  transition: all 0.15s;
}

.stab:hover { color: #1e3a5f; }

.stab.active {
  background: white;
  color: #1e3a5f;
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0,0,0,0.06);
}

.filter-select {
  padding: 5px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 11px;
  background: white;
  color: #475569;
  font-family: 'JetBrains Mono', monospace;
}

.total-count {
  font-size: 12px;
  color: #94a3b8;
}

.btn-toggle-upload {
  padding: 6px 14px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-toggle-upload:hover { background: #2563eb; }

/* ── Upload ── */
.upload-panel {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 14px;
  margin-bottom: 12px;
}

.upload-area {
  border: 2px dashed #cbd5e1;
  border-radius: 8px;
  padding: 20px;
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
  gap: 6px;
}

.upload-icon {
  font-size: 28px;
  font-weight: 300;
  color: #94a3b8;
  width: 40px;
  height: 40px;
  border: 2px dashed #94a3b8;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.upload-text { font-size: 12px; color: #64748b; }

.upload-btn {
  background: #3b82f6;
  color: white;
  padding: 5px 14px;
  border-radius: 6px;
  font-size: 12px;
  cursor: pointer;
}

.upload-btn:hover { background: #2563eb; }

.upload-hint { font-size: 11px; color: #94a3b8; }

.upload-options {
  display: flex;
  gap: 16px;
  margin-top: 10px;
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

.upload-queue {
  margin-top: 10px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 8px 12px;
}

.queue-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 11px;
  color: #64748b;
  margin-bottom: 6px;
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
  padding: 3px 0;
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

/* ── Batch bar ── */
.batch-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  margin-bottom: 12px;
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

/* ── Loading ── */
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

/* ── Document grid ── */
.doc-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 10px;
  align-content: start;
}

.doc-card {
  display: flex;
  flex-direction: column;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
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
  padding: 6px 10px 0;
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
  content: '\2713';
  position: absolute;
  top: -1px;
  left: 2px;
  color: white;
  font-size: 11px;
}

.card-body {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 6px 10px 10px;
  cursor: pointer;
}

.card-icon {
  width: 36px;
  height: 36px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: white;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
}

.card-info {
  flex: 1;
  min-width: 0;
}

.card-title {
  font-size: 13px;
  font-weight: 600;
  color: #1e3a5f;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.card-meta {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 3px;
  display: flex;
  gap: 4px;
}

.card-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 10px 8px;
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
  width: 24px;
  height: 24px;
  border: none;
  background: #f1f5f9;
  border-radius: 5px;
  cursor: pointer;
  font-size: 11px;
  color: #64748b;
  display: flex;
  align-items: center;
  justify-content: center;
}

.btn-icon:hover { background: #e2e8f0; }
.btn-del { color: #ef4444; }
.btn-del:hover { background: #fef2f2; }

.empty-state {
  grid-column: 1 / -1;
  text-align: center;
  padding: 60px 20px;
  color: #94a3b8;
}

.empty-icon { font-size: 40px; margin-bottom: 8px; }
.empty-text { font-size: 14px; font-weight: 500; color: #64748b; }
.empty-hint { font-size: 12px; color: #94a3b8; margin-top: 4px; }

/* ── Pagination ── */
.pagination {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 4px;
  padding: 12px 0 0;
}

.pagination button {
  min-width: 30px;
  height: 30px;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background: white;
  cursor: pointer;
  font-size: 12px;
  color: #475569;
  font-family: 'JetBrains Mono', monospace;
}

.pagination button:hover:not(:disabled) { background: #f1f5f9; }
.pagination button:disabled { opacity: 0.3; cursor: default; }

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

/* ── Members ── */
.members-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  margin-bottom: 12px;
}

.members-table th {
  text-align: left;
  padding: 8px 10px;
  color: #64748b;
  font-weight: 500;
  border-bottom: 1px solid #e2e8f0;
}

.members-table td {
  padding: 8px 10px;
  border-bottom: 1px solid #f1f5f9;
  color: #1e3a5f;
}

.members-table select {
  padding: 3px 6px;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
}

.empty-row {
  text-align: center;
  color: #94a3b8;
  padding: 16px !important;
}

.btn-remove {
  padding: 3px 8px;
  background: #fef2f2;
  color: #ef4444;
  border: 1px solid #fecaca;
  border-radius: 4px;
  font-size: 11px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-remove:hover { background: #fee2e2; }

.add-member {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.add-member input {
  flex: 1;
  max-width: 260px;
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
  outline: none;
}

.add-member select {
  padding: 6px 8px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
}

.add-member button {
  padding: 6px 14px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

/* ── Settings ── */
.section {
  margin-bottom: 24px;
  padding-bottom: 16px;
  border-bottom: 1px solid #e2e8f0;
}

.section h4 {
  font-size: 14px;
  font-weight: 600;
  color: #1e3a5f;
  margin-bottom: 12px;
}

.form-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 10px;
}

.form-row label {
  font-size: 12px;
  color: #475569;
  min-width: 50px;
}

.form-row input,
.form-row textarea {
  flex: 1;
  max-width: 400px;
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 13px;
  font-family: 'JetBrains Mono', monospace;
  outline: none;
}

.btn-save {
  padding: 6px 16px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-save:hover { background: #2563eb; }

.btn-transfer {
  padding: 6px 14px;
  background: #f59e0b;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.transfer-form {
  display: flex;
  gap: 8px;
  align-items: center;
}

.transfer-form input {
  flex: 1;
  max-width: 260px;
  padding: 6px 10px;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
  outline: none;
}

.btn-confirm-transfer {
  padding: 6px 14px;
  background: #ef4444;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-cancel {
  padding: 6px 14px;
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.danger { border-bottom: none; }
.danger h4 { color: #ef4444; }

.btn-delete {
  padding: 6px 14px;
  background: #ef4444;
  color: white;
  border: none;
  border-radius: 5px;
  font-size: 12px;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
}

.btn-delete:hover { background: #dc2626; }

/* ── No selection ── */
.no-selection {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #94a3b8;
  font-size: 14px;
  gap: 12px;
}

.no-selection-icon { font-size: 48px; }
</style>
