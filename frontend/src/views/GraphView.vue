<script setup lang="ts">
import { ref, onMounted, onUnmounted, nextTick, watch } from 'vue'
import * as d3 from 'd3'
import { graphApi } from '../services/graphApi'
import KBSelector from '../components/KBSelector.vue'
import type { GraphNode, GraphLink, GraphEntity, GraphRelation, Community, CommunityDetail } from '../types/graph'

const selectedKbIds = ref<string[]>([])
const selectedKbId = ref('')
const searchQuery = ref('')
const loading = ref(false)
const fusing = ref(false)
const fusionResult = ref('')
const error = ref('')
interface EntityDetail {
  name: string; type: string; description: string
  doc_ids?: string[]; doc_titles?: string[]
  chunks?: Array<{ chunk_id: string; doc_id: string; text_preview: string; mention_count: number }>
}
const selectedNode = ref<EntityDetail | null>(null)

async function fetchEntityDetail(entityName: string) {
  if (!selectedKbId.value) return
  try {
    const result = await graphApi.getEntity(selectedKbId.value, entityName)
    selectedNode.value = {
      name: result.entity.name,
      type: result.entity.type,
      description: result.entity.description || '',
      doc_ids: result.entity.doc_ids || [],
      doc_titles: result.entity.doc_titles || [],
      chunks: (result as any).chunks || [],
    }
  } catch {
    // Fallback: show basic info from local data
    const entity = currentEntities.value.find(e => e.name === entityName)
    if (entity) {
      selectedNode.value = {
        name: entity.name, type: entity.type, description: entity.description,
        doc_ids: entity.doc_ids || [], doc_titles: entity.doc_titles || [], chunks: [],
      }
    }
  }
}
const stats = ref({ entity_count: 0, relation_count: 0, community_count: 0 })
const tooltip = ref({ visible: false, x: 0, y: 0, content: '' })

// Community browsing
const communities = ref<Community[]>([])
const selectedCommunity = ref<CommunityDetail | null>(null)
const loadingCommunity = ref(false)

// Incremental graph data
const currentEntities = ref<GraphEntity[]>([])
const currentRelations = ref<GraphRelation[]>([])

const svgContainer = ref<HTMLDivElement>()
let svg: d3.Selection<SVGSVGElement, unknown, null, undefined>
let simulation: d3.Simulation<GraphNode, GraphLink>

const ENTITY_COLORS: Record<string, string> = {
  PERSON: '#ef4444',
  ORG: '#f97316',
  LOCATION: '#22c55e',
  EVENT: '#eab308',
  CONCEPT: '#3b82f6',
  DATE: '#8b5cf6',
  PRODUCT: '#06b6d4',
  METRIC: '#64748b',
}

// Rotating palette for document grouping
const DOC_PALETTE = [
  '#ef4444', '#f97316', '#eab308', '#22c55e', '#06b6d4',
  '#3b82f6', '#8b5cf6', '#ec4899', '#14b8a6', '#f43f5e',
  '#a855f7', '#0ea5e9', '#84cc16', '#f59e0b', '#6366f1',
]

const docColorMap = ref<Map<string, string>>(new Map())
const docTitleMap = ref<Map<string, string>>(new Map())
let docColorIndex = 0

function assignDocColor(docId: string): string {
  if (!docColorMap.value.has(docId)) {
    docColorMap.value.set(docId, DOC_PALETTE[docColorIndex % DOC_PALETTE.length])
    docColorIndex++
  }
  return docColorMap.value.get(docId)!
}

function buildDocMaps(entities: GraphEntity[]) {
  for (const e of entities) {
    if (e.doc_ids) {
      for (let i = 0; i < e.doc_ids.length; i++) {
        assignDocColor(e.doc_ids[i])
        if (e.doc_titles && e.doc_titles[i]) {
          docTitleMap.value.set(e.doc_ids[i], e.doc_titles[i])
        }
      }
    }
  }
}

function getDocIdForNode(entity: GraphEntity): string | null {
  if (entity.doc_ids && entity.doc_ids.length > 0) return entity.doc_ids[0]
  return null
}

function getColor(type: string): string {
  return ENTITY_COLORS[type] || '#94a3b8'
}

function getDocColor(docId: string | null): string {
  if (!docId) return '#cbd5e1'
  return docColorMap.value.get(docId) || '#cbd5e1'
}

function initSvg() {
  if (!svgContainer.value) return
  const { width, height } = svgContainer.value.getBoundingClientRect()

  svg = d3.select(svgContainer.value)
    .append('svg')
    .attr('width', width)
    .attr('height', height)

  const g = svg.append('g')

  const zoom = d3.zoom<SVGSVGElement, unknown>()
    .scaleExtent([0.1, 4])
    .on('zoom', (event) => {
      g.attr('transform', event.transform)
    })

  svg.call(zoom)

  // Click on background to deselect
  svg.on('click', (event) => {
    if (event.target === svg.node()) {
      selectedNode.value = null
    }
  })

  return g
}

function renderGraph(entities: GraphEntity[], relations: GraphRelation[]) {
  if (!svgContainer.value) return

  buildDocMaps(entities)

  const nodeMap = new Map<string, GraphNode>()
  entities.forEach((e) => {
    nodeMap.set(e.name, {
      id: e.name,
      name: e.name,
      type: e.type,
      description: e.description,
      docId: getDocIdForNode(e),
      docTitle: e.doc_titles?.[0],
    })
  })

  const links: GraphLink[] = []
  relations.forEach((r) => {
    if (nodeMap.has(r.source) && nodeMap.has(r.target)) {
      links.push({
        source: r.source,
        target: r.target,
        relation: r.relation,
        description: r.description,
      })
    }
  })

  const nodes = Array.from(nodeMap.values())
  const { width, height } = svgContainer.value.getBoundingClientRect()

  svg.selectAll('*').remove()
  const g = svg.append('g')

  // Arrow marker
  svg.append('defs').append('marker')
    .attr('id', 'arrowhead')
    .attr('viewBox', '0 -5 10 10')
    .attr('refX', 22)
    .attr('refY', 0)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto')
    .append('path')
    .attr('d', 'M0,-5L10,0L0,5')
    .attr('fill', '#94a3b8')

  // Highlighted arrow marker
  svg.append('defs').append('marker')
    .attr('id', 'arrowhead-highlight')
    .attr('viewBox', '0 -5 10 10')
    .attr('refX', 22)
    .attr('refY', 0)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto')
    .append('path')
    .attr('d', 'M0,-5L10,0L0,5')
    .attr('fill', '#3b82f6')

  const zoom = d3.zoom<SVGSVGElement, unknown>()
    .scaleExtent([0.1, 4])
    .on('zoom', (event) => {
      g.attr('transform', event.transform)
    })
  svg.call(zoom)

  // Links
  const link = g.append('g')
    .selectAll<SVGLineElement, GraphLink>('line')
    .data(links)
    .join('line')
    .attr('stroke', '#94a3b8')
    .attr('stroke-width', 1.5)
    .attr('stroke-opacity', 0.6)
    .attr('marker-end', 'url(#arrowhead)')
    .attr('cursor', 'pointer')
    .on('mouseenter', (_event, d) => {
      // Highlight connected nodes and this link
      const connectedIds = new Set([(d.source as GraphNode).id, (d.target as GraphNode).id])
      link
        .attr('stroke-opacity', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? 0.9 : 0.1
        })
        .attr('stroke', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? '#3b82f6' : '#94a3b8'
        })
        .attr('marker-end', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? 'url(#arrowhead-highlight)' : 'url(#arrowhead)'
        })
      node.attr('opacity', (n) => connectedIds.has(n.id) ? 1 : 0.2)
      linkLabel.attr('opacity', (l) => {
        const sid = (l.source as GraphNode).id
        const tid = (l.target as GraphNode).id
        return connectedIds.has(sid) && connectedIds.has(tid) ? 1 : 0.1
      })
    })
    .on('mouseleave', () => {
      link.attr('stroke-opacity', 0.6).attr('stroke', '#94a3b8').attr('marker-end', 'url(#arrowhead)')
      node.attr('opacity', 1)
      linkLabel.attr('opacity', 1)
    })

  // Link labels
  const linkLabel = g.append('g')
    .selectAll<SVGTextElement, GraphLink>('text')
    .data(links)
    .join('text')
    .text((d) => d.relation)
    .attr('font-size', 9)
    .attr('fill', '#64748b')
    .attr('text-anchor', 'middle')
    .attr('pointer-events', 'none')

  // Nodes
  const node = g.append('g')
    .selectAll<SVGGElement, GraphNode>('g')
    .data(nodes)
    .join('g')
    .attr('cursor', 'pointer')
    .on('click', (_event, d) => {
      fetchEntityDetail(d.name)
    })
    .on('dblclick', (_event, d) => {
      expandNode(d.name)
    })
    .on('mouseenter', (event, d) => {
      // Show tooltip
      const docHint = d.docTitle
        ? `\n📄 ${d.docTitle.length > 20 ? d.docTitle.slice(0, 20) + '…' : d.docTitle}`
        : ''
      tooltip.value = {
        visible: true,
        x: event.clientX + 12,
        y: event.clientY - 12,
        content: `${d.name}${docHint}\n${d.type}${d.description ? '\n' + d.description.slice(0, 80) : ''}`,
      }

      // Highlight connected
      const connectedIds = new Set<string>()
      connectedIds.add(d.id)
      links.forEach((l) => {
        const sid = (l.source as GraphNode).id
        const tid = (l.target as GraphNode).id
        if (sid === d.id) connectedIds.add(tid)
        if (tid === d.id) connectedIds.add(sid)
      })

      node.attr('opacity', (n) => connectedIds.has(n.id) ? 1 : 0.15)
      link
        .attr('stroke-opacity', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? 0.9 : 0.05
        })
        .attr('stroke', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? '#3b82f6' : '#94a3b8'
        })
        .attr('marker-end', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? 'url(#arrowhead-highlight)' : 'url(#arrowhead)'
        })
      linkLabel
        .attr('opacity', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? 1 : 0.05
        })
        .attr('fill', (l) => {
          const sid = (l.source as GraphNode).id
          const tid = (l.target as GraphNode).id
          return connectedIds.has(sid) && connectedIds.has(tid) ? '#3b82f6' : '#64748b'
        })
    })
    .on('mouseleave', () => {
      tooltip.value.visible = false
      node.attr('opacity', 1)
      link.attr('stroke-opacity', 0.6).attr('stroke', '#94a3b8').attr('marker-end', 'url(#arrowhead)')
      linkLabel.attr('opacity', 1).attr('fill', '#64748b')
    })
    .on('mousemove', (event) => {
      if (tooltip.value.visible) {
        tooltip.value.x = event.clientX + 12
        tooltip.value.y = event.clientY - 12
      }
    })
    .call(
      d3.drag<SVGGElement, GraphNode>()
        .on('start', (event, d) => {
          if (!event.active) simulation.alphaTarget(0.3).restart()
          d.fx = d.x
          d.fy = d.y
        })
        .on('drag', (event, d) => {
          d.fx = event.x
          d.fy = event.y
        })
        .on('end', (event, d) => {
          if (!event.active) simulation.alphaTarget(0)
          d.fx = null
          d.fy = null
        })
    )

  node.append('circle')
    .attr('r', (d) => Math.max(6, Math.min(18, d.name.length * 2 + 4)))
    .attr('fill', (d) => getColor(d.type))
    .attr('stroke', (d) => getDocColor(d.docId))
    .attr('stroke-width', 3)

  node.append('text')
    .text((d) => d.name.length > 8 ? d.name.slice(0, 8) + '…' : d.name)
    .attr('dy', (d) => Math.max(6, Math.min(18, d.name.length * 2 + 4)) + 12)
    .attr('text-anchor', 'middle')
    .attr('font-size', 10)
    .attr('fill', '#334155')
    .attr('pointer-events', 'none')

  // Simulation
  if (simulation) simulation.stop()
  simulation = d3.forceSimulation<GraphNode>(nodes)
    .force('link', d3.forceLink<GraphNode, GraphLink>(links).id((d) => d.id).distance(100))
    .force('charge', d3.forceManyBody().strength(-300))
    .force('center', d3.forceCenter(width / 2, height / 2))
    .force('collision', d3.forceCollide().radius(30))

  simulation.on('tick', () => {
    link
      .attr('x1', (d) => (d.source as GraphNode).x ?? 0)
      .attr('y1', (d) => (d.source as GraphNode).y ?? 0)
      .attr('x2', (d) => (d.target as GraphNode).x ?? 0)
      .attr('y2', (d) => (d.target as GraphNode).y ?? 0)

    linkLabel
      .attr('x', (d) => ((d.source as GraphNode).x! + (d.target as GraphNode).x!) / 2)
      .attr('y', (d) => ((d.source as GraphNode).y! + (d.target as GraphNode).y!) / 2)

    node.attr('transform', (d) => `translate(${d.x},${d.y})`)
  })
}

function mergeGraphData(newEntities: GraphEntity[], newRelations: GraphRelation[]) {
  const entityMap = new Map<string, GraphEntity>()
  for (const e of currentEntities.value) entityMap.set(e.name, e)
  for (const e of newEntities) {
    if (!entityMap.has(e.name)) {
      entityMap.set(e.name, e)
    } else {
      // Merge doc_ids from new entities into existing
      const existing = entityMap.get(e.name)!
      if (e.doc_ids) {
        const merged = new Set([...(existing.doc_ids || []), ...e.doc_ids])
        existing.doc_ids = Array.from(merged)
        existing.doc_titles = [...(existing.doc_titles || []), ...(e.doc_titles || [])]
      }
    }
  }
  currentEntities.value = Array.from(entityMap.values())

  const relationKeys = new Set(
    currentRelations.value.map((r) => `${r.source}|||${r.target}|||${r.relation}`)
  )
  for (const r of newRelations) {
    const key = `${r.source}|||${r.target}|||${r.relation}`
    if (!relationKeys.has(key)) {
      relationKeys.add(key)
      currentRelations.value.push(r)
    }
  }
}

async function expandNode(entityName: string) {
  if (!selectedKbId.value) return
  loading.value = true
  error.value = ''

  try {
    const result = await graphApi.getNeighbors(selectedKbId.value, entityName, 1)
    const neighbors: GraphEntity[] = result.neighbors.map((n: any) => ({
      name: n.name,
      type: n.type,
      description: n.description || '',
    }))
    const entity = result.entity as GraphEntity
    const allEntities = [entity, ...neighbors]
    const relations = result.relations as GraphRelation[]

    mergeGraphData(allEntities, relations)
    await nextTick()
    renderGraph(currentEntities.value, currentRelations.value)
  } catch (e) {
    error.value = `展开失败: ${e}`
  } finally {
    loading.value = false
  }
}

async function loadOverview() {
  if (!selectedKbId.value) return
  try {
    const overview = await graphApi.getOverview(selectedKbId.value)
    stats.value = overview
    if (overview.entity_count > 0) {
      await loadInitialGraph()
    }
  } catch {
    // Stats unavailable
  }
}

async function loadInitialGraph() {
  if (!selectedKbId.value || stats.value.entity_count === 0) return
  loading.value = true
  try {
    const result = await graphApi.explore(selectedKbId.value, 80)
    if (result.entities.length > 0) {
      currentEntities.value = result.entities
      currentRelations.value = result.relations
      await nextTick()
      renderGraph(result.entities, result.relations)
    }
  } catch {
    // Initial load failed
  } finally {
    loading.value = false
  }
}

async function doSearch() {
  if (!searchQuery.value.trim() || !selectedKbId.value) return
  loading.value = true
  error.value = ''
  selectedNode.value = null

  try {
    const result = await graphApi.search(selectedKbId.value, searchQuery.value.trim(), 100)
    if (result.entities.length === 0) {
      error.value = '未找到匹配的实体'
    } else {
      currentEntities.value = result.entities
      currentRelations.value = result.relations
      await nextTick()
      renderGraph(result.entities, result.relations)
    }
  } catch (e) {
    error.value = `搜索失败: ${e}`
  } finally {
    loading.value = false
  }
}

function resetToOverview() {
  if (stats.value.entity_count === 0) return
  selectedNode.value = null
  searchQuery.value = ''
  loadInitialGraph()
}

async function doFuseEntities() {
  if (!selectedKbId.value) return
  fusing.value = true
  fusionResult.value = ''
  try {
    const result = await graphApi.fuseEntities(selectedKbId.value)
    fusionResult.value = `融合完成: 检查了 ${result.pairs_checked} 对实体, 合并了 ${result.merged} 个`
    // Refresh graph
    if (result.merged > 0) {
      await loadInitialGraph()
    }
  } catch (e) {
    fusionResult.value = `融合失败: ${e}`
  } finally {
    fusing.value = false
  }
}

async function loadCommunities() {
  if (!selectedKbId.value) return
  try {
    communities.value = await graphApi.getAllCommunities(selectedKbId.value)
  } catch {
    communities.value = []
  }
}

async function showCommunityDetail(commId: number) {
  if (!selectedKbId.value) return
  loadingCommunity.value = true
  selectedNode.value = null
  try {
    selectedCommunity.value = await graphApi.getCommunity(selectedKbId.value, commId)
  } catch {
    selectedCommunity.value = null
  } finally {
    loadingCommunity.value = false
  }
}

function closeCommunityDetail() {
  selectedCommunity.value = null
}

async function showCommunityInGraph() {
  if (!selectedCommunity.value) return
  const commId = selectedCommunity.value.id
  loadingCommunity.value = true

  try {
    const result = await graphApi.getCommunitySubgraph(selectedKbId.value, commId, 100)
    if (result.entities.length > 0) {
      currentEntities.value = result.entities
      currentRelations.value = result.relations
      await nextTick()
      renderGraph(result.entities, result.relations)
    }
  } catch (e) {
    error.value = `加载社区子图失败: ${e}`
  } finally {
    loadingCommunity.value = false
  }
}

function onKeyDown(e: KeyboardEvent) {
  if (e.key === 'Enter') doSearch()
}

// Watch KB selection changes
watch(selectedKbIds, (ids) => {
  selectedKbId.value = ids.length > 0 ? ids[0] : ''
  if (selectedKbId.value) {
    currentEntities.value = []
    currentRelations.value = []
    communities.value = []
    selectedCommunity.value = null
    if (svg) svg.selectAll('*').remove()
    loadOverview()
    loadCommunities()
  } else {
    stats.value = { entity_count: 0, relation_count: 0, community_count: 0 }
    currentEntities.value = []
    currentRelations.value = []
    communities.value = []
    selectedCommunity.value = null
    if (svg) svg.selectAll('*').remove()
  }
})

onMounted(async () => {
  initSvg()
})

onUnmounted(() => {
  if (simulation) simulation.stop()
})
</script>

<template>
  <div class="graph-page">
    <div class="graph-main">
      <!-- Search bar -->
      <div class="graph-toolbar">
        <KBSelector v-model="selectedKbIds" :multiple="false" placeholder="选择知识库" />
        <div class="search-box">
          <input
            v-model="searchQuery"
            placeholder="搜索实体名称..."
            @keydown="onKeyDown"
            :disabled="!selectedKbId"
          />
          <button :disabled="loading || !selectedKbId" @click="doSearch">
            {{ loading ? '搜索中...' : '搜索' }}
          </button>
          <button class="btn-reset" :disabled="!selectedKbId" @click="resetToOverview">重置</button>
        </div>
        <div class="stats-bar">
          <span class="stat">实体: {{ stats.entity_count }}</span>
          <span class="stat">关系: {{ stats.relation_count }}</span>
          <span class="stat">社区: {{ stats.community_count }}</span>
        </div>
      </div>

      <!-- Graph canvas -->
      <div ref="svgContainer" class="graph-canvas">
        <div v-if="error" class="graph-error">{{ error }}</div>
        <div v-if="!selectedKbId" class="graph-hint">
          请先在左上角选择一个知识库，然后将显示该知识库的实体知识图谱。
        </div>
        <div v-else-if="!error && searchQuery === '' && stats.entity_count === 0" class="graph-hint">
          该知识库暂无图谱数据。上传文档后将自动构建实体知识图谱。
        </div>
        <div class="graph-hint-dblclick">
          双击节点展开邻居 &middot; 悬停高亮关联 &middot; 拖拽移动节点
        </div>

        <!-- Tooltip -->
        <div
          v-if="tooltip.visible"
          class="graph-tooltip"
          :style="{ left: tooltip.x + 'px', top: tooltip.y + 'px' }"
        >{{ tooltip.content }}</div>
      </div>
    </div>

    <!-- Side panel -->
    <aside class="graph-sidebar">
      <div v-if="selectedNode" class="entity-detail">
        <h3>{{ selectedNode.name }}</h3>
        <div class="detail-row">
          <span class="label">类型</span>
          <span :class="['badge', selectedNode.type.toLowerCase()]">{{ selectedNode.type }}</span>
        </div>
        <p v-if="selectedNode.description" class="desc">{{ selectedNode.description }}</p>

        <!-- Document membership -->
        <div v-if="selectedNode.doc_ids && selectedNode.doc_ids.length > 0" class="doc-membership">
          <h4>所属文档</h4>
          <div
            v-for="(docId, i) in selectedNode.doc_ids"
            :key="docId"
            class="doc-tag"
            :style="{ borderColor: getDocColor(docId), color: getDocColor(docId) }"
          >
            {{ selectedNode.doc_titles?.[i] || docId.slice(0, 8) + '...' }}
          </div>
        </div>

        <!-- Related chunks -->
        <div v-if="selectedNode.chunks && selectedNode.chunks.length > 0" class="chunk-list">
          <h4>关联切片 ({{ selectedNode.chunks.length }})</h4>
          <div v-for="(chunk, i) in selectedNode.chunks" :key="i" class="chunk-item">
            <div class="chunk-preview">{{ chunk.text_preview }}</div>
            <div class="chunk-meta">
              <span>提及 {{ chunk.mention_count }} 次</span>
              <span class="chunk-doc">{{ chunk.doc_id.slice(0, 8) + '...' }}</span>
            </div>
          </div>
        </div>

        <button class="btn-expand" :disabled="loading" @click="expandNode(selectedNode.name)">
          {{ loading ? '展开中...' : '展开邻居' }}
        </button>
        <p class="dblclick-hint">或双击图中节点</p>
      </div>
      <div v-else class="sidebar-empty">
        单击节点查看详情<br>
        <span class="hint">双击节点展开邻居</span>
      </div>

      <!-- Legend -->
      <div class="legend">
        <h4>实体类型</h4>
        <div v-for="(color, type) in ENTITY_COLORS" :key="type" class="legend-item">
          <span class="legend-dot" :style="{ background: color }"></span>
          <span>{{ type }}</span>
        </div>
      </div>

      <!-- Entity Fusion -->
      <div class="legend">
        <h4>实体融合</h4>
        <p class="fusion-desc">合并名称不同但指向同一真实实体的节点</p>
        <button class="btn-fuse" :disabled="fusing" @click="doFuseEntities">
          {{ fusing ? '融合中...' : '执行实体融合' }}
        </button>
        <p v-if="fusionResult" class="fusion-result">{{ fusionResult }}</p>
      </div>

      <!-- Communities -->
      <div v-if="communities.length > 0" class="legend">
        <h4>知识社区 ({{ communities.length }})</h4>
        <div v-if="selectedCommunity" class="community-detail">
          <div class="community-detail-header">
            <span class="community-title">{{ selectedCommunity.title }}</span>
            <button class="btn-close" @click="closeCommunityDetail">&times;</button>
          </div>
          <p class="community-summary">{{ selectedCommunity.summary }}</p>
          <div class="community-entities">
            <div class="community-entities-label">实体 ({{ selectedCommunity.entities?.length || 0 }})</div>
            <div class="community-entity-list">
              <span
                v-for="entity in (selectedCommunity.entities || []).slice(0, 20)"
                :key="entity.name"
                class="community-entity-tag"
                @click="fetchEntityDetail(entity.name)"
              >{{ entity.name }}</span>
            </div>
          </div>
          <button
            class="btn-show-graph"
            :disabled="loadingCommunity"
            @click="showCommunityInGraph"
          >在图谱中显示</button>
        </div>
        <div v-else class="community-list">
          <div
            v-for="comm in communities.slice(0, 20)"
            :key="comm.id"
            class="community-item"
            @click="showCommunityDetail(comm.id)"
          >
            <span class="community-item-title">{{ comm.title || '社区 ' + comm.id }}</span>
            <span class="community-item-count">{{ comm.entity_count }} 实体</span>
          </div>
        </div>
      </div>

      <div v-if="docColorMap.size > 0" class="legend">
        <h4>文档归属（边框色）</h4>
        <div v-for="[docId, color] in Array.from(docColorMap).slice(0, 8)" :key="docId" class="legend-item">
          <span class="legend-ring" :style="{ borderColor: color }"></span>
          <span class="doc-label">{{ docTitleMap.get(docId) || docId.slice(0, 12) + '…' }}</span>
        </div>
      </div>
    </aside>
  </div>
</template>


<style scoped>
.graph-page {
  display: flex;
  height: 100%;
  background: #f8fafc;
}

.graph-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.graph-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: white;
  border-bottom: 1px solid #e2e8f0;
  gap: 16px;
  flex-wrap: wrap;
}

.search-box {
  display: flex;
  gap: 8px;
}

.search-box input {
  width: 280px;
  padding: 8px 12px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  font-size: 13px;
  font-family: 'JetBrains Mono', monospace;
  outline: none;
}

.search-box input:focus {
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.15);
}

.search-box button {
  padding: 8px 16px;
  background: #3b82f6;
  color: white;
  border: none;
  border-radius: 6px;
  font-size: 13px;
  font-family: 'JetBrains Mono', monospace;
  cursor: pointer;
  white-space: nowrap;
}

.search-box button:disabled {
  background: #94a3b8;
  cursor: not-allowed;
}

.search-box .btn-reset {
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #e2e8f0;
}

.search-box .btn-reset:hover {
  background: #e2e8f0;
}

.stats-bar {
  display: flex;
  gap: 16px;
}

.stat {
  font-size: 12px;
  color: #64748b;
  font-weight: 500;
}

.graph-canvas {
  flex: 1;
  position: relative;
  overflow: hidden;
}

.graph-canvas :deep(svg) {
  width: 100%;
  height: 100%;
}

.graph-error {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  color: #ef4444;
  font-size: 14px;
  z-index: 10;
  pointer-events: none;
}

.graph-hint {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  color: #94a3b8;
  font-size: 14px;
  pointer-events: none;
}

.graph-hint-dblclick {
  position: absolute;
  bottom: 12px;
  left: 50%;
  transform: translateX(-50%);
  color: #94a3b8;
  font-size: 11px;
  pointer-events: none;
  background: rgba(255,255,255,0.85);
  padding: 4px 12px;
  border-radius: 10px;
}

.graph-tooltip {
  position: fixed;
  z-index: 100;
  background: #1e293b;
  color: #f1f5f9;
  padding: 6px 10px;
  border-radius: 6px;
  font-size: 11px;
  font-family: 'JetBrains Mono', monospace;
  white-space: pre-line;
  pointer-events: none;
  max-width: 260px;
  line-height: 1.5;
}

/* Sidebar */
.graph-sidebar {
  width: 280px;
  background: white;
  border-left: 1px solid #e2e8f0;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
  overflow-y: auto;
}

.entity-detail h3 {
  font-size: 15px;
  font-weight: 700;
  color: #1e3a5f;
  margin-bottom: 12px;
  word-break: break-all;
}

.detail-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.detail-row .label {
  font-size: 12px;
  color: #64748b;
}

.badge {
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 10px;
  font-weight: 600;
  color: white;
}

.badge.person { background: #ef4444; }
.badge.org { background: #f97316; }
.badge.location { background: #22c55e; }
.badge.event { background: #eab308; }
.badge.concept { background: #3b82f6; }
.badge.date { background: #8b5cf6; }
.badge.product { background: #06b6d4; }
.badge.metric { background: #64748b; }

.desc {
  font-size: 12px;
  color: #475569;
  line-height: 1.5;
  margin: 8px 0;
}

.btn-expand {
  width: 100%;
  padding: 8px;
  margin-top: 8px;
  background: #f1f5f9;
  color: #3b82f6;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
  cursor: pointer;
}

.btn-expand:hover {
  background: #e2e8f0;
}

.btn-expand:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.dblclick-hint {
  font-size: 10px;
  color: #94a3b8;
  text-align: center;
  margin-top: 4px;
}

.sidebar-empty {
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
  padding: 40px 0;
  line-height: 1.8;
}

.sidebar-empty .hint {
  font-size: 11px;
  color: #3b82f6;
}

.legend {
  border-top: 1px solid #e2e8f0;
  padding-top: 12px;
}

.legend h4 {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  margin-bottom: 8px;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: #64748b;
  padding: 2px 0;
}

.legend-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}

.legend-ring {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  border: 3px solid;
  background: transparent;
  flex-shrink: 0;
}

.doc-label {
  font-size: 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 140px;
}

.doc-membership {
  margin: 8px 0;
}

.doc-membership h4 {
  font-size: 11px;
  color: #94a3b8;
  margin-bottom: 4px;
}

.doc-tag {
  display: inline-block;
  padding: 2px 8px;
  border: 1px solid;
  border-radius: 10px;
  font-size: 10px;
  margin: 2px 4px 2px 0;
}

.chunk-list {
  margin: 8px 0;
  max-height: 320px;
  overflow-y: auto;
}

.chunk-list h4 {
  font-size: 11px;
  color: #94a3b8;
  margin-bottom: 6px;
}

.chunk-item {
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 6px 8px;
  margin-bottom: 6px;
}

.chunk-preview {
  font-size: 11px;
  color: #334155;
  line-height: 1.5;
  max-height: 60px;
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
}

.chunk-meta {
  display: flex;
  justify-content: space-between;
  font-size: 10px;
  color: #94a3b8;
  margin-top: 4px;
}

.chunk-doc {
  font-family: 'JetBrains Mono', monospace;
}

.fusion-desc {
  font-size: 10px;
  color: #94a3b8;
  margin-bottom: 6px;
  line-height: 1.4;
}

.btn-fuse {
  width: 100%;
  padding: 8px;
  background: #fef3c7;
  color: #92400e;
  border: 1px solid #fcd34d;
  border-radius: 6px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
  cursor: pointer;
}

.btn-fuse:hover {
  background: #fde68a;
}

.btn-fuse:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.fusion-result {
  font-size: 10px;
  color: #475569;
  margin-top: 6px;
  line-height: 1.4;
}

/* Community panel */
.community-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 240px;
  overflow-y: auto;
}

.community-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 6px 8px;
  border-radius: 5px;
  cursor: pointer;
  transition: background 0.1s;
}

.community-item:hover {
  background: #f0f9ff;
}

.community-item-title {
  font-size: 11px;
  color: #1e3a5f;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
  min-width: 0;
}

.community-item-count {
  font-size: 10px;
  color: #94a3b8;
  flex-shrink: 0;
  margin-left: 6px;
}

.community-detail {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.community-detail-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.community-title {
  font-size: 12px;
  font-weight: 600;
  color: #1e3a5f;
  flex: 1;
}

.btn-close {
  background: none;
  border: none;
  font-size: 16px;
  color: #94a3b8;
  cursor: pointer;
  padding: 0 2px;
  line-height: 1;
}

.btn-close:hover {
  color: #475569;
}

.community-summary {
  font-size: 11px;
  color: #475569;
  line-height: 1.5;
  margin: 0;
}

.community-entities-label {
  font-size: 10px;
  color: #94a3b8;
  margin-bottom: 4px;
}

.community-entity-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  max-height: 120px;
  overflow-y: auto;
}

.community-entity-tag {
  font-size: 10px;
  color: #3b82f6;
  background: #eff6ff;
  padding: 2px 6px;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.1s;
}

.community-entity-tag:hover {
  background: #dbeafe;
}

.btn-show-graph {
  width: 100%;
  padding: 6px;
  background: #f0f9ff;
  color: #0284c7;
  border: 1px solid #bae6fd;
  border-radius: 5px;
  font-size: 11px;
  font-family: 'JetBrains Mono', monospace;
  cursor: pointer;
  transition: background 0.1s;
}

.btn-show-graph:hover {
  background: #e0f2fe;
}

.btn-show-graph:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
</style>
