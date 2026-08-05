export interface GraphEntity {
  name: string
  type: string
  description: string
  frequency?: number
  doc_ids?: string[]
  doc_titles?: string[]
}

export interface GraphRelation {
  source: string
  target: string
  relation: string
  description: string
}

export interface Community {
  id: number
  level: number
  title: string
  summary: string
  entity_count: number
}

export interface CommunityDetail extends Community {
  entities: GraphEntity[]
  children: { id: number; level: number; title: string }[]
}

export interface GraphSearchResult {
  entities: GraphEntity[]
  relations: GraphRelation[]
  communities: Community[]
}

export interface GraphOverview {
  entity_count: number
  relation_count: number
  community_count: number
  top_communities: Community[]
}

export interface GraphNeighborResult {
  entity: GraphEntity & { doc_ids?: string[]; doc_titles?: string[] }
  neighbors: GraphEntity[]
  relations: GraphRelation[]
  chunks?: Array<{ chunk_id: string; doc_id: string; text_preview: string; mention_count: number }>
}

export interface GraphNode extends d3.SimulationNodeDatum {
  id: string
  name: string
  type: string
  description: string
  docId: string | null  // primary document for coloring
  docTitle?: string
}

export interface GraphLink extends d3.SimulationLinkDatum<GraphNode> {
  relation: string
  description: string
}
