export interface Document {
  id: string
  title: string
  file_name: string
  file_type: string
  file_size: number
  file_path: string
  parse_method: string
  status: string
  chunk_count: number
  metadata: Record<string, any>
  content_hash: string | null
  created_at: string
  updated_at: string
  indexed_at: string | null
}

export interface DocumentPreview {
  preview_type: 'pdf' | 'text' | 'html' | 'unsupported'
  subtype?: string
  content: string | null
  download_url: string
}

export interface DocumentStats {
  chunk_count: number
  total_tokens: number
  avg_tokens_per_chunk: number
  min_tokens: number
  max_tokens: number
  strategies: { split_strategy: string; cnt: number }[]
}

export interface DocumentListResponse {
  documents: Document[]
  total: number
  limit: number
  offset: number
}

export interface DocumentListParams {
  limit?: number
  offset?: number
  q?: string
  status?: string
  file_type?: string
  sort_by?: string
  order?: string
  kb_id?: string
}

export interface Session {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count?: number
  messages?: Message[]
}

export interface Message {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  sources?: SourceRef[]
  timings?: Record<string, number>
  created_at: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  sources?: SourceRef[]
  hallucination_score?: number
}

export interface SourceRef {
  doc_id: string
  doc_title: string
  page_range: number[]
  heading: string[]
  score: number
}

export interface ChatResponse {
  answer: string
  sources: SourceRef[]
  strategy: string
  hallucination_score?: number
}

export interface UploadOptions {
  parse_method?: 'standard' | 'precision'
  chunk_strategy: 'fixed_token' | 'paragraph'
  enrich_metadata: boolean
}

export interface Chunk {
  id: string
  doc_id: string
  chunk_index: number
  text: string
  token_count: number
  split_strategy: string
  heading_hierarchy: string[]
  page_range: number[]
  block_types: string[]
  metadata: Record<string, any>
  created_at: string
}

export interface KnowledgeBase {
  id: string
  tenant_id: string
  owner_id: string
  owner_name: string
  name: string
  description: string
  visibility: 'shared' | 'private'
  member_count: number
  doc_count: number
  created_at: string
  updated_at: string
  user_role: string | null
}

export interface KbMember {
  user_id: string
  username: string
  role: 'editor' | 'viewer'
  granted_by: string
  granted_by_name: string
  created_at: string
}
